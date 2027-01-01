package main

import (
	"bytes"
	"context"
	"embed"
	_ "embed"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"io/fs"
	"log"
	"net"
	"net/http"
	"net/url"
	"os"
	"path/filepath"
	"regexp"
	"strconv"
	"strings"
	"sync"
	"syscall"
	"time"
)

//go:embed contract.json
var contractJSON []byte

//go:embed web/*
var web embed.FS

var artifact struct {
	Runtime   string            `json:"runtime"`
	Selectors map[string]string `json:"selectors"`
}
var idPattern = regexp.MustCompile(`^[a-zA-Z0-9_-]{8,48}$`)
var digestPattern = regexp.MustCompile(`^0x[0-9a-f]{64}$`)
var addressPattern = regexp.MustCompile(`^0x[0-9a-fA-F]{40}$`)

type config struct {
	Listen, Origin, BaaS, Key, Contract, Signer, ChainID, Genesis, State string
	Daily, RPCDaily                                                      int
}
type record struct {
	ID         string `json:"id"`
	Commitment string `json:"commitment"`
	Day        string `json:"day"`
	Status     string `json:"status"`
	Hash       string `json:"transaction_hash,omitempty"`
	Block      uint64 `json:"block,omitempty"`
	Time       string `json:"time,omitempty"`
	ChainID    string `json:"chain_id"`
	Genesis    string `json:"genesis_hash"`
	Contract   string `json:"contract"`
}
type state struct {
	ChainID  string             `json:"chain_id"`
	Genesis  string             `json:"genesis_hash"`
	Contract string             `json:"contract"`
	Signer   string             `json:"shared_signer"`
	Records  map[string]*record `json:"records"`
	RPCDay   string             `json:"rpc_day"`
	RPCUsed  int                `json:"rpc_used"`
}
type app struct {
	mu            sync.Mutex
	cfg           config
	state         state
	client        *http.Client
	lock          *os.File
	fenced        bool
	minute        int64
	reads, writes int
}

func env(key, fallback string) string {
	if value := os.Getenv(key); value != "" {
		return value
	}
	return fallback
}
func loadConfig() (config, error) {
	c := config{Listen: env("LOG_LISTEN", "127.0.0.1:8096"), Origin: env("LOG_ORIGIN", "http://localhost:8096"),
		BaaS: os.Getenv("LOG_BAAS_URL"), Contract: os.Getenv("LOG_CONTRACT"), Signer: os.Getenv("LOG_SHARED_SIGNER"),
		ChainID: os.Getenv("LOG_CHAIN_ID"), Genesis: os.Getenv("LOG_GENESIS_HASH"), State: env("LOG_STATE", "data")}
	key, err := os.ReadFile(os.Getenv("LOG_API_KEY_FILE"))
	if err != nil {
		return c, errors.New("read backend API key credential")
	}
	c.Key = strings.TrimSpace(string(key))
	if c.Key == "" || !addressPattern.MatchString(c.Contract) || !addressPattern.MatchString(c.Signer) ||
		!digestPattern.MatchString(c.Genesis) || !strings.HasPrefix(c.ChainID, "0x") {
		return c, errors.New("required chain identity, contract, signer or key missing")
	}
	for _, raw := range []string{c.Origin, c.BaaS} {
		u, err := url.Parse(raw)
		if err != nil || u.Host == "" || u.User != nil || u.RawQuery != "" || u.Fragment != "" ||
			(u.Scheme != "https" && !(u.Scheme == "http" && (u.Hostname() == "localhost" || net.ParseIP(u.Hostname()).IsLoopback()))) {
			return c, errors.New("HTTPS origin/BaaS required (HTTP allowed only on loopback)")
		}
		if u.Path != "" && u.Path != "/" {
			return c, errors.New("origin/BaaS must have no path")
		}
	}
	host, _, err := net.SplitHostPort(c.Listen)
	if err != nil || !net.ParseIP(host).IsLoopback() {
		return c, errors.New("listen must be loopback")
	}
	c.Daily, err = strconv.Atoi(env("LOG_DAILY_REGISTRATIONS", "10"))
	if err != nil || c.Daily < 0 {
		return c, errors.New("invalid daily limit")
	}
	c.RPCDaily, err = strconv.Atoi(env("LOG_RPC_DAILY_LIMIT", "1000"))
	if err != nil || c.RPCDaily < 0 {
		return c, errors.New("invalid RPC limit")
	}
	c.BaaS = strings.TrimRight(c.BaaS, "/")
	c.Origin = strings.TrimRight(c.Origin, "/")
	return c, nil
}
func openApp(c config) (*app, error) {
	if err := json.Unmarshal(contractJSON, &artifact); err != nil {
		return nil, err
	}
	if err := os.MkdirAll(c.State, 0700); err != nil {
		return nil, err
	}
	f, err := os.OpenFile(filepath.Join(c.State, "lock"), os.O_CREATE|os.O_RDWR, 0600)
	if err != nil {
		return nil, err
	}
	if err = syscall.Flock(int(f.Fd()), syscall.LOCK_EX|syscall.LOCK_NB); err != nil {
		f.Close()
		return nil, errors.New("another Log instance owns state")
	}
	a := &app{cfg: c, lock: f, client: &http.Client{Timeout: 25 * time.Second, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}}
	a.state.Records = map[string]*record{}
	a.state.ChainID = c.ChainID
	a.state.Genesis = c.Genesis
	a.state.Contract = c.Contract
	a.state.Signer = c.Signer
	data, err := os.ReadFile(filepath.Join(c.State, "journal.json"))
	if err == nil {
		// Decode into a fresh state: absent fields are corruption, not defaults.
		var stored state
		err = json.Unmarshal(data, &stored)
		a.state = stored
		if a.state.Records == nil || a.state.ChainID != c.ChainID || a.state.Genesis != c.Genesis ||
			a.state.Contract != c.Contract || a.state.Signer != c.Signer || a.state.RPCUsed < 0 {
			err = errors.New("invalid journal or changed deployment identity")
		}
		for id, r := range a.state.Records {
			if r == nil || r.ID != id || !idPattern.MatchString(id) || !digestPattern.MatchString(r.Commitment) {
				err = errors.New("invalid journal record")
			}
		}
	} else if os.IsNotExist(err) {
		err = a.save()
	}
	if err != nil {
		f.Close()
		return nil, err
	}
	return a, nil
}

// All callers hold the mutex. Persist intent and quota before any external effect.
func (a *app) save() error {
	data, err := json.Marshal(a.state)
	if err != nil {
		return err
	}
	path := filepath.Join(a.cfg.State, "journal.json")
	f, err := os.OpenFile(path+".tmp", os.O_CREATE|os.O_TRUNC|os.O_WRONLY, 0600)
	if err == nil {
		_, err = f.Write(data)
		if err == nil {
			err = f.Sync()
		}
		closeErr := f.Close()
		if err == nil {
			err = closeErr
		}
	}
	if err == nil {
		err = os.Rename(path+".tmp", path)
	}
	if err == nil {
		var d *os.File
		d, err = os.Open(a.cfg.State)
		if err == nil {
			err = d.Sync()
			d.Close()
		}
	}
	if err != nil {
		a.fenced = true
	}
	return err
}
func (a *app) call(ctx context.Context, path, id string, input, output any) error {
	if a.fenced {
		return errors.New("journal unavailable")
	}
	day := time.Now().UTC().Format("2006-01-02")
	if a.state.RPCDay != day {
		a.state.RPCDay = day
		a.state.RPCUsed = 0
	}
	if a.state.RPCUsed >= a.cfg.RPCDaily {
		return errors.New("backend BaaS budget exhausted")
	}
	a.state.RPCUsed++
	if err := a.save(); err != nil {
		return err
	}
	body, err := json.Marshal(input)
	if err != nil {
		return err
	}
	req, err := http.NewRequestWithContext(ctx, "POST", a.cfg.BaaS+path, bytes.NewReader(body))
	if err != nil {
		return err
	}
	req.Header.Set("Authorization", "Bearer "+a.cfg.Key)
	req.Header.Set("Content-Type", "application/json")
	if id != "" {
		req.Header.Set("Idempotency-Key", "log-"+id)
	}
	resp, err := a.client.Do(req)
	if err != nil {
		return errors.New("BaaS transport unavailable; original request retained")
	}
	defer resp.Body.Close()
	data, err := io.ReadAll(io.LimitReader(resp.Body, 1<<20))
	if err != nil {
		return errors.New("BaaS response unavailable")
	}
	if resp.StatusCode != 200 && resp.StatusCode != 202 {
		var e struct {
			Error struct {
				Code string `json:"code"`
			} `json:"error"`
		}
		json.Unmarshal(data, &e)
		return fmt.Errorf("BaaS HTTP %d (%s)", resp.StatusCode, e.Error.Code)
	}
	if json.Unmarshal(data, output) != nil {
		return errors.New("invalid BaaS response")
	}
	return nil
}
func (a *app) rpc(ctx context.Context, method string, params any, out any) error {
	var result struct {
		Result json.RawMessage `json:"result"`
		Error  json.RawMessage `json:"error"`
	}
	if err := a.call(ctx, "/rpc", "", map[string]any{"jsonrpc": "2.0", "id": 1, "method": method, "params": params}, &result); err != nil {
		return err
	}
	if len(result.Error) > 0 && string(result.Error) != "null" {
		return fmt.Errorf("BaaS RPC %s failed", method)
	}
	if len(result.Result) == 0 {
		return errors.New("missing RPC result")
	}
	return json.Unmarshal(result.Result, out)
}
func (a *app) identity(ctx context.Context) error {
	var chain, code string
	var genesis struct {
		Hash string `json:"hash"`
	}
	if err := a.rpc(ctx, "eth_chainId", []any{}, &chain); err != nil {
		return err
	}
	if err := a.rpc(ctx, "eth_getBlockByNumber", []any{"0x0", false}, &genesis); err != nil {
		return err
	}
	if err := a.rpc(ctx, "eth_getCode", []any{a.cfg.Contract, "latest"}, &code); err != nil {
		return err
	}
	if chain != a.cfg.ChainID || genesis.Hash != a.cfg.Genesis || code != artifact.Runtime {
		return errors.New("chain/genesis/runtime mismatch")
	}
	return nil
}
func calldata(commitment string) string {
	return "0x" + artifact.Selectors["record(bytes32)"] + strings.TrimPrefix(commitment, "0x")
}
func (a *app) submit(ctx context.Context, r *record) error {
	// Same ID and exact body on every retry, including after process loss.
	var out struct{ Hash, From, Mode string }
	err := a.call(ctx, "/api/transactions", r.ID, map[string]any{"to": a.cfg.Contract, "data": calldata(r.Commitment), "gas": 100000}, &out)
	if err != nil {
		return err
	}
	if !digestPattern.MatchString(out.Hash) || out.Mode != "shared" || !strings.EqualFold(out.From, a.cfg.Signer) {
		a.fenced = true
		return errors.New("unexpected signer/mode/response; operator review required")
	}
	r.Hash = out.Hash
	r.Status = "pending"
	return a.save()
}
func quantity(s string) (uint64, error) {
	if !strings.HasPrefix(s, "0x") {
		return 0, errors.New("invalid quantity")
	}
	return strconv.ParseUint(s[2:], 16, 64)
}
func (a *app) refresh(ctx context.Context, r *record) error {
	if r.Hash == "" {
		return nil
	}
	// Never trust a cached confirmation: verify canonical inclusion again.
	r.Status = "pending"
	r.Block = 0
	r.Time = ""
	var receipt *struct{ Status, BlockNumber, BlockHash, TransactionHash, From, To string }
	if err := a.rpc(ctx, "eth_getTransactionReceipt", []any{r.Hash}, &receipt); err != nil {
		return err
	}
	if receipt == nil {
		return a.save()
	}
	var block struct {
		Hash, Timestamp string
		Transactions    []string
	}
	if err := a.rpc(ctx, "eth_getBlockByNumber", []any{receipt.BlockNumber, false}, &block); err != nil {
		return err
	}
	if block.Hash != receipt.BlockHash || receipt.TransactionHash != r.Hash {
		return errors.New("noncanonical receipt")
	}
	found := false
	for _, hash := range block.Transactions {
		if hash == r.Hash {
			found = true
		}
	}
	if !found {
		return errors.New("transaction missing from canonical block")
	}
	var tx struct{ To, From, Input, Hash, BlockHash string }
	if err := a.rpc(ctx, "eth_getTransactionByHash", []any{r.Hash}, &tx); err != nil {
		return err
	}
	if tx.Hash != r.Hash || tx.BlockHash != block.Hash || !strings.EqualFold(tx.To, a.cfg.Contract) ||
		!strings.EqualFold(tx.From, a.cfg.Signer) || tx.Input != calldata(r.Commitment) ||
		!strings.EqualFold(receipt.From, a.cfg.Signer) || !strings.EqualFold(receipt.To, a.cfg.Contract) {
		return errors.New("transaction binding mismatch")
	}
	if receipt.Status == "0x0" {
		r.Status = "reverted"
		return a.save()
	}
	if receipt.Status != "0x1" {
		return errors.New("unknown receipt status")
	}
	height, err := quantity(receipt.BlockNumber)
	if err != nil {
		return err
	}
	stamp, err := quantity(block.Timestamp)
	if err != nil || stamp > 1<<63-1 {
		return errors.New("invalid block time")
	}
	r.Block = height
	r.Time = time.Unix(int64(stamp), 0).UTC().Format(time.RFC3339)
	r.Status = "confirmed"
	return a.save()
}
func jsonResponse(w http.ResponseWriter, status int, v any) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(status)
	json.NewEncoder(w).Encode(v)
}
func apiError(w http.ResponseWriter, status int, message string) {
	jsonResponse(w, status, map[string]string{"error": message})
}
func (a *app) handler() http.Handler {
	files, _ := fs.Sub(web, "web")
	static := http.StripPrefix("/log/", http.FileServer(http.FS(files)))
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Security-Policy", "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
		w.Header().Set("X-Content-Type-Options", "nosniff")
		w.Header().Set("Referrer-Policy", "no-referrer")
		w.Header().Set("Cache-Control", "no-store")
		if r.Host != strings.TrimPrefix(strings.TrimPrefix(a.cfg.Origin, "https://"), "http://") {
			http.Error(w, "invalid host", 403)
			return
		}
		if r.URL.Path == "/log/health/live" {
			jsonResponse(w, 200, map[string]bool{"live": true})
			return
		}
		if !strings.HasPrefix(r.URL.Path, "/log/api/") && r.URL.Path != "/log/health/ready" {
			if r.Method != "GET" && r.Method != "HEAD" {
				w.WriteHeader(405)
				return
			}
			if r.URL.Path == "/log/" || r.URL.Path == "/log/app.js" || r.URL.Path == "/log/style.css" {
				static.ServeHTTP(w, r)
				return
			}
			http.NotFound(w, r)
			return
		}
		a.mu.Lock()
		defer a.mu.Unlock()
		if a.fenced {
			apiError(w, 503, "journal fenced; operator review required")
			return
		}
		if r.URL.Path == "/log/health/ready" {
			jsonResponse(w, 200, map[string]bool{"ready": true})
			return
		}
		minute := time.Now().Unix() / 60
		if minute != a.minute {
			a.minute = minute
			a.reads = 0
			a.writes = 0
		}
		a.reads++
		if a.reads > 60 {
			w.Header().Set("Retry-After", "60")
			apiError(w, 429, "public request limit")
			return
		}
		ctx, cancel := context.WithTimeout(r.Context(), 28*time.Second)
		defer cancel()
		if r.Method == "POST" && r.URL.Path == "/log/api/records" {
			if origin := r.Header.Get("Origin"); origin != "" && origin != a.cfg.Origin {
				apiError(w, 403, "cross-origin request denied")
				return
			}
			if strings.Split(r.Header.Get("Content-Type"), ";")[0] != "application/json" {
				apiError(w, 415, "JSON required")
				return
			}
			a.writes++
			if a.writes > 10 {
				apiError(w, 429, "public write limit")
				return
			}
			var input struct {
				Commitment string `json:"commitment"`
			}
			decoder := json.NewDecoder(http.MaxBytesReader(w, r.Body, 1024))
			decoder.DisallowUnknownFields()
			id := r.Header.Get("Idempotency-Key")
			if !idPattern.MatchString(id) || decoder.Decode(&input) != nil || decoder.Decode(&struct{}{}) != io.EOF ||
				!digestPattern.MatchString(input.Commitment) || input.Commitment == "0x"+strings.Repeat("0", 64) {
				apiError(w, 400, "valid Idempotency-Key and nonzero commitment required")
				return
			}
			rec := a.state.Records[id]
			if rec != nil && rec.Commitment != input.Commitment {
				apiError(w, 409, "idempotency conflict")
				return
			}
			if rec == nil {
				day := time.Now().UTC().Format("2006-01-02")
				used := 0
				for _, v := range a.state.Records {
					if v.Day == day {
						used++
					}
					if v.Commitment == input.Commitment {
						apiError(w, 409, "commitment already registered; reuse original receipt")
						return
					}
				}
				if used >= a.cfg.Daily || len(a.state.Records) >= 10000 {
					apiError(w, 429, "public registration allowance exhausted")
					return
				}
				if err := a.identity(ctx); err != nil {
					apiError(w, 503, err.Error())
					return
				}
				rec = &record{ID: id, Commitment: input.Commitment, Day: day, Status: "pending", ChainID: a.cfg.ChainID, Genesis: a.cfg.Genesis, Contract: a.cfg.Contract}
				a.state.Records[id] = rec
				if a.save() != nil {
					apiError(w, 503, "journal persistence failed")
					return
				}
			}
			if rec.Hash == "" {
				if err := a.submit(ctx, rec); err != nil {
					jsonResponse(w, 202, map[string]any{"record": rec, "warning": err.Error()})
					return
				}
			}
			jsonResponse(w, 202, map[string]any{"record": rec})
			return
		}
		if r.Method == "GET" && strings.HasPrefix(r.URL.Path, "/log/api/records/") {
			id := strings.TrimPrefix(r.URL.Path, "/log/api/records/")
			rec := a.state.Records[id]
			if rec == nil {
				apiError(w, 404, "record not found")
				return
			}
			if err := a.refresh(ctx, rec); err != nil {
				jsonResponse(w, 503, map[string]any{"record": rec, "error": err.Error()})
				return
			}
			jsonResponse(w, 200, map[string]any{"record": rec})
			return
		}
		http.NotFound(w, r)
	})
}
func main() {
	c, err := loadConfig()
	if err != nil {
		log.Fatal(err)
	}
	a, err := openApp(c)
	if err != nil {
		log.Fatal(err)
	}
	defer a.lock.Close()
	ctx, cancel := context.WithTimeout(context.Background(), 25*time.Second)
	err = a.identity(ctx)
	cancel()
	if err != nil {
		log.Fatal(err)
	}
	server := &http.Server{Addr: c.Listen, Handler: a.handler(), ReadHeaderTimeout: 5 * time.Second, ReadTimeout: 10 * time.Second, WriteTimeout: 35 * time.Second, IdleTimeout: 45 * time.Second, MaxHeaderBytes: 8192}
	log.Printf("Faravel Log listening on %s (no private app key)", c.Listen)
	log.Fatal(server.ListenAndServe())
}
