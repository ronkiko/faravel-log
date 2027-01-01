"""Actual browser + curl acceptance against a localhost Log/Gateway/Besu lab."""
import base64
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from cdp import CDP

root = Path(__file__).resolve().parent.parent
base = sys.argv[1]
assert base.startswith("http://127.0.0.1:")
output = root / "artifacts/lab"
output.mkdir(parents=True, exist_ok=True)


def api(path, body=None, request_id=None):
    headers = {}
    if body is not None:
        headers = {"Content-Type": "application/json", "Idempotency-Key": request_id}
    req = Request(base+path, data=json.dumps(body).encode() if body is not None else None, headers=headers)
    try:
        with urlopen(req, timeout=35) as response:
            return response.status, json.load(response)
    except HTTPError as error:
        return error.code, json.load(error)


if "--restart" in sys.argv:
    saved = json.loads((output / "curl.json").read_text())
    code, out = api("/log/api/records/"+saved["id"])
    assert code == 200 and out["record"]["status"] == "confirmed", (code, out)
    assert out["record"]["transaction_hash"] == saved["transaction_hash"]
    code, replay = api("/log/api/records", {"commitment": saved["commitment"]}, saved["id"])
    assert code == 202 and replay["record"]["transaction_hash"] == saved["transaction_hash"]
    print("PASS restart: same request, hash, canonical confirmation")
    sys.exit(0)

browser_binary = shutil.which("google-chrome") or shutil.which("chromium")
assert browser_binary, "Chromium required"
with tempfile.TemporaryDirectory(prefix="log-browser-", dir="/tmp/opencode", ignore_cleanup_errors=True) as profile:
    with (output / "chromium.log").open("w") as log:
        browser = subprocess.Popen([browser_binary, "--headless", "--no-sandbox", "--disable-gpu",
                                    "--disable-extensions", "--disable-dev-shm-usage",
                                    "--disable-background-networking", "--no-first-run",
                                    "--remote-debugging-address=127.0.0.1", "--remote-debugging-port=0",
                                    "--user-data-dir="+profile, base+"/log/"], stdout=log, stderr=log)
        try:
            portfile = Path(profile) / "DevToolsActivePort"
            for _ in range(100):
                if portfile.exists():
                    break
                time.sleep(.1)
            port = portfile.read_text().splitlines()[0]
            with urlopen("http://127.0.0.1:"+port+"/json") as response:
                tab = next(item for item in json.load(response) if item["type"] == "page")
            cdp = CDP(tab["webSocketDebuggerUrl"])
            cdp.call("Page.enable")
            for _ in range(100):
                try:
                    if cdp.js("location.href.includes('/log/') && !!document.getElementById('register') && typeof commitment==='function'"):
                        break
                except RuntimeError:
                    pass  # Navigation replaced the initial about:blank context.
                time.sleep(.1)
            else:
                raise RuntimeError(cdp.js("({url:location.href,html:document.documentElement.outerHTML})"))
            assert cdp.js("document.documentElement.lang") == "en"
            event = "sensor-7: temperature 21.4 C\nlocal demonstration"
            cdp.js(f"document.getElementById('event').value={json.dumps(event)}")
            cdp.js("document.getElementById('register').click()")
            cdp.wait("current && !busy && shown && shown.transaction_hash")
            saved = cdp.js("({...current})")
            assert saved["commitment"] == "0x"+hashlib.sha256(b"Faravel Log v1\n"+bytes.fromhex(saved["salt"])+event.encode()).hexdigest()
            assert cdp.js("shown.status") == "pending", "submission must not claim confirmation"
            for _ in range(20):
                cdp.js("document.getElementById('check').click()")
                cdp.wait("!busy")
                if cdp.js("shown.status") == "confirmed":
                    break
                time.sleep(.3)
            assert cdp.js("shown.status") == "confirmed"
            assert cdp.js("shown.block>0 && !!shown.time && !!shown.transaction_hash")
            confirmed = cdp.js("({...shown})")
            cdp.js("document.getElementById('language').click()")
            assert cdp.js("document.documentElement.lang==='ru' && document.getElementById('status').textContent==='Записано в блокчейне'")
            cdp.call("Emulation.setDeviceMetricsOverride", width=390, height=844, deviceScaleFactor=1, mobile=True)
            assert cdp.js("document.documentElement.scrollWidth<=innerWidth")
            png = cdp.call("Page.captureScreenshot", format="png")["data"]
            (output / "mobile-ru.png").write_bytes(base64.b64decode(png))
            cdp.call("Emulation.clearDeviceMetricsOverride")
            cdp.js("document.getElementById('language').click()")
            cdp.js("document.getElementById('save').click()")
            # Load the actual exported receipt via the file input's supported DOM API.
            receipt_file = output / "browser-receipt.json"
            receipt_file.write_text(json.dumps(saved))
            doc = cdp.call("DOM.getDocument")
            node = cdp.call("DOM.querySelector", nodeId=doc["root"]["nodeId"], selector="#receipt")["nodeId"]
            cdp.call("DOM.setFileInputFiles", nodeId=node, files=[str(receipt_file)])
            cdp.js("document.getElementById('compare').click()")
            cdp.wait("!busy && document.getElementById('comparison').textContent.includes('matches')")
            cdp.js("document.getElementById('event').value='changed event';document.getElementById('compare').click()")
            cdp.wait("!busy && document.getElementById('comparison').textContent.includes('does not match')")
            cdp.call("Page.reload")
            cdp.wait("current && document.getElementById('status')")
            assert cdp.js("current.id") == saved["id"]
            assert cdp.js("document.getElementById('register').disabled")
            cdp.js("document.getElementById('check').click()")
            cdp.wait("!busy && shown && shown.status==='confirmed'")
            (output / "browser-confirmed.json").write_text(json.dumps(confirmed, indent=2))
            print("PASS Chromium: event -> pending -> canonical block/time/hash; EN/RU; 390px; receipt match/mismatch; reload recovery")
        finally:
            browser.terminate()
            browser.wait(timeout=15)

salt = os.urandom(32)
digest = "0x"+hashlib.sha256(b"Faravel Log v1\n"+salt+b"curl device event").hexdigest()
request_id = "curl-local-event-0001"
body = json.dumps({"commitment": digest})
cmd = ["curl", "--fail-with-body", "--silent", "--show-error", base+"/log/api/records",
       "-H", "Content-Type: application/json", "-H", "Idempotency-Key: "+request_id, "-d", body]
record = json.loads(subprocess.check_output(cmd))["record"]
again = json.loads(subprocess.check_output(cmd))["record"]
assert record["transaction_hash"] == again["transaction_hash"] and record["status"] == "pending"
code, conflict = api("/log/api/records", {"commitment": "0x"+"f"*64}, request_id)
assert code == 409, (code, conflict)
for _ in range(20):
    code, out = api("/log/api/records/"+request_id)
    if code == 200 and out["record"]["status"] == "confirmed":
        break
    time.sleep(.3)
assert code == 200 and out["record"]["status"] == "confirmed", (code, out)
(output / "curl.json").write_text(json.dumps(out["record"], indent=2))
print("PASS curl: public API, idempotent retry same hash, changed-body 409, confirmed block/time/hash")
