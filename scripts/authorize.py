"""One ordinary browser login; provision only the approved Log credentials.

No session cookie is exported. Run locally with a visible desktop. Credentials
remain in a new 0700 directory, outside Git, and are never printed.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import urllib.request

from cdp import CDP


class AuthorizationError(Exception):
    """Only fixed, credential-free diagnostic messages."""


ORIGIN = "https://blockchain.faravel.app"
LOG_PROJECT = "project-6a18a743462e320c6fcbef31d57fa1a1"
DEPLOY_PROJECT = "project-default-69afd6b01f9dabc8"


def validate_projects(document):
    projects = {p["id"]: p for p in document.get("projects", [])}
    log = projects.get(LOG_PROJECT, {})
    deploy = projects.get(DEPLOY_PROJECT, {})
    if (log.get("name") != "Faravel Log" or log.get("mode") != "shared"
            or deploy.get("mode") != "managed"
            or document.get("managed_allowed") is not True):
        raise AuthorizationError("Expected existing Shared Log / Managed deployment projects unavailable")


def save_private(path, value):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as stream:
        stream.write(value)
        stream.flush()
        os.fsync(stream.fileno())


def request(cdp, method, path, body=None):
    # Keep the session in its ordinary browser; never extract cookies.
    expression = """(async()=>{
      if(location.origin!==%s) throw Error('Wrong origin');
      const r=await fetch(%s,{method:%s,credentials:'same-origin',
        headers:{'Content-Type':'application/json'},body:%s});
      if(!r.ok)return {status:r.status};
      return {status:r.status,body:await r.json()};
    })()""" % (json.dumps(ORIGIN), json.dumps(path), json.dumps(method),
               "undefined" if body is None else json.dumps(json.dumps(body)))
    return cdp.js(expression)


def provision(cdp, directory):
    response = request(cdp, "GET", "/api/projects")
    if response["status"] != 200:
        raise AuthorizationError("Projects authorization unavailable")
    validate_projects(response["body"])
    # Preflight both slots before creating either key. Never transfer old keys.
    keys = request(cdp, "GET", "/api/keys")
    if keys["status"] != 200:
        raise AuthorizationError("Key authorization unavailable")
    labels = {"Faravel Log backend", "Faravel Log temporary deployment"}
    if any(k.get("label") in labels for k in keys["body"].get("keys", [])):
        raise AuthorizationError("Existing integration credential needs recovery; refusing duplicate keys")
    for name, project, label in (
        ("log", LOG_PROJECT, "Faravel Log backend"),
        ("deployment", DEPLOY_PROJECT, "Faravel Log temporary deployment"),
    ):
        response = request(cdp, "POST", "/api/keys",
                           {"project_id": project, "label": label, "signing": True})
        if response["status"] != 200:
            raise AuthorizationError("Key creation failed; inspect retained credential metadata before retry")
        document = response["body"]
        key = document.get("key", {})
        value = document.get("value")
        if not value or key.get("project_id") != project or key.get("signing") is not True:
            raise AuthorizationError("Unexpected key response; no automatic retry")
        # Save each response immediately; a later failure must not lose its key.
        save_private(directory / (name + ".key"), value + "\n")
        save_private(directory / (name + ".json"), json.dumps(key) + "\n")


def finish(cdp, directory, timeout):
    """Retain the authorized browser only until deployment completes or expires."""
    metadata = json.loads((directory / "deployment.json").read_text())
    deadline = time.monotonic() + timeout
    print("Credentials ready. Waiting for engineer completion; no further Director action.",
          flush=True)
    while time.monotonic() < deadline:
        if (directory / "deployment-finished").exists():
            break
        time.sleep(2)
    response = request(cdp, "DELETE", "/api/keys/" + metadata["id"])
    if response["status"] != 200:
        raise AuthorizationError("Temporary deployment key revocation requires recovery")
    save_private(directory / "deployment-revoked", "revoked\n")
    print("Temporary deployment key revoked through ordinary account API.", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", default="/usr/bin/google-chrome")
    parser.add_argument("--timeout", type=int, default=900)
    args = parser.parse_args()
    os.umask(0o077)
    directory = Path(tempfile.mkdtemp(prefix="faravel-log-auth-", dir="/tmp/opencode"))
    profile = directory / "browser"
    profile.mkdir(mode=0o700)
    process = subprocess.Popen([
        args.browser, "--user-data-dir=" + str(profile),
        "--remote-debugging-address=127.0.0.1", "--remote-debugging-port=0",
        "--no-first-run", "--no-default-browser-check",
        ORIGIN + "/account#projects",
    ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print("В открытом окне войдите в существующий аккаунт Faravel. Ключи вручную создавать не нужно.",
          flush=True)
    print("Protected credential directory: " + str(directory), flush=True)
    deadline = time.monotonic() + args.timeout
    cdp = None
    try:
        while time.monotonic() < deadline:
            if process.poll() is not None:
                raise AuthorizationError("Authorization browser closed")
            port_file = profile / "DevToolsActivePort"
            if not port_file.exists():
                time.sleep(1)
                continue
            port = int(port_file.read_text().splitlines()[0])
            with urllib.request.urlopen("http://127.0.0.1:%d/json/list" % port,
                                        timeout=5) as response:
                tabs = json.load(response)
            tab = next((t for t in tabs if t.get("type") == "page"
                        and t.get("url", "").startswith(ORIGIN + "/")), None)
            if tab is None:
                time.sleep(2)
                continue
            cdp = CDP(tab["webSocketDebuggerUrl"])
            try:
                session = request(cdp, "GET", "/api/session")
            except RuntimeError:
                # A real navigation/login can replace the execution context.
                # Only the read-only pre-login probe may retry.
                cdp.sock.close()
                cdp = None
                time.sleep(2)
                continue
            if session["status"] == 200 and session["body"].get("authenticated"):
                if session["body"].get("account", {}).get("id") != "account:69afd6b01f9dabc8":
                    raise AuthorizationError("Not the existing Director account; no keys created")
                provision(cdp, directory)
                print("AUTHORIZED: protected Log and temporary deployment credentials saved.", flush=True)
                finish(cdp, directory, args.timeout)
                return
            cdp.sock.close()
            cdp = None
            time.sleep(2)
        raise AuthorizationError("Authorization time expired; no automatic retry")
    finally:
        if cdp:
            try:
                request(cdp, "DELETE", "/api/session")
            except Exception:
                pass  # A closed/navigating tab must not mask the actual failure.
            finally:
                cdp.sock.close()
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        # Do not emit exception payloads that may contain a credential response.
        print("STOP: authorization incomplete. Inspect metadata; do not create duplicate keys.", flush=True)
        if isinstance(error, AuthorizationError):
            print(str(error), flush=True)
        else:
            import traceback
            print("Diagnostic: " + type(error).__name__ + " at " +
                  " > ".join(f.name + ":" + str(f.lineno)
                             for f in traceback.extract_tb(error.__traceback__)), flush=True)
        raise SystemExit(1)
