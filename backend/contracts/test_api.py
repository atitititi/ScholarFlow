import unittest
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from .api import ROOT, create_app, preview


class Contract(unittest.TestCase):
    def setUp(self):
        self.app = create_app(max_bytes=32)
        self.c = TestClient(self.app, base_url="http://testserver" + ROOT + "/")
        self.a, self.b = self.login("demo_a"), self.login("demo_b")
        self.doc = self.upload(self.a).json()
        self.target = {k: self.doc[k] for k in ("doc_id", "version")}
        self.path = "documents/" + self.doc["doc_id"]
        self.job = "jobs/" + self.doc["job_id"]
        self.query = dict(self.target, query="验证集分数？")

    def login(self, name):
        token = self.c.post("auth/login", json=dict(username=name, password="demo-only")).json()
        return {"Authorization": "Bearer " + token["access_token"], "Idempotency-Key": "case-1"}

    def upload(self, headers, data=b"%PDF-demo"):
        return self.c.post("documents", files={"file": ("paper.pdf", data)}, headers=headers)

    def finish(self, job=None, error=None):
        return self.app.state.complete(UUID(job or self.doc["job_id"]), error)

    def check_error(self, response, status):
        self.assertEqual(response.status_code, status, response.text)
        self.assertEqual(response.json()["request_id"], response.headers["X-Request-ID"])

    def test_auth(self):
        self.check_error(self.c.get("documents"), 401)
        self.check_error(self.c.post("auth/login", json={"username":"demo_a","password":"bad"}), 401)
        self.check_error(self.c.post("chat", headers=self.a, json=dict(self.query, owner_id="B")), 422)

    def test_replay(self):
        self.assertEqual(self.upload(self.a).json(), self.doc)
        self.check_error(self.upload(self.a, b"%PDF-changed"), 409)
        self.assertNotEqual(self.upload(self.b).json()["doc_id"], self.doc["doc_id"])
        self.assertEqual(len(self.c.get("documents", headers=self.a).json()), 1)
        self.assertEqual(self.c.get("documents?offset=1", headers=self.a).json(), [])

    def test_limits(self):
        self.check_error(self.upload(self.a, b"%PDF-" + b"x"*28), 413)
        self.check_error(self.upload(self.a, b"bad"), 422)
        self.check_error(self.c.get("documents?limit=101", headers=self.a), 422)

    def test_scope(self):
        for path in (self.path, self.job, self.job+"/export"):
            self.check_error(self.c.get(path, headers=self.b), 404)
        self.check_error(self.c.post(self.job+"/cancel", headers=self.b), 404)
        self.check_error(self.c.post("search", json=self.query, headers=self.b), 404)
        self.check_error(self.c.delete(self.path, params=self.target, headers=self.b), 404)
        self.check_error(self.c.post("chat", json=dict(self.query, version=str(uuid4())), headers=self.a), 409)
        self.check_error(self.c.post("chat", json=self.query, headers=self.a), 409)

    def test_chat_and_evidence(self):
        self.finish()
        result = self.c.post("chat", json=self.query, headers=self.a).json()
        self.assertEqual(result, self.c.post("chat", json=self.query, headers=self.a).json())
        page = self.c.get(self.path+"/pages/1", params=self.target, headers=self.a).json()
        self.assertEqual(result["citations"], [page])
        self.assertIn("0.81", page["quote"])
        self.query["query"] = "无关"
        self.check_error(self.c.post("chat", json=self.query, headers=self.a), 409)
        missing = self.c.post("chat", json=self.query, headers={**self.a,"Idempotency-Key":"2"})
        self.assertEqual(missing.json()["citations"], [])

    def test_cancel_and_failure(self):
        for _ in range(2):
            self.assertEqual(self.c.post(self.job+"/cancel", headers=self.a).json()["state"], "cancelled")
        self.assertFalse(self.finish())
        other = self.upload(self.b).json()
        self.finish(other["job_id"], "parse_failed")
        self.assertEqual(self.c.get("jobs/"+other["job_id"], headers=self.b).json()["error"], "parse_failed")

    def test_faults(self):
        self.finish()
        for code in (429, 503, 504):
            self.app.state.fault = (code, "simulated_fault")
            r = self.c.post("chat", json=self.query, headers=self.a)
            self.check_error(r, code)
            self.assertEqual(r.json()["retryable"], code != 504)

    def test_retry(self):
        self.finish(error="worker_lost")
        path = self.job + "/retry"
        self.check_error(self.c.post(path, headers=self.b), 404)
        job = self.c.post(path, headers=self.a).json()
        self.assertNotEqual(job["job_id"], self.doc["job_id"])
        self.assertEqual(job, self.c.post(path, headers=self.a).json())
        self.check_error(self.c.post(path, headers={**self.a, "Idempotency-Key":"again"}), 409)
        self.assertFalse(self.finish())
        self.assertTrue(self.finish(job["job_id"]))
        self.assertEqual(self.c.get(self.path, headers=self.a).json()["state"], "ready")

    def test_translation_cancel(self):
        self.finish()
        job = self.c.post("translate", headers=self.a, json=dict(self.target, page=1)).json()
        path = "jobs/" + job["job_id"]
        self.c.post(path + "/cancel", headers=self.a)
        self.assertFalse(self.finish(job["job_id"]))
        self.check_error(self.c.get(path + "/export", headers=self.a), 409)
        self.assertEqual(self.c.get(self.path, headers=self.a).json()["state"], "ready")

    def test_export_then_revoke(self):
        self.finish()
        body = dict(self.target, page=1)
        job = self.c.post("translate", json=body, headers=self.a).json()
        self.assertEqual(job, self.c.post("translate", json=body, headers=self.a).json())
        export = "jobs/" + job["job_id"] + "/export"
        self.check_error(self.c.get(export, headers=self.a), 409)
        self.finish(job["job_id"])
        self.check_error(self.c.get(export, headers=self.b), 404)
        self.assertIn("0.81", self.c.get(export, headers=self.a).json()["translation"])
        self.assertEqual(self.c.delete(self.path, params=self.target, headers=self.a).status_code, 204)
        self.check_error(self.c.get(export, headers=self.a), 404)
        self.check_error(self.c.post("translate", json=body, headers=self.a), 404)
        self.check_error(self.upload(self.a), 404)

    def test_delete_during_import(self):
        self.c.delete(self.path, params=self.target, headers=self.a)
        self.assertFalse(self.finish())
        self.check_error(self.c.get(self.path, headers=self.a), 404)

    def test_preview(self):
        self.c = TestClient(preview(), base_url="http://testserver" + ROOT + "/")
        auth = self.login("demo_a")
        doc = self.upload(auth).json()
        self.assertEqual(self.c.get("jobs/"+doc["job_id"], headers=auth).json()["state"], "ready")
