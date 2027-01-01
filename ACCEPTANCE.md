# Faravel Log — local candidate acceptance

2027-01-01. **QA Plus: local candidate PASS. Not deployed or live-approved.**
Single-agent implementation and focused QA; no Proof or runtime source changes.

## Actual integration

Inputs: unmodified User Node `a324032ae5013d766411a58904ed80f56cef1fb1`,
Go 1.26.0, solc **0.8.35+commit.47b9dedd**, optimizer / Paris,
unmodified Besu **26.12.1**, JDK **25.0.3**, installed headless Chromium.
An unrelated pre-existing `user-node/docs/wallet-storage.md` edit was preserved.

The final lab generated its own one-validator QBFT chain **1337**, synthetic
validator/Managed/Shared custody, accounts and signing-enabled credentials.
Real Wallet SQLite + Unix HTTP, real Gateway signing journal + HTTP API, real
EVM execution; no mocked confirmations. Gateway bootstrap used existing
test fixtures through a temporary Go overlay, not production signup or VPS
configuration. Shared rule existed only in that test process.

| Evidence | Final local result |
|---|---|
| Contract | `0xb2BDc019C2f295F9E61b6a963DA14748B915eB56` |
| Actual Shared signer | `0x15e8a09E63cC3be0108Bd33CdE9fC2C3Fae67587` |
| Browser event | block **16**, `2027-01-01T08:20:56Z` |
| Browser tx | `0xd548eb90296afe9224344e1dc92d9d6bc9abc9f06c90516c5fef5d39340d54fa` |
| curl event | block **18**, `2027-01-01T08:20:58Z` |
| curl tx | `0xdb7a2c2b41e35c8114689d1f07509ccdef19b5bd746280897177292684d5a5a8` |

Both receipts: successful, zero effective gas price, correct Shared sender.
The harness independently read both `recordedAt(bytes32)` values and receipts
through real RPC. Exactly **two Shared journal reservations/executions**:
browser and curl. The separate deployment used a local Managed account; the
Log process had only the backend bearer, never an application private key.

### Checks and actual results

- `GOCACHE=/tmp/opencode/go-cache make test`: **8 Go tests PASS**;
  `go vet ./...`, `node --check web/app.js` PASS.
- `GOCACHE=/tmp/opencode/go-cache go test -race -v ./...`:
  **8 PASS, 0 FAIL, 0 SKIP**, 2.120 s package time.
- `scripts/lab.py`: **1 integration test PASS**, 10.881 s package time.
  Actual browser event → pending (no premature confirmation) → canonical
  receipt/block/time/hash; English/Russian active results; 390px mobile viewport
  without overflow; receipt export action, imported receipt comparison with
  matching and changed event; tab reload recovery; curl original retry with
  identical hash; changed-body **409**; backend restart retained the same
  request/hash/confirmation; no second Shared execution on retries.
- Empty Shared scope refused the real signing request **403** before the rule
  was restored in the test fixture.
- Focused negatives: invalid/extra/oversized-format input, cross-origin/Host
  rejection, idempotency conflict, public registration/read limits, exclusive
  writer, corrupt state, changed deployment identity, wrong signing mode,
  RPC budget, lost acknowledgement retaining durable pending intent, missing
  receipt invalidating a previously cached confirmation.
- Static Linux binary build PASS. Generated contract artifact reproduced with
  the stated compiler. Browser and Python SHA-256 calculations matched.
- `python3 scripts/check_deploy.py`: isolated Nginx configuration syntax **PASS**,
  without starting/reloading a service. Workstation Nginx printed its default
  error-log permission warning before successfully validating the custom config.
- `systemd-analyze verify deploy/faravel-log.service` was **not a native PASS**:
  candidate `/opt/faravel-log/current/faravel-log` is intentionally not installed;
  this workstation also reports unrelated netplan/snapd unit diagnostics.
  Native unit activation remains a separate host gate.

Ignored local evidence: `artifacts/lab/acceptance.log`, `browser-confirmed.json`,
`curl.json`, `browser-receipt.json`, `mobile-ru.png`, and local Besu/Chromium logs.
Synthetic temporary services/data/keys were stopped and removed. These are
local test addresses, not candidate production deployment identities.

Early lab attempts failed in the browser harness: Chrome exposed its extension
target before the page target, and navigation replaced the initial execution
context. The harness now selects a page, disables extensions, and waits for
the committed app document. The final actual scenario passed; those failures
were not skipped or hidden behind a fixture confirmation.

## BaaS developer experience

**What works well:** a normal backend can submit one small JSON body to
`/api/transactions`, with its existing bearer, a stable request ID and no
private-key library, nonce allocator or transaction encoder. BaaS owns custody,
signing, durable retries and nonce recovery. Ordinary `/rpc` reads complete the
flow. This app has **zero Go module dependencies**.

**Observed integration difficulties / product follow-ups (not implemented):**

1. **Shared is account selection, not a request constraint.** The key must have
   `signing:true`; Wallet's saved mode determines signing. A developer cannot
   require `mode=shared` atomically in the signing request, and the mode endpoint
   is session-authenticated rather than bearer-readable. A paid account
   accidentally selected Managed could sign before this app detects the returned
   mode/signer. Candidate deployment therefore requires a dedicated **Free**
   account (Managed writes forbidden), Shared selected, no plan upgrades/sharing.
   An optional expected-mode/expected-signer precondition would make integrations
   safer. This limitation is disclosed, not bypassed with a private key.
2. **A new demo is not immediately permissionless.** Shared defaults deny, and
   the operator must first deploy/review the contract, checksum its address,
   compile the selector and runtime Keccak hash, then approve the exact tuple.
   Real empty-scope refusal was 403. No live scope was expanded in this task.
3. **`submitted` is not confirmed.** The app must implement receipt polling,
   execution-status validation, canonical block/inclusion and transaction binding.
   There is no combined confirmation endpoint/webhook/SDK in this flow. This is
   doable with ordinary RPC but substantially more code than the signing POST.
4. **Stable retry material must precede the network call.** Both HTTP errors and
   lost acknowledgements can mean a retained send. Persist ID, exact body and
   the receipt salt before sending. Do not generate a new UUID after a timeout.
   An app-side missing hash needs an explicit same-ID retry; BaaS may already
   have completed it in its independent reconciler.
5. **Quotas are layered.** Public app quota, BaaS request budget, account signing
   allowance and Shared global allowance can fail independently. Even same-ID
   API retries consume request budget. An eventual metadata endpoint with mode,
   reviewed methods and remaining limits would reduce manual onboarding.
6. **ABI/calldata is still the caller's responsibility.** This example needs
   only one selector and one bytes32 argument, so it avoids a large EVM SDK.
   Production integrations need documented encoding/receipt-binding examples.

## Remaining gates

- Director review/acceptance of this local candidate and mode-selection caveat.
- Separate approved chain deployment and Shared scope expansion; exact production
  chain/genesis/contract/runtime/signer evidence and protected backend credential.
- VPS2/native systemd and additive Nginx activation, with existing application
  and continuous RPC safety checks. No such effects were attempted here.
- The Alpha chain is resettable. This is not a durable production audit log,
  identity proof, independent finality verifier or high-throughput IoT service.

## Production activation

2027-01-02 local checkpoint; chain receipts use UTC (2027-01-01).
**Live: https://dapps.faravel.app/log/**. Director authorized deployment, exact
Shared scope addition, the disclosed brief Gateway restart and live test.
This engineering result is not Director acceptance or a maturity-stage change.

Ordinary existing-account authorization received through the temporary
same-origin connection page. Existing Log/Shared project retained; temporary
Default/Managed deployment key revoked. No new BaaS accounts/projects, mode
changes, auth-state edits or app private key. Seven focused onboarding tests,
HTTP/CSP/cross-site guards and production Chromium anonymous-denial PASS.

| Evidence | Actual result |
| --- | --- |
| Chain / genesis | `10005` / `0xaafe701401ded390969e1a3fc85f735ebf46dbbd3c8529fa6b30665e5c0e5d68` |
| Contract | `0x507ed2b368c7B9B5edEe829E9F4bc165A931C1b0` |
| Deployment transaction | `0xff0d166b7919fd2865112a00b3b596d00a35e5c682ecd2d1191f7a648ff6a494`, successful canonical receipt, exact artifact runtime |
| Record selector / runtime Keccak | `0xb5c645bd` / `0x32ce9c9e3209aabd27544f5c96627ca56547148cbd5f15f54a085426dc64fee8` |
| App executable SHA-256 | `1df8a12bfc02577a42780467db72042ee6f5cb85c391418e12e8ad5febd125a0` |
| Browser record ID | `7c57011d-9103-4b85-9a6e-75374ea0865f` |
| Record transaction | `0x48f517799c92c0f34c63e3f8543ffb1a941077f49cbc6a16df01d13af03862b8` |
| Canonical block / UTC time | **14895**, `2027-01-01T21:40:31Z` |
| Independent public RPC | status **1**, effective gas price **0**, exact Shared sender, contract/calldata, canonical inclusion, `recordedAt` equals block timestamp |
| Shared sender | `0xE4AD1d5BbD5F3f92b68DbD0Ef58d4cedfb6a3E30` |
| Public Chromium | actual registration → pending → confirmed; EN/RU, 390px, tab recovery PASS |
| Receipt | real file import, exact-event match and mismatch, fresh canonical confirmation PASS |
| Public HTTP retry | same ID/body retains exact hash; changed body **409**; one Log project signing record |
| Log-only restart | retained same ID/hash and canonical confirmation; unrelated process identities unchanged |
| Health / isolation | Log page/live/ready and Proof **200**; native configurator check/Service Identity Gate PASS; public RPC **10/10** |
| Protected state | **11/11** designated file hashes retained through activation and Log restart |

Scope applied via native installed configurator, preserving the original rule
and exact platform component selection. Only Gateway underwent the authorized
scope-related restart. Wallet **91252**, Proof **72031**, User **41333**, Nginx
**57369** retained process/start identities; Gateway became **93885**.
Log enabled and running as its own unprivileged OS service; backend credential
root-only through systemd LoadCredential. Temporary onboarding service stopped,
temporary online route removed, protected recovery evidence retained.
The app remains a small quota-limited Alpha demonstration; chain history may reset.
