"""Integration tests. Supply a disposable database with a name ending in _test."""

import os
import secrets
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

import access
import store
from app import create_app

URL = os.getenv("MECHDEX_TEST_URL")
REV = "/api/revisions"
PR = "/api/projects"


def client(app, scheme="https", peer="127.0.0.1"):
    return TestClient(app, base_url=scheme + "://127.0.0.1", client=(peer, 55555))


def login(c, credentials):
    result = c.post("/api/login", json=credentials, headers={"X-CSRF-Token": "login"})
    assert result.status_code == 200, result.status_code
    c.headers["X-CSRF-Token"] = result.json()["csrf"]
    return result


def new_user(c):
    creds = {"username": "test_" + uuid4().hex, "password": secrets.token_urlsafe(24)}
    with store.connect(URL) as db:
        uid = access.provision(db, access.Credentials(**creds))
    assert login(c, creds).json()["id"] == str(uid)
    return str(uid), creds


def project(c):
    pid = c.post(PR, json={"name": "Same label", "minimum": 100}).json()["id"]
    mid = c.post(f"{PR}/{pid}/models", json={"name": "Cover"}).json()["id"]
    return pid, mid


def upload(c, p, m, gap=65, parent=None, minimum=100):
    name = f"gap_{gap}.step"
    fields = {"project_id": p, "model_id": m, "minimum": minimum}
    if parent:
        fields["parent"] = parent
    return c.post(
        REV, data=fields, files={"file": (name, (Path("samples") / name).read_bytes())}
    )


class Boundary(unittest.TestCase):
    def test_fail_closed(self):
        with self.assertRaises(RuntimeError):
            create_app("invalid")
        with self.assertRaises(RuntimeError), client(create_app()):
            pass
        with client(create_app("demo"), "http", "192.0.2.1") as c:
            self.assertEqual(c.get("/legacy").status_code, 403)
        self.assertEqual(
            client(create_app(), "http", "192.0.2.1").get(PR).status_code, 403
        )
        for path, methods in create_app().openapi()["paths"].items():
            for op in methods.values():
                if path != "/api/login":
                    self.assertTrue(op.get("security"), path)


@unittest.skipUnless(URL, "Set MECHDEX_TEST_URL for PostgreSQL integration")
class Protected(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with store.connect(URL) as db:
            if not db.info.dbname.endswith("_test"):
                raise RuntimeError("Use an isolated _test database")
        cls.api = create_app(url=URL)
        cls.owner = cls.enterClassContext(client(cls.api))
        cls.oid, _ = new_user(cls.owner)
        cls.p, cls.m = project(cls.owner)
        cls.a = upload(cls.owner, cls.p, cls.m).json()["id"]
        cls.other = cls.enterClassContext(client(cls.api))
        new_user(cls.other)
        cls.q, cls.n = project(cls.other)
        cls.b = upload(cls.other, cls.q, cls.n).json()["id"]

    def user(self):
        c = self.enterContext(client(self.api))
        uid, creds = new_user(c)
        return c, f"{PR}/{self.p}/members/{uid}", creds

    def test_sessions(self):
        with client(self.api) as c:
            data = {"username": "fixture", "password": secrets.token_urlsafe(24)}
            self.assertEqual(c.post("/api/login", json=data).status_code, 403)
            self.assertEqual(
                c.post(
                    "/api/login", json=data, headers={"X-CSRF-Token": "login"}
                ).status_code,
                401,
            )
            res = c.post("/api/login", json={**data, "extra": 1})
            self.assertEqual(res.status_code, 422)
            self.assertNotIn(data["password"], res.text)
            uid, creds = new_user(c)
            old = c.cookies[access.COOKIE]
            oldcsrf = c.headers["X-CSRF-Token"]
            res = login(c, creds)
            for flag in ["HttpOnly", "Secure", "SameSite=strict", "Max-Age=28800"]:
                self.assertIn(flag, res.headers["set-cookie"])
            token = c.cookies[access.COOKIE]
            self.assertTrue(old != token)
            self.assertEqual(c.get("/api/me").json()["id"], uid)
            with store.connect(URL) as db:
                row = db.execute(
                    "SELECT digest,expires-created AS lifetime FROM sessions WHERE user_id=%s AND revoked IS NULL",
                    (uid,),
                ).fetchone()
                self.assertTrue(row["digest"] == access.digest(token))
                self.assertEqual(row["lifetime"].total_seconds(), 28800)
                self.assertTrue(
                    db.execute("SELECT password_hash FROM users WHERE id=%s", (uid,))
                    .fetchone()["password_hash"]
                    .startswith("$argon2id$")
                )
            other = self.enterContext(client(self.api))
            other.cookies.set(access.COOKIE, old)
            self.assertEqual(other.get(PR).status_code, 401)
            self.assertEqual(
                c.post("/api/logout", headers={"X-CSRF-Token": oldcsrf}).status_code,
                403,
            )
            self.assertEqual(
                c.post(
                    "/api/logout", headers={"Origin": "https://example.invalid"}
                ).status_code,
                403,
            )
            self.assertEqual(c.post("/api/logout").status_code, 204)
            other.cookies.set(access.COOKIE, token)
            self.assertEqual(other.get(PR).status_code, 401)
            login(c, creds)
            with store.connect(URL) as db:
                db.execute(
                    "UPDATE sessions SET expires=now()-interval '1 minute' WHERE user_id=%s",
                    (uid,),
                )
            self.assertEqual(c.get(PR).status_code, 401)
            self.assertEqual(upload(c, self.p, self.m).status_code, 401)

    def test_no_legacy_or_anonymous_access(self):
        with client(self.api) as anon:
            for path in [
                PR,
                REV,
                "/api/example",
                "/api/me",
                *[
                    REV + "/" + self.a + s
                    for s in ("", "/source", "/evidence", "/compare/" + self.b)
                ],
            ]:
                self.assertEqual(anon.get(path).status_code, 401)
            self.assertEqual(upload(anon, self.p, self.m).status_code, 401)
            for c in [anon, self.owner]:
                for path in [
                    "/legacy",
                    "/history",
                    "/history/" + self.a,
                    "/samples/gap_65.step",
                ]:
                    self.assertEqual(c.get(path).status_code, 404)
                self.assertEqual(c.post("/review").status_code, 404)

    def test_scope_and_no_costly_invalid_import(self):
        c = self.owner
        self.assertEqual([p["id"] for p in c.get(PR).json()], [self.p])
        self.assertTrue(
            all(item["project_id"] == self.p for item in c.get(REV).json()["items"])
        )
        for path in [
            f"{PR}/{self.q}/members",
            f"{PR}/{self.q}/models",
            REV + "?project_id=" + self.q,
            *[
                REV + "/" + self.b + s
                for s in ("", "/source", "/evidence", "/compare/" + self.a)
            ],
            REV + "/" + self.a + "/compare/" + self.b,
        ]:
            self.assertEqual(c.get(path).status_code, 404, path)
        before = c.get(REV).json()
        with patch("cad.calculate") as calc:
            for pid, mid, parent in [
                (self.q, self.n, None),
                (self.p, self.n, None),
                (self.p, self.m, self.b),
            ]:
                self.assertEqual(upload(c, pid, mid, parent=parent).status_code, 404)
            self.assertEqual(upload(c, self.p, self.m, minimum=90).status_code, 409)
            self.assertEqual(upload(c, "project name", self.m).status_code, 422)
            calc.assert_not_called()
        self.assertEqual(c.get(REV).json(), before)

    def test_members_and_roles(self):
        c, path, _ = self.user()
        admin = self.owner
        self.assertEqual(
            admin.delete(f"{PR}/{self.p}/members/{self.oid}").status_code, 409
        )
        self.assertEqual(admin.put(path, json={"role": "admin"}).status_code, 422)
        for role in ("engineer", "reviewer", "viewer"):
            self.assertEqual(admin.put(path, json={"role": role}).status_code, 200)
            self.assertEqual(c.get(REV + "/" + self.a).status_code, 200)
            self.assertEqual(
                c.get(REV + "/" + self.a + "/source").status_code,
                200 if role == "engineer" else 403,
            )
            self.assertEqual(
                c.get(REV + "/" + self.a + "/evidence").status_code,
                403 if role == "viewer" else 200,
            )
            self.assertEqual(c.get(f"{PR}/{self.p}/members").status_code, 403)
            self.assertEqual(c.put(path, json={"role": "owner"}).status_code, 403)
            self.assertEqual(
                c.patch(f"{PR}/{self.p}", json={"minimum": 120}).status_code, 403
            )
            if role != "engineer":
                self.assertEqual(upload(c, self.p, self.m).status_code, 403)
                self.assertEqual(
                    c.post(
                        f"{PR}/{self.p}/models", json={"name": "blocked"}
                    ).status_code,
                    403,
                )
        self.assertEqual(admin.delete(path).status_code, 204)
        self.assertEqual(c.get(REV + "/" + self.a).status_code, 404)
        self.assertEqual(c.get(REV).json()["items"], [])

    def test_csrf_and_revocation_during_calculation(self):
        c, path, _ = self.user()
        self.owner.put(path, json={"role": "engineer"})
        before = c.get(REV).json()
        csrf = c.headers.pop("X-CSRF-Token")
        self.assertEqual(upload(c, self.p, self.m).status_code, 403)
        self.assertEqual(
            c.post(PR, json={"name": "invalid", "minimum": 100}).status_code, 403
        )
        c.headers["X-CSRF-Token"] = csrf

        def revoke(*args):
            self.assertEqual(self.owner.delete(path).status_code, 204)
            return {}

        with patch("cad.calculate", side_effect=revoke) as calc:
            self.assertEqual(upload(c, self.p, self.m, 110, self.a).status_code, 404)
            calc.assert_called_once()
        self.assertEqual(self.owner.get(REV).json(), before)

    def test_engineer_revisions(self):
        c, path, _ = self.user()
        self.owner.put(path, json={"role": "engineer"})
        mid = c.post(f"{PR}/{self.p}/models", json={"name": uuid4().hex}).json()["id"]
        a = upload(c, self.p, mid).json()
        b = upload(c, self.p, mid, 110, a["id"]).json()
        self.assertEqual(a["pairs"][0]["deficit"], 35)
        self.assertEqual(b["pairs"][0]["gap"] - 100, 10)
        self.assertEqual(b["review_state"], "Pending review")
        self.assertEqual(upload(c, self.p, mid, 110, a["id"]).json()["id"], b["id"])
        self.assertEqual(upload(c, self.p, mid, -5, a["id"]).status_code, 409)
        base = REV + "/" + b["id"]
        self.assertEqual(
            c.get(base + "/source").content, Path("samples/gap_110.step").read_bytes()
        )
        self.assertNotIn("v", c.get(base + "/evidence").json()["parts"][0])
        row = c.get(base + "/compare/" + a["id"]).json()["rows"][0]
        self.assertEqual((row["delta"], row["change"]), (45, "Resolved"))
        self.assertEqual(
            self.owner.patch(f"{PR}/{self.p}", json={"minimum": 90}).status_code, 200
        )
        try:
            self.assertEqual(upload(c, self.p, mid, 110, b["id"]).status_code, 409)
        finally:
            self.owner.patch(f"{PR}/{self.p}", json={"minimum": 100})

    def test_audit_immutable_and_database_boundary(self):
        with self.assertRaises(RuntimeError):
            store.migrate(URL, "demo")
        with store.connect(URL) as db:
            events = db.execute(
                "SELECT action FROM audit_events WHERE project_id=%s", (self.p,)
            ).fetchall()
            self.assertTrue(
                {"project.create", "model.create", "revision.save_or_retry"}
                <= {e["action"] for e in events}
            )
            for sql in [
                "UPDATE audit_events SET action='test' WHERE false",
                "DELETE FROM audit_events WHERE false",
                "TRUNCATE audit_events",
            ]:
                with (
                    self.assertRaises(store.psycopg.errors.RaiseException),
                    db.transaction(),
                ):
                    db.execute(sql)

    def test_storage_loss_and_wrong_mode(self):
        with self.assertRaises(store.psycopg.OperationalError):
            store.connect(URL, mode="demo")
        with patch("store.connect", side_effect=store.psycopg.OperationalError()):
            self.assertEqual(self.owner.get(REV).status_code, 503)
            self.assertEqual(self.owner.get("/history").status_code, 404)

    def test_bootstrap_and_http_loopback(self):
        import bootstrap

        creds = {
            "username": "fixture_" + uuid4().hex,
            "password": secrets.token_urlsafe(24),
        }
        with (
            patch.dict(os.environ, {"DATABASE_URL": URL, "MECHDEX_MODE": "protected"}),
            patch("sys.argv", ["bootstrap.py", "create-user", creds["username"]]),
            patch("getpass.getpass", return_value=creds["password"]) as hidden,
            patch("builtins.print"),
        ):
            bootstrap.main()
            self.assertEqual(hidden.call_count, 2)
        with client(self.api, "http") as c:
            response = login(c, creds)
            self.assertNotIn("Secure", response.headers["set-cookie"])
            self.assertEqual(c.get("/api/me").status_code, 200)
            self.assertEqual(c.get(PR).json(), [])
