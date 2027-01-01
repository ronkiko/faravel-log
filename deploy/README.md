# /log/ deployment

The live URL is https://dapps.faravel.app/log/. These application assets are
not an alternate Faravel node deployer or permission for unrelated operations.
Log is a separate application, independent of Proof and the Blockchain runtime.

## Active production contract

The Director approved bounded Log installation, public-API contract deployment,
the exact additional Shared rule, the necessary brief Gateway restart and a live
registration check. Ordinary account authorization was received through the
temporary same-origin `/faravel-log-connect/` page. Its credentials never
returned to the browser; no cookie was exported.

- Existing **Faravel Log / Shared** project: permanent backend signing key.
- Existing **Default / Managed** project: temporary contract-deployment key,
  revoked after canonical receipt/runtime verification.
- No new BaaS account/project, existing-key transfer, project-mode change,
  account-state edit, application private key or BaaS architecture change.
- Contract on chain **10005**:
  `0x507ed2b368c7B9B5edEe829E9F4bc165A931C1b0`.
- Selector `0xb5c645bd`; runtime Keccak-256
  `0x32ce9c9e3209aabd27544f5c96627ca56547148cbd5f15f54a085426dc64fee8`.
- Existing Shared rule retained. Scope applied through the installed native
  `configure.sh reconfigure --shared-calls … --yes`, not a manual Gateway edit.
- Onboarding service stopped and its temporary Nginx route removed by native
  reconfiguration. Credential/receipt recovery state remains protected.
- Separate `faravel-log.service` is enabled. Only Log restarted for its own
  persistence check; Wallet/Proof/User and Nginx process identities retained.

`scripts/connect.py` is a narrowly scoped one-time onboarding helper, not a
general account-management endpoint. It requires the actual existing account
session and rejects anonymous, foreign-account and cross-site requests.
Do not re-enable it for routine app operation.

## Historical pre-Projects proposal (superseded)

The following original review list predates project-bound keys. Its separate
Free-account requirement is superseded by the existing Shared project above;
it is not a current deployment instruction.

1. Review candidate/QA and the API mode-selection limitation in ACCEPTANCE.md.
2. Approve one deployment transaction on the selected Alpha chain using the
   ordinary authorized Managed/deployment workflow. Log itself never deploys.
   Record receipt, checksum address, exact runtime and Keccak-256 runtime hash.
3. Approve adding **only** that address, `record(bytes32)` selector from
   `contract.json`, and exact runtime hash to existing Shared scope. Preserve
   the existing test rule. No admin/proxy/generic methods exist in this contract.
4. Approve a dedicated **Free**, Shared-selected account and signing-enabled
   API key. Free prevents Managed writes even if its mode is changed. Do not
   upgrade or share the account; runtime rejects unexpected signer/mode, but
   rejection is after the API may have signed. Current API cannot assert mode
   before signing. Any account-plan change needs a separate review.
5. Approve installation/activation of only `faravel-log.service`, its files and
   this additive Nginx `/log/` include. No Gateway restart is part of app-only
   activation; any separately approved scope operation has its own RPC impact.

## Prepared isolation

- Static Go binary and embedded web assets: immutable
  `/opt/faravel-log/<candidate-id>/faravel-log`, selected by `current`.
- Separate unprivileged `faravel-log` system user. No wallet, private application
  key, sudo permission, access to Gateway custody or Proof state.
- `/etc/faravel-log/settings`: root-owned deployment identity; use
  `settings.example` after receipt/runtime verification, never invent an address.
- `/etc/faravel-log/api-key`: 0600 root-only, systemd `LoadCredential`.
  Never put the bearer in settings, argv, URLs, browser, shell history or logs.
- `/var/lib/faravel-log`: 0700; durable 0600 journal/counter and exclusive lock.
  Retain this directory on upgrades. Do not run a second active instance,
  clear quotas, restore an older journal after effects, or change its deployment
  identity. A changed chain/contract/signer fails closed.
- Add `log.location.conf` inside the existing TLS server only. Preserve every
  pre-existing location, TLS setting and app. Validate with `nginx -t` and
  graceful reload; never replace the whole vhost or restart Proof/Gateway.
- Global limits require no trust in forwarded visitor headers.

## Future approved verification and recovery

Before activation record existing Nginx configuration and independent application
HTTP/process identities. Check startup identity guard and `/log/health/live`,
`/log/health/ready`; these health endpoints do not claim fresh chain availability.
Exercise one approved synthetic event, pending/confirmation, receipt comparison,
same-ID retry and curl. Check Proof/other apps and continuous ordinary RPC remain
unchanged; do not run their registration flows.

App recovery stops only Log and removes/disables only the new `/log/` include
with a validated graceful reload, or selects its previous verified binary.
Keep Log journal/credentials and any chain records. An included transaction
cannot be rolled back by stopping the app. Do not remove/rewrite Shared rules,
restore Gateway/Wallet state, or restart unrelated services as an implicit repair.

The systemd/Nginx assets are now exercised on VPS2; host SELinux is already
Disabled and was not changed. Native configurator check, live health, exact
runtime/receipt and protected-state checks passed; see production acceptance.
