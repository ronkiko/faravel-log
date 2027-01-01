import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import connect as c


class ConnectTests(unittest.TestCase):
    def test_anonymous_and_foreign_accounts_never_create_keys(self):
        for session in ({}, {"authenticated": True, "account": {"id": "foreign"}}):
            with patch.object(c, "api", return_value=session) as api:
                with self.assertRaises(c.Failure):
                    c.connect("synthetic-cookie")
                self.assertEqual(api.call_count, 1)

    def test_deploy_verify_revoke_and_idempotent_completion(self):
        artifact = json.loads(c.ARTIFACT.read_text())
        receipt = dict(status="0x1", contractAddress="0x" + "1" * 40,
                       transactionHash="0xhash", blockHash="0xblock",
                       blockNumber="0x10", **{"from": "0xsender"})
        calls = []

        def api(method, path, body=None, **kwargs):
            calls.append((method, path, body))
            if path == "/api/session":
                return {"authenticated": True, "account": {"id": c.OWNER}}
            if path == "/api/projects":
                return {"managed_allowed": True, "projects": [
                    {"id": c.LOG_PROJECT, "name": "Faravel Log", "mode": "shared"},
                    {"id": c.DEPLOY_PROJECT, "mode": "managed"}]}
            if path == "/api/keys" and method == "GET":
                return {"keys": []}
            if path == "/api/keys":
                return {"value": "synthetic-only", "key": dict(id="temporary", **body)}
            if method == "DELETE":
                self.assertEqual(path, "/api/keys/temporary")
                return {}
            if path == "/api/transactions":
                self.assertEqual(kwargs["request_id"], "faravel-log-contract-v1-10005")
                return dict(mode="managed", project_id=c.DEPLOY_PROJECT,
                            hash="0xhash", **{"from": "0xsender"})
            raise AssertionError(path)

        def rpc(key, method, params):
            return {
                "eth_chainId": c.CHAIN,
                "eth_getBlockByNumber": ({"hash": c.GENESIS} if params == ["0x0", False]
                                         else {"hash": "0xblock", "transactions": ["0xhash"]}),
                "eth_getTransactionReceipt": receipt,
                "eth_getTransactionByHash": {"input": artifact["bytecode"], "to": None,
                                            "from": "0xsender"},
                "eth_getCode": artifact["runtime"],
            }[method]

        with tempfile.TemporaryDirectory(dir="/tmp/opencode") as directory:
            with patch.object(c, "STATE", Path(directory)), patch.object(c, "api", api), \
                    patch.object(c, "rpc", rpc):
                c.connect("synthetic-cookie")
                self.assertTrue(c.load("complete.json")["authorized"])
                self.assertTrue(c.load("deployment-revoked.json")["revoked"])
                count = len(calls)
                c.connect("synthetic-cookie")
                self.assertEqual(len(calls), count + 2)
            self.assertEqual(sum(p == "/api/transactions" for _, p, _ in calls), 1)
            state = "".join(p.read_text() for p in Path(directory).iterdir())
            self.assertNotIn("synthetic-cookie", state)


if __name__ == "__main__":
    unittest.main()
