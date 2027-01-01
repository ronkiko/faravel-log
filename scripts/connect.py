"""Temporary, same-origin Log onboarding using only ordinary public BaaS APIs.

No account/session database access, cookie persistence, application private key,
new account, project-mode changes, or credentials returned to the browser.
"""
import json
import os
from pathlib import Path
import secrets
from http.server import BaseHTTPRequestHandler, HTTPServer
import time
import urllib.error
import urllib.request

from authorize import LOG_PROJECT, DEPLOY_PROJECT, validate_projects

ORIGIN = "https://blockchain.faravel.app"
PREFIX = "/faravel-log-connect/"
OWNER = "account:69afd6b01f9dabc8"
CHAIN = "0x2715"
GENESIS = "0xaafe701401ded390969e1a3fc85f735ebf46dbbd3c8529fa6b30665e5c0e5d68"
STATE = Path(os.environ.get("LOG_CONNECT_STATE", "/var/lib/faravel-log-connect"))
ARTIFACT = Path(__file__).resolve().parent.parent / "contract.json"


class Failure(Exception):
    def __init__(self, code):
        self.code = code


def save(name, value):
    path = STATE / name
    temporary = STATE / (name + ".tmp")
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as stream:
        json.dump(value, stream)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)
    fd = os.open(STATE, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def load(name):
    path = STATE / name
    return json.loads(path.read_text()) if path.exists() else None


def api(method, path, body=None, cookie=None, key=None, request_id=None):
    headers = {"Content-Type": "application/json", "Origin": ORIGIN}
    if cookie:
        headers["Cookie"] = cookie
    if key:
        headers["Authorization"] = "Bearer " + key
    if request_id:
        headers["Idempotency-Key"] = request_id
    request = urllib.request.Request(ORIGIN + path, method=method, headers=headers,
                                    data=None if body is None else json.dumps(body).encode())
    # No automatic redirect may carry cookies or bearers to another origin.
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None
    try:
        with urllib.request.build_opener(NoRedirect).open(request, timeout=25) as response:
            return json.loads(response.read(256 * 1024))
    except urllib.error.HTTPError as error:
        raise Failure("api_http_" + str(error.code)) from None
    except Exception:
        raise Failure("api_transport_or_response") from None


def rpc(key, method, params):
    response = api("POST", "/rpc", dict(jsonrpc="2.0", id=1, method=method, params=params), key=key)
    if "error" in response or "result" not in response:
        raise Failure("rpc_rejected")
    return response["result"]


def credential(cookie, name, project, label):
    retained = load(name + "-credential.json")
    if retained:
        if retained["key"]["project_id"] != project or not retained["key"]["signing"]:
            raise Failure("credential_identity")
        return retained
    keys = api("GET", "/api/keys", cookie=cookie)["keys"]
    if any(key["label"] == label for key in keys):
        # A lost create response is not permission to create another key.
        raise Failure("credential_response_recovery_required")
    retained = api("POST", "/api/keys", {"label": label, "project_id": project, "signing": True},
                   cookie=cookie)
    save(name + "-credential.json", retained)
    if (not retained.get("value") or retained["key"]["project_id"] != project
            or not retained["key"]["signing"]):
        raise Failure("credential_identity")
    return retained


def connect(cookie):
    session = api("GET", "/api/session", cookie=cookie)
    if not session.get("authenticated") or session.get("account", {}).get("id") != OWNER:
        raise Failure("sign_in_existing_account")
    validate_projects(api("GET", "/api/projects", cookie=cookie))
    if load("complete.json"):
        return
    artifact = json.loads(ARTIFACT.read_text())
    deployment = load("deployment.json")
    if not deployment:
        retained = credential(cookie, "deployment", DEPLOY_PROJECT, "Faravel Log temporary deployment")
        key = retained["value"]
        if rpc(key, "eth_chainId", []) != CHAIN:
            raise Failure("chain_identity")
        if rpc(key, "eth_getBlockByNumber", ["0x0", False])["hash"] != GENESIS:
            raise Failure("genesis_identity")
        body = {"data": artifact["bytecode"], "gas": 500000}
        intent = {"request_id": "faravel-log-contract-v1-10005", "body": body}
        previous = load("intent.json")
        if previous and previous != intent:
            raise Failure("changed_deployment_intent")
        save("intent.json", intent)
        transaction = load("transaction.json")
        if not transaction:
            transaction = api("POST", "/api/transactions", body, key=key,
                              request_id=intent["request_id"])
            save("transaction.json", transaction)
        if transaction.get("mode") != "managed" or transaction.get("project_id") != DEPLOY_PROJECT:
            raise Failure("unexpected_deployment_signer_mode")
        receipt = None
        for _ in range(40):
            receipt = rpc(key, "eth_getTransactionReceipt", [transaction["hash"]])
            if receipt:
                break
            time.sleep(1)
        if not receipt:
            raise Failure("deployment_pending_same_request_only")
        if (receipt.get("status") != "0x1" or not receipt.get("contractAddress")
                or receipt["transactionHash"].lower() != transaction["hash"].lower()
                or receipt["from"].lower() != transaction["from"].lower()):
            raise Failure("deployment_receipt")
        block = rpc(key, "eth_getBlockByNumber", [receipt["blockNumber"], False])
        if block["hash"] != receipt["blockHash"] or transaction["hash"] not in block["transactions"]:
            raise Failure("deployment_canonical_inclusion")
        chain_tx = rpc(key, "eth_getTransactionByHash", [transaction["hash"]])
        if (chain_tx["input"].lower() != artifact["bytecode"].lower()
                or chain_tx.get("to") is not None
                or chain_tx["from"].lower() != transaction["from"].lower()):
            raise Failure("deployment_transaction_binding")
        code = rpc(key, "eth_getCode", [receipt["contractAddress"], "latest"])
        if code.lower() != artifact["runtime"].lower():
            raise Failure("deployment_runtime")
        deployment = {"chain_id": CHAIN, "genesis_hash": GENESIS, "receipt": receipt,
                      "transaction": transaction, "runtime": code}
        save("deployment.json", deployment)
    if not load("deployment-revoked.json"):
        retained = load("deployment-credential.json")
        api("DELETE", "/api/keys/" + retained["key"]["id"], cookie=cookie)
        save("deployment-revoked.json", {"revoked": True})
    credential(cookie, "log", LOG_PROJECT, "Faravel Log backend")
    save("complete.json", {"authorized": True})


HTML = """<!doctype html><html lang="ru"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Подключение Faravel Log</title>
<style nonce="NONCE">body{font:18px system-ui;max-width:680px;margin:10vh auto;padding:24px;
background:#101622;color:#edf3fa}a{color:#8ccfff}button{font:inherit;padding:14px;cursor:pointer}
p{line-height:1.6}#status{white-space:pre-wrap}</style>
<h1>Подключение Faravel Log</h1>
<p>Используется ваш существующий аккаунт Faravel. Новые аккаунты не создаются.
Ключи останутся только на сервере, копировать секреты не потребуется.</p>
<p><a href="/account#projects" target="_blank" rel="noopener">Войти в существующий аккаунт</a>
 — если вы ещё не вошли.</p>
<button id="connect">Разрешить подключение Log</button>
<p id="status">Будут созданы ключ Log и временный ключ развёртывания.
Контракт будет развёрнут через публичный Faravel API; временный ключ затем отзывается.
Существующие ключи и режимы проектов не меняются.</p>
<script nonce="NONCE">
const button=document.getElementById('connect'),status=document.getElementById('status');
button.onclick=async()=>{button.disabled=true;status.textContent='Подключение… Не закрывайте страницу.';
try{const r=await fetch('./authorize',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});
const result=await r.json();if(!r.ok)throw Error(result.error);
status.textContent='Авторизация получена, контракт подтверждён в блокчейне. Инженер завершает запуск DApp. Дополнительных действий не требуется.';
}catch(e){status.textContent='Подключение не завершено: '+e.message+'. Если вход ещё не выполнен, войдите по ссылке выше и повторите. Инженер проверит техническую причину; секреты сообщать не нужно.';button.disabled=false;}};
</script></html>"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # Never log cookies, request headers or credential responses.

    def reply(self, status, body, kind="application/json", nonce=None):
        self.send_response(status)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        if nonce:
            self.send_header("Content-Security-Policy", "default-src 'none'; connect-src 'self'; "
                             "script-src 'nonce-%s'; style-src 'nonce-%s'; frame-ancestors 'none'; "
                             "base-uri 'none'; form-action 'self'" % (nonce, nonce))
        self.end_headers()
        self.wfile.write(body.encode())

    def do_GET(self):
        if self.path != PREFIX:
            self.reply(404, "{}")
            return
        nonce = secrets.token_urlsafe(24)
        self.reply(200, HTML.replace("NONCE", nonce), "text/html", nonce)

    def do_POST(self):
        if (self.path != PREFIX + "authorize" or self.headers.get("Origin") != ORIGIN
                or self.headers.get("Sec-Fetch-Site") != "same-origin"
                or self.headers.get("Content-Type") != "application/json"
                or self.headers.get("Content-Length") != "2"
                or self.rfile.read(2) != b"{}"):
            self.reply(403, '{"error":"same_origin_required"}')
            return
        try:
            connect(self.headers.get("Cookie", ""))
        except Failure as error:
            self.reply(409, json.dumps({"error": error.code}))
            return
        except Exception:
            self.reply(503, '{"error":"connection_incomplete_engineer_recovery_required"}')
            return
        self.reply(200, '{"authorized":true}')


if __name__ == "__main__":
    os.umask(0o077)
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    HTTPServer(("127.0.0.1", 8097), Handler).serve_forever()
