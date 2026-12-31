import unittest
from uuid import uuid4

from fastapi.testclient import TestClient
from pydantic import ValidationError

from app import create_app
from contracts import Comparison
from export_contract import app, snapshot, target


class ApiContracts(unittest.TestCase):
    def test_no_contract_drift(self):
        self.assertEqual(target.read_text(encoding="utf-8"), snapshot())

    def test_success_schemas(self):
        paths = app.openapi()["paths"]
        for suffix, method, model in [
            ("example", "get", "Preview"),
            ("revisions", "get", "Catalog"),
            ("revisions", "post", "Revision"),
            ("revisions/{key}", "get", "Revision"),
            ("revisions/{key}/evidence", "get", "Evidence"),
            ("revisions/{key}/compare/{base}", "get", "Comparison"),
        ]:
            resp = paths["/api/" + suffix][method]["responses"]["200"]["content"]
            self.assertEqual(
                resp["application/json"]["schema"]["$ref"],
                "#/components/schemas/" + model,
            )
        source = paths["/api/revisions/{key}/source"]["get"]["responses"]["200"][
            "content"
        ]
        self.assertEqual(set(source), {"application/octet-stream"})

    def test_unmatched_has_no_delta(self):
        data = {
            "baseline": uuid4(),
            "target": uuid4(),
            "previous_minimum": 100,
            "unmatched_before": [],
            "method": "fixture",
            "rows": [{"change": "Unmatched", "after": uuid4()}],
        }
        result = Comparison.model_validate(data)
        self.assertNotIn("delta", result.model_dump()["rows"][0])
        data["rows"][0]["delta"] = 0
        with self.assertRaises(ValidationError):
            Comparison.model_validate(data)

    def test_real_preview(self):
        with TestClient(
            create_app("demo"), base_url="http://127.0.0.1", client=("127.0.0.1", 50000)
        ) as client:
            r = client.get("/api/example")
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.json()["pairs"][0]["deficit"], 35)
            self.assertEqual(len(r.json()["parts"]), 2)
