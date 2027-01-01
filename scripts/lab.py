"""Fresh local chain only. Requires Besu 26.12.1, Java 25, Go and Chromium.

BESU_HOME / JAVA_HOME select installed tools; USER_NODE points at the current
unmodified user-node checkout. Temporary Go overlay exposes its real Gateway.
"""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
from urllib.request import Request, urlopen

root = Path(__file__).resolve().parent.parent
node = Path(os.environ["USER_NODE"]).resolve()
besu = Path(os.environ["BESU_HOME"]) / "bin/besu"
env = dict(os.environ, JAVA_OPTS="-Xmx512m", GOCACHE="/tmp/opencode/go-cache",
           FARAVEL_LOG_ROOT=str(root), FARAVEL_SIGNING_LOCAL_BESU="http://127.0.0.1:18546")
output = root / "artifacts/lab"
output.mkdir(parents=True, exist_ok=True)
subprocess.run(["make", "build"], cwd=root, env=env, check=True)
with tempfile.TemporaryDirectory(prefix="faravel-log-lab-", dir="/tmp/opencode") as temp:
    work = Path(temp)
    config = {"genesis": {
        "config": {"chainId": 1337, "berlinBlock": 0, "londonBlock": 0, "zeroBaseFee": True,
                   "qbft": {"blockperiodseconds": 1, "emptyblockperiodseconds": 1,
                            "epochlength": 30000, "requesttimeoutseconds": 2}},
        "nonce": "0x0", "timestamp": "0x0", "gasLimit": "0x1c9c380", "difficulty": "0x1",
        "mixHash": "0x63746963616c2062797a616e74696e65206661756c7420746f6c6572616e6365",
        "coinbase": "0x"+"0"*40, "alloc": {}},
        "blockchain": {"nodes": {"generate": True, "count": 1}}}
    (work / "config.json").write_text(json.dumps(config))
    subprocess.run([str(besu), "operator", "generate-blockchain-config",
                    "--config-file="+str(work / "config.json"),
                    "--to="+str(work / "network"), "--private-key-file-name=key"], env=env, check=True,
                   stdout=subprocess.DEVNULL)
    key = next((work / "network/keys").glob("*/key"))
    args = [str(besu), "--data-path="+str(work / "data"),
            "--genesis-file="+str(work / "network/genesis.json"), "--node-private-key-file="+str(key),
            "--network-id=1337", "--sync-mode=FULL", "--p2p-host=127.0.0.1", "--p2p-port=30316",
            "--discovery-enabled=false", "--bootnodes=", "--rpc-http-enabled=true",
            "--rpc-http-host=127.0.0.1", "--rpc-http-port=18546", "--rpc-http-api=ETH,NET,WEB3,QBFT",
            "--host-allowlist=localhost,127.0.0.1", "--min-gas-price=0", "--tx-pool-enable-balance-check=false"]
    overlay = work / "overlay.json"
    overlay.write_text(json.dumps({"Replace": {
        str(node / "internal/blockchain/api/faravel_log_lab_test.go"):
            str(root / "scripts/baas_lab_test.go.txt")}}))
    with (output / "besu.log").open("w") as log:
        process = subprocess.Popen(args, env=env, stdout=log, stderr=subprocess.STDOUT)
        try:
            for _ in range(240):
                if process.poll() is not None:
                    raise RuntimeError("Besu exited: see artifacts/lab/besu.log")
                try:
                    req = Request(env["FARAVEL_SIGNING_LOCAL_BESU"],
                                  data=b'{"jsonrpc":"2.0","id":1,"method":"eth_chainId","params":[]}',
                                  headers={"Content-Type": "application/json"})
                    with urlopen(req, timeout=1) as response:
                        assert json.load(response)["result"] == "0x539"
                    break
                except OSError:
                    time.sleep(.25)
            else:
                raise RuntimeError("Besu readiness timeout")
            result = subprocess.run(["go", "test", "-overlay", str(overlay), "./internal/blockchain/api",
                                     "-run", "^TestFaravelLogLab$", "-v", "-count=1", "-timeout=180s"],
                                    cwd=node, env=env, text=True, stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, timeout=200)
            (output / "acceptance.log").write_text(result.stdout)
            print(result.stdout)
            if result.returncode:
                raise SystemExit(result.returncode)
        finally:
            process.terminate()
            process.wait(timeout=25)
