package main

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func testApp(t *testing.T) *app {
	t.Helper()
	a, err := openApp(config{State: t.TempDir(), Origin: "http://localhost", Daily: 2, RPCDaily: 100, Contract: "0x" + strings.Repeat("1", 40), Signer: "0x" + strings.Repeat("2", 40), ChainID: "0x539", Genesis: "0x" + strings.Repeat("3", 64)})
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { a.lock.Close() })
	return a
}
func hit(a *app, method, path, id, body string) *httptest.ResponseRecorder {
	req := httptest.NewRequest(method, "http://localhost"+path, strings.NewReader(body))
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("Idempotency-Key", id)
	w := httptest.NewRecorder()
	a.handler().ServeHTTP(w, req)
	return w
}
func TestHTTPGuards(t *testing.T) {
	a := testApp(t)
	for _, tc := range []struct {
		method, path, id, body string
		code                   int
	}{
		{"GET", "/proof/", "", "", 404}, {"POST", "/log/", "", "", 405},
		{"POST", "/log/api/records", "bad", `{"commitment":"0x00"}`, 400},
		{"POST", "/log/api/records", "valid-id1", `{"event":"secret"}`, 400},
		{"POST", "/log/api/records", "valid-id1", `{"commitment":"0x` + strings.Repeat("a", 64) + `"}` + strings.Repeat(" ", 1025), 400},
		{"POST", "/log/api/records", "valid-id1", `{"commitment":"0x` + strings.Repeat("0", 64) + `"}`, 400},
		{"GET", "/log/api/records/unknown", "", "", 404},
	} {
		if w := hit(a, tc.method, tc.path, tc.id, tc.body); w.Code != tc.code {
			t.Fatalf("%+v: %d", tc, w.Code)
		}
	}
	req := httptest.NewRequest("POST", "http://localhost/log/api/records", nil)
	req.Header.Set("Origin", "https://evil.example")
	w := httptest.NewRecorder()
	a.handler().ServeHTTP(w, req)
	if w.Code != 403 {
		t.Fatal(w.Code)
	}
	req = httptest.NewRequest("GET", "http://evil.example/log/", nil)
	w = httptest.NewRecorder()
	a.handler().ServeHTTP(w, req)
	if w.Code != 403 {
		t.Fatal(w.Code)
	}
}
func TestDurabilityAndConflict(t *testing.T) {
	a := testApp(t)
	r := &record{ID: "request-01", Commitment: "0x" + strings.Repeat("a", 64), Status: "pending", Day: "2027-01-01"}
	a.state.Records[r.ID] = r
	if err := a.save(); err != nil {
		t.Fatal(err)
	}
	if _, err := openApp(a.cfg); err == nil {
		t.Fatal("second writer admitted")
	}
	a.lock.Close()
	reopened, err := openApp(a.cfg)
	if err != nil {
		t.Fatal(err)
	}
	defer reopened.lock.Close()
	if reopened.state.Records[r.ID].Commitment != r.Commitment {
		t.Fatal("lost intent")
	}
	w := hit(reopened, "POST", "/log/api/records", r.ID, `{"commitment":"0x`+strings.Repeat("b", 64)+`"}`)
	if w.Code != 409 {
		t.Fatal(w.Code, w.Body)
	}
}
func TestQuotaAndCorruptState(t *testing.T) {
	a := testApp(t)
	a.cfg.Daily = 0
	w := hit(a, "POST", "/log/api/records", "request-01", `{"commitment":"0x`+strings.Repeat("a", 64)+`"}`)
	if w.Code != 429 || len(a.state.Records) != 0 {
		t.Fatal(w.Code)
	}
	for i := 0; i < 61; i++ {
		w = hit(a, "GET", "/log/api/records/missing", "", "")
	}
	if w.Code != 429 {
		t.Fatal("no read limit")
	}
	a.lock.Close()
	os.WriteFile(filepath.Join(a.cfg.State, "journal.json"), []byte("{broken"), 0600)
	if _, err := openApp(a.cfg); err == nil {
		t.Fatal("corruption accepted")
	}
}
func TestSigningRetryBodyAndBudget(t *testing.T) {
	a := testApp(t)
	var ids, bodies []string
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		var body map[string]any
		json.NewDecoder(r.Body).Decode(&body)
		data, _ := json.Marshal(body)
		bodies = append(bodies, string(data))
		ids = append(ids, r.Header.Get("Idempotency-Key"))
		if r.Header.Get("Authorization") != "Bearer backend-secret" {
			t.Error("missing authorization")
		}
		jsonResponse(w, 202, map[string]any{"mode": "shared", "from": a.cfg.Signer, "hash": "0x" + strings.Repeat("a", 64)})
	}))
	defer server.Close()
	a.cfg.BaaS = server.URL
	a.cfg.Key = "backend-secret"
	r := &record{ID: "request-01", Commitment: "0x" + strings.Repeat("b", 64), Status: "pending"}
	a.state.Records[r.ID] = r
	if err := a.submit(context.Background(), r); err != nil {
		t.Fatal(err)
	}
	if err := a.submit(context.Background(), r); err != nil {
		t.Fatal(err)
	}
	if ids[0] != "log-request-01" || ids[0] != ids[1] || bodies[0] != bodies[1] {
		t.Fatal("retry changed")
	}
	a.cfg.RPCDaily = a.state.RPCUsed
	if err := a.submit(context.Background(), r); err == nil {
		t.Fatal("budget bypass")
	}
}
func TestWrongModeFences(t *testing.T) {
	a := testApp(t)
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		jsonResponse(w, 200, map[string]any{"mode": "managed", "from": a.cfg.Signer, "hash": "0x" + strings.Repeat("a", 64)})
	}))
	defer server.Close()
	a.cfg.BaaS = server.URL
	if err := a.submit(context.Background(), &record{ID: "request-01", Commitment: "0x" + strings.Repeat("b", 64)}); err == nil || !a.fenced {
		t.Fatal("wrong mode not fenced")
	}
}
func TestNullReceiptIsPending(t *testing.T) {
	a := testApp(t)
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { jsonResponse(w, 200, map[string]any{"result": nil}) }))
	defer server.Close()
	a.cfg.BaaS = server.URL
	r := &record{Hash: "0x" + strings.Repeat("a", 64), Status: "confirmed", Block: 10, Time: "old"}
	if err := a.refresh(context.Background(), r); err != nil {
		t.Fatal(err)
	}
	if r.Status != "pending" || r.Block != 0 || r.Time != "" {
		t.Fatal("false cached confirmation")
	}
}

func TestLostAcknowledgementRetainsIntent(t *testing.T) {
	a := testApp(t)
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		conn, _, err := w.(http.Hijacker).Hijack()
		if err != nil {
			t.Error(err)
			return
		}
		conn.Close() // The request reached the server, but no response survived.
	}))
	a.cfg.BaaS = server.URL
	rec := &record{ID: "lost-ack-01", Commitment: "0x" + strings.Repeat("b", 64), Status: "pending"}
	a.state.Records[rec.ID] = rec
	if err := a.save(); err != nil {
		t.Fatal(err)
	}
	if err := a.submit(context.Background(), rec); err == nil {
		t.Fatal("lost ack accepted")
	}
	server.Close()
	a.lock.Close()
	reopened, err := openApp(a.cfg)
	if err != nil {
		t.Fatal(err)
	}
	defer reopened.lock.Close()
	got := reopened.state.Records[rec.ID]
	if got == nil || got.Commitment != rec.Commitment || got.Hash != "" || got.Status != "pending" {
		t.Fatal("lost intent")
	}
	// A retry is possible only under exactly the original body and BaaS ID.
	if calldata(got.Commitment) != calldata(rec.Commitment) {
		t.Fatal("changed retry")
	}
}

func TestChangedIdentityFailsClosed(t *testing.T) {
	a := testApp(t)
	a.lock.Close()
	cfg := a.cfg
	cfg.ChainID = "0x2715"
	if reopened, err := openApp(cfg); err == nil {
		reopened.lock.Close()
		t.Fatal("changed deployment accepted")
	}
}
