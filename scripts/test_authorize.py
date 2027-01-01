import copy
import json
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import patch

import authorize as auth


class AuthorizationTests(unittest.TestCase):
    def setUp(self):
        self.projects = {"managed_allowed": True, "projects": [
            {"id": auth.LOG_PROJECT, "name": "Faravel Log", "mode": "shared"},
            {"id": auth.DEPLOY_PROJECT, "mode": "managed"},
        ]}

    def test_project_guards(self):
        auth.validate_projects(self.projects)
        for field, value in (("mode", "managed"), ("name", "Other app")):
            changed = copy.deepcopy(self.projects)
            changed["projects"][0][field] = value
            with self.assertRaises(auth.AuthorizationError):
                auth.validate_projects(changed)
        with self.assertRaises(auth.AuthorizationError):
            auth.validate_projects(dict(self.projects, managed_allowed=False))

    def test_private_no_overwrite(self):
        with tempfile.TemporaryDirectory(dir="/tmp/opencode") as directory:
            path = Path(directory) / "credential"
            auth.save_private(path, "synthetic-only")
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            with self.assertRaises(FileExistsError):
                auth.save_private(path, "replacement")

    def test_scoped_creation_and_partial_recovery(self):
        for fail_second in (False, True):
            created = []

            def request(cdp, method, path, body=None):
                if path == "/api/projects":
                    return {"status": 200, "body": self.projects}
                if method == "GET":
                    return {"status": 200, "body": {"keys": []}}
                self.assertEqual((method, path), ("POST", "/api/keys"))
                self.assertTrue(body["signing"])
                created.append(body["project_id"])
                if fail_second and len(created) == 2:
                    return {"status": 503}
                return {"status": 200, "body": {
                    "value": "synthetic-only",
                    "key": dict(id="test-key", **body),
                }}

            with tempfile.TemporaryDirectory(dir="/tmp/opencode") as directory:
                with patch.object(auth, "request", request):
                    if fail_second:
                        with self.assertRaises(auth.AuthorizationError):
                            auth.provision(None, Path(directory))
                    else:
                        auth.provision(None, Path(directory))
                self.assertEqual(created, [auth.LOG_PROJECT, auth.DEPLOY_PROJECT])
                self.assertTrue((Path(directory) / "log.key").exists())

    def test_duplicate_refused_before_mutation(self):
        with patch.object(auth, "request", side_effect=[
            {"status": 200, "body": self.projects},
            {"status": 200, "body": {"keys": [{"label": "Faravel Log backend"}]}},
        ]) as request:
            with self.assertRaises(auth.AuthorizationError):
                auth.provision(None, Path("/unused"))
            self.assertEqual(request.call_count, 2)

    def test_revoke_only_created_temporary_key(self):
        with tempfile.TemporaryDirectory(dir="/tmp/opencode") as directory:
            directory = Path(directory)
            (directory / "deployment.json").write_text(json.dumps({"id": "temporary"}))
            (directory / "deployment-finished").touch()
            with patch.object(auth, "request", return_value={"status": 200}) as request:
                auth.finish(None, directory, 1)
            request.assert_called_once_with(None, "DELETE", "/api/keys/temporary")
            self.assertTrue((directory / "deployment-revoked").exists())


if __name__ == "__main__":
    unittest.main()
