# Faravel Log

A single-page demonstration of an append-only event journal using **Faravel
BaaS Shared Signing**. Live address: https://dapps.faravel.app/log/.
English by default; Russian optional. Independent Go standard-library backend,
native HTML/CSS/JS, no frontend framework, wallet connection or app private key.

**Active on the Faravel Alpha chain (10005).** Production browser registration,
canonical receipt, independent public RPC/contract-state verification, same-ID
retry, receipt import/comparison and Log-only restart passed. See
[ACCEPTANCE.md](ACCEPTANCE.md#production-activation).

## Try locally

Go 1.26 and Node (syntax check only):

```sh
make build test
go test -race ./...
```

On machines with an inaccessible default Go cache, set
`GOCACHE=/tmp/opencode/go-cache`. Runtime has no module dependencies.
`contract.json` embeds solc 0.8.35 optimized Paris bytecode, ABI and selectors.
`make contract` reproduces it with that compiler; normal builds need no solc.

For an already authorized local deployment, set variables from
`deploy/settings.example`, `LOG_ORIGIN=http://127.0.0.1:8096`, local BaaS URL
and `LOG_API_KEY_FILE` pointing at a protected signing-enabled key file, then
run `./faravel-log`. Startup checks chain ID, genesis hash and exact runtime.
It never deploys, provisions keys or expands scope.

### Actual Gateway + Wallet + Besu + Chromium lab

```sh
USER_NODE=/path/to/unmodified/user-node \
BESU_HOME=/path/to/besu-26.12.1 JAVA_HOME=/path/to/jdk-25 \
python3 scripts/lab.py
```

The lab generates a **new**, isolated one-validator zero-fee QBFT chain 1337
on loopback 18546 and temporary validator keys. A Go test overlay uses the
current real Gateway/Wallet test fixtures, creates synthetic local accounts,
deploys Log through Managed, and configures scope only in the test process.
No tracked user-node file or real account/configuration is changed. Local keys,
services and data are removed on completion; public synthetic results and
screenshots remain in ignored `artifacts/lab/`. See [ACCEPTANCE.md](ACCEPTANCE.md).

## Privacy and verification

The browser computes:

```text
commitment = SHA-256(UTF-8("Faravel Log v1\n") || random_32_byte_salt || exact_UTF-8_event)
```

Neither the event text nor the salt is sent to the backend/chain. Independent
random salt prevents dictionary guessing from predictable sensor events alone.
Save the receipt (ID, salt, commitment and deployment identity); retain the
exact event separately. Whitespace, newline and Unicode differences matter:
there is no trimming, normalization or JSON canonicalization.

The backend submits `record(bytes32)` via `POST /api/transactions`. Confirmation
uses ordinary BaaS `/rpc`: successful receipt, canonical block hash/inclusion,
transaction hash, exact contract/calldata and expected Shared signer. UI shows
block number, block timestamp and transaction hash only after those checks.
Every later check revalidates canonical inclusion; unavailable RPC is not a
new confirmation. This is trust in the BaaS provider, not an independent light
client or multi-validator finality proof.

The contract has no owner/admin, external calls, payable functions, upgrade,
deletion or paid-contract dependency. Duplicate commitments revert. Anyone
able to submit on-chain can register a commitment: this is **not** event truth,
device identity, exclusive ownership, or real-world event timestamp proof.
Shared is a service signer, not the end-user author. Alpha history may reset.

## Public demo API — no developer key needed

Generate a commitment and save recovery material **before** sending:

```sh
python3 scripts/event.py 'sensor-7: temperature 21.4 C' > receipt.json
```

```sh
ID=$(python3 -c 'import json; print(json.load(open("receipt.json"))["id"])')
BODY=$(python3 -c 'import json; r=json.load(open("receipt.json")); print(json.dumps({"commitment":r["commitment"]}))')
curl --fail-with-body https://dapps.faravel.app/log/api/records \
  -H 'Content-Type: application/json' -H "Idempotency-Key: $ID" -d "$BODY"
curl --fail-with-body "https://dapps.faravel.app/log/api/records/$ID"
```

The event above is a public test string, not a secret. For sensitive local
material use stdin instead of shell arguments: `python3 scripts/event.py < event.txt`.
The public URL is active; the demo is intentionally quota-limited.

POST returns HTTP 202 with `record.status=pending`, possibly a hash; it is
**never** proof of inclusion. GET returns `pending`, `confirmed` or `reverted`.
Transient RPC errors return 503 and cannot claim current confirmation.
The exact same ID/body may be POSTed again after an uncertain response;
it uses BaaS's original durable ID `log-<id>`. A changed body returns 409.
Never create a new ID or salt to retry an uncertain send. If there is no hash,
the UI offers explicit original-request retry; it never automatically resends.
The tab retains receipt recovery data, not event text, in sessionStorage.
Export it before leaving the tab; storage can be unavailable.

### Direct BaaS integration (trusted backend / agent only)

This is the same request Log makes, **not** an app-private-key transaction:

```sh
# baas.headers is a 0600 local credential file, never committed:
# Authorization: Bearer <signing-enabled-account-key>
curl --fail-with-body https://blockchain.faravel.app/api/transactions \
  -H @baas.headers -H 'Content-Type: application/json' \
  -H 'Idempotency-Key: my-stable-request-0001' \
  -d '{"to":"<approved-checksum-contract>","data":"0x<record-selector><32-byte-commitment>","gas":100000}'
```

Obtain the selector from `contract.json`, not from this placeholder. The
operator must separately approve the exact address/selector/runtime-hash
scope. Use the application's Shared project and an explicitly signing-enabled
key bound to that project; account UI preferences do not select signing authority.
Use the returned hash with `eth_getTransactionReceipt`, then verify status and
canonical inclusion. HTTP 200 `submitted` or 202 `uncertain` is not confirmation.
See the [current API contract](https://github.com/ronkiko/user-node/blob/rc3/docs/baas-signing.md)
and [integration findings](ACCEPTANCE.md#baas-developer-experience).

## Limits and retained state

| Limit | Default |
|---|---:|
| `LOG_DAILY_REGISTRATIONS` | 10 new intents / UTC day |
| `LOG_RPC_DAILY_LIMIT` | 1000 BaaS calls / UTC day |
| Global API requests | 60 / minute |
| Global POST attempts | 10 / minute |
| Retained journal | 10,000 records; refuse new work when full |
| Public JSON body | 1 KiB |

No IP headers are trusted; rotating addresses cannot bypass global limits.
This unauthenticated demo is intentionally small: a visitor can exhaust it.
The backend persists intent and counts failed/uncertain attempts before sending.
Retries never consume another registration slot but consume API/RPC budget.
Reads, startup and failed calls count toward the local BaaS budget. Zero
disables each configurable allowance; invalid settings fail startup. BaaS has
its own account/global Shared quotas, independently of this app.
The journal is single-writer locked and fsync/atomic-rename persisted. Storage
failure fences sends; corrupted/mismatched journal fails startup. Never clear
state to retry/bypass limits. The whole-file JSON store and serialized API are
bounded demo choices, not scalable telemetry storage.

## Publication

See [deploy/README.md](deploy/README.md). Only an additive `/log/` location and
independent app service are proposed. Proof and other apps are untouched.
