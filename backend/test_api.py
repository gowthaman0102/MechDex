import unittest

from fastapi.testclient import TestClient

from app import create_app


class Smoke(unittest.TestCase):
    def test_api(self):
        with TestClient(
            create_app("demo"), base_url="http://127.0.0.1", client=("127.0.0.1", 50000)
        ) as c:
            self.assertEqual(c.get("/").status_code, 200)
            self.assertEqual(c.get("/legacy").status_code, 200)
            self.assertIsNone(c.get("/history").json())
            self.assertEqual(c.get("/api/me").status_code, 404)
            for gap, status in [(65, "clearance"), (110, "clear"), (-5, "clash")]:
                path = f"gap_{gap}.step"
                r = c.post(
                    "/review",
                    data={"minimum": 100},
                    files={"file": (path, c.get("/samples/" + path).content)},
                )
                self.assertEqual(r.status_code, 200, r.text[:80])
                self.assertEqual(r.json()["pairs"][0]["status"], status)
            for name, limit in [("wrong.pdf", 100), ("wrong.step", -1)]:
                self.assertEqual(
                    c.post(
                        "/review", files={"file": (name, b"")}, data={"minimum": limit}
                    ).status_code,
                    422,
                )
