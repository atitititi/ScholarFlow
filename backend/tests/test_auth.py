import os
import unittest
from unittest.mock import patch
from uuid import uuid4

import jwt
from fastapi.testclient import TestClient

from backend.app.local_config import credential
from backend.app.main import ROOT, create_app


class StartTest(unittest.TestCase):
    def test_config_required(self):
        with patch.dict(os.environ, SCHOLARFLOW_DB=""):
            with self.assertRaisesRegex(ValueError, "SCHOLARFLOW_DB"):
                with TestClient(create_app()):
                    pass

    def test_weak_secret(self):
        with patch.dict(os.environ, SCHOLARFLOW_JWT_SECRET="short"):
            with self.assertRaisesRegex(RuntimeError, "SCHOLARFLOW_JWT_SECRET"):
                credential("jwt_secret")


class AuthTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = cls.enterClassContext(TestClient(create_app()))
        cls.headers = {}
        for name in ("demo_a", "demo_b"):
            result = cls.client.post(ROOT + "/auth/login",
                                     json={"username": name, "password": credential(name)})
            if result.status_code != 200:
                raise AssertionError("请先运行 backend.setup_local")
            cls.headers[name] = {"Authorization": "Bearer " + result.json()["access_token"]}

    def test_register(self):
        from sqlalchemy import delete
        from backend.app.models import User
        path = ROOT + "/auth/register"
        data = dict(username="test_" + uuid4().hex[:22], password=uuid4().hex)
        with patch.dict(os.environ, SCHOLARFLOW_REGISTRATION="0"):
            self.assertEqual(self.client.post(path, json=data).status_code, 403)
        with patch.dict(os.environ, SCHOLARFLOW_REGISTRATION="1"):
            self.assertEqual(self.client.post(path, json={**data, "password":"short"}).status_code, 422)
            result = self.client.post(path, json=data)
            self.assertEqual(result.status_code, 201)
            try:
                headers = {"Authorization": "Bearer " + result.json()["access_token"]}
                self.assertEqual(self.client.get(ROOT + "/auth/me", headers=headers).json()["username"], data["username"])
                self.assertEqual(self.client.get(ROOT + "/shelf", headers=headers).json()["items"], [])
                self.assertEqual(self.client.post(path, json=data).status_code, 409)
                self.assertEqual(self.client.post(ROOT + "/auth/login", json=data).status_code, 200)
            finally:
                with self.client.app.state.engine.begin() as db:
                    db.execute(delete(User).where(User.username == data["username"]))

    def test_identity(self):
        self.assertEqual(self.client.get("/health").status_code, 200)
        ids = set()
        for name, auth in self.headers.items():
            r = self.client.get(ROOT + "/auth/me?owner_id=other", headers={**auth, "X-User": "other"})
            self.assertEqual(r.json()["username"], name)
            self.assertEqual(set(r.json()), {"id", "username"})
            ids.add(r.json()["id"])
        self.assertEqual(len(ids), 2)

    def test_login_errors(self):
        for name in ("demo_a", "unknown"):
            body = {"username": name, "password": "demo-only"}
            r = self.client.post(ROOT + "/auth/login", json=body)
            self.assertEqual(r.status_code, 401)
            self.assertEqual(r.headers["X-Request-ID"], r.json()["request_id"])
            r = self.client.post(ROOT + "/auth/login", json=dict(body, owner_id="demo_b"))
            self.assertEqual(r.status_code, 422)
            self.assertNotIn("demo-only", r.text)

    def test_invalid_tokens(self):
        token = self.headers["demo_a"]["Authorization"].split()[1]
        key = credential("jwt_secret")
        payload = jwt.decode(token, key, algorithms=["HS256"], audience="scholarflow-api")
        bad = [token+"bad", jwt.encode(payload, uuid4().hex, algorithm="HS256")]
        for change in (dict(exp=1), dict(ver=-1), dict(aud="other"), dict(iss="other")):
            bad.append(jwt.encode(dict(payload, **change), key, algorithm="HS256"))
        for headers in [{}] + [{"Authorization": "Bearer " + t} for t in bad]:
            self.assertEqual(self.client.get(ROOT + "/auth/me", headers=headers).status_code, 401)

    def test_swagger_library(self):
        path = ROOT + "/library"
        spec = self.client.get("/openapi.json").json()["paths"][path]["get"]
        self.assertIn("401", spec["responses"])
        self.assertEqual(spec["security"], [{"HTTPBearer": []}])
        valid = self.headers["demo_a"]
        for headers in ({}, {"Authorization": "Bearer " + valid["Authorization"]}):
            self.assertEqual(self.client.get(path, headers=headers).status_code, 401)
        self.assertEqual(self.client.get(path, headers=valid).status_code, 200)

    def test_scope(self):
        for name, auth in self.headers.items():
            other = self.headers["demo_b" if name == "demo_a" else "demo_a"]
            docs = self.client.get(ROOT + "/library", headers=auth).json()
            # Fresh CI databases have empty demo shelves. test_library_boundary
            # independently requires actual documents for two temporary accounts.
            self.assertIsInstance(docs, list)
            if os.environ["SCHOLARFLOW_DB"].startswith("scholarflow_db01_"):
                self.assertTrue(docs, "DB-01 回放库中应包含演示论文")
            for doc in docs:
                path = ROOT + "/library/" + doc["doc_id"]
                self.assertEqual(self.client.get(path, headers=auth).status_code, 200)
                self.assertEqual(self.client.get(path, headers=other).status_code, 404)
            self.assertEqual(self.client.get(ROOT + "/library/" + str(uuid4()), headers=auth).status_code, 404)
