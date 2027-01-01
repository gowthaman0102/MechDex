"""Unversioned compatibility and Phase 1 UI, only registered for demo mode."""

import json
import uuid
from typing import Annotated

import contracts
import store
from cad import ROOT, calculate, example, read_upload
from compare import compare
from fastapi import Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

STATIC = ROOT / "web"


def install(app, DB):
    def database():
        if not DB:
            raise HTTPException(503, "Demo storage unavailable")
        return store.connect(DB, mode="demo")

    app.mount("/samples", StaticFiles(directory=ROOT / "samples"), name="samples")
    if (STATIC / "assets").exists():
        app.mount("/assets", StaticFiles(directory=STATIC / "assets"), name="assets")
    app.get("/api/example", response_model=contracts.Preview)(example)

    @app.get("/")
    def index():
        return FileResponse(
            STATIC / "index.html"
            if (STATIC / "index.html").exists()
            else ROOT / "legacy.html"
        )

    @app.get("/legacy")
    def legacy():
        return FileResponse(ROOT / "legacy.html")

    @app.get("/api/revisions", response_model=contracts.Catalog)
    def catalog():
        if not DB:
            return {"persistent": False, "items": []}
        with database() as db:
            return {"persistent": True, "items": store.catalog(db)}

    @app.post("/api/revisions", response_model=contracts.Revision)
    def upload(
        file: UploadFile,
        minimum: float = Form(..., ge=0, le=10000),
        project: str = Form(..., max_length=80),
        model: str = Form(..., max_length=80),
        parent: Annotated[uuid.UUID | None, Form()] = None,
    ):
        if not DB:
            raise HTTPException(503, "PostgreSQL is required for revisions.")
        project, model = project.strip(), model.strip()
        if not project or not model or not (project + model).isprintable():
            raise HTTPException(422, "Enter a project and model name.")
        name, raw = read_upload(file)
        data = calculate(raw, minimum)
        for part in data["parts"]:
            part.pop("identity", None)
        with database() as db:
            try:
                return store.save(db, project, model, parent, name, raw, data)
            except ValueError as e:
                raise HTTPException(409, str(e))

    @app.get("/api/revisions/{key}", response_model=contracts.Revision)
    def revision(key: uuid.UUID):
        with database() as db:
            return store.load(db, key)

    @app.get(
        "/api/revisions/{key}/source",
        response_class=Response,
        responses={
            200: {
                "content": {
                    "application/octet-stream": {
                        "schema": {"type": "string", "format": "binary"}
                    }
                }
            }
        },
    )
    def source(key: uuid.UUID):
        with database() as db:
            row = db.execute(
                "SELECT source_step FROM revisions WHERE id=%s", (key,)
            ).fetchone()
            if not row:
                raise HTTPException(404, "Revision missing.")
            return Response(
                bytes(row["source_step"]),
                media_type="application/octet-stream",
                headers={
                    "Content-Disposition": f'attachment; filename="{key}.step"',
                    "X-Content-Type-Options": "nosniff",
                    "Cache-Control": "private, no-store",
                },
            )

    @app.get("/api/revisions/{key}/evidence", response_model=contracts.Evidence)
    def evidence(key: uuid.UUID, response: Response):
        with database() as db:
            response.headers["Content-Disposition"] = (
                f'attachment; filename="MechDex-{key}.json"'
            )
            response.headers["X-Content-Type-Options"] = "nosniff"
            response.headers["Cache-Control"] = "private, no-store"
            return store.load(db, key, False)

    @app.get("/api/revisions/{key}/compare/{base}", response_model=contracts.Comparison)
    def comparison(key: uuid.UUID, base: uuid.UUID):
        with database() as db:
            try:
                return compare(store.load(db, base, False), store.load(db, key, False))
            except ValueError as e:
                raise HTTPException(409, str(e))

    # Compatibility API. The old data is unversioned and cannot establish lineage.
    @app.get("/history")
    def history():
        if not DB:
            return None
        with database() as db:
            return (
                db.cursor(row_factory=store.psycopg.rows.tuple_row)
                .execute(
                    "SELECT id,left(digest,8),data->>'minimum',created FROM reviews ORDER BY created DESC LIMIT 10"
                )
                .fetchall()
            )

    @app.get("/history/{key}")
    def previous(key: uuid.UUID):
        if DB:
            with database() as db:
                row = db.execute(
                    "SELECT data FROM reviews WHERE id=%s", (key,)
                ).fetchone()
                if row:
                    return row["data"]
        raise HTTPException(404, "Missing review")

    @app.post("/review")
    def review(file: UploadFile, minimum: float = Form(..., ge=0, le=10000)):
        _, raw = read_upload(file)
        data = calculate(raw, minimum)
        for part in data["parts"]:
            part.pop("identity", None)
        if DB:
            with database() as db:
                db.execute(
                    "INSERT INTO reviews(id,digest,data) VALUES (%s,%s,%s::jsonb)",
                    (uuid.uuid4(), data["digest"], json.dumps(data)),
                )
        return data
