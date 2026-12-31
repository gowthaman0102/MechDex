"""One PostgreSQL transaction stores the source and all evidence for a completed run."""

import hashlib
from pathlib import Path

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb


def connect(url, *, mode=None):
    db = psycopg.connect(url, connect_timeout=4, row_factory=dict_row)
    if mode is not None:
        try:
            if not db.execute(
                "SELECT 1 FROM md_instance WHERE mode=%s", (mode,)
            ).fetchone():
                raise psycopg.OperationalError("Database mode mismatch")
        except Exception:
            db.close()
            raise
    return db


def migrate(url, mode="protected"):
    with connect(url) as db:
        db.execute("SELECT pg_advisory_xact_lock(319911)")
        marked = db.execute("SELECT to_regclass('md_instance') AS marker").fetchone()[
            "marker"
        ]
        if marked:
            if not db.execute(
                "SELECT 1 FROM md_instance WHERE mode=%s", (mode,)
            ).fetchone():
                raise RuntimeError("Database mode mismatch")
        elif mode == "demo":
            if db.execute(
                "SELECT 1 FROM pg_tables WHERE schemaname=current_schema()"
            ).fetchone():
                raise RuntimeError("Demo requires a new empty database")
            if not db.info.dbname.endswith("_demo"):
                raise RuntimeError("Demo database name must end in _demo")
        db.execute(
            "CREATE TABLE IF NOT EXISTS md_migrations (name text primary key, digest text NOT NULL)"
        )
        for file in sorted(Path(__file__).with_name("migrations").glob("*.sql")):
            sql = file.read_text(encoding="utf8")
            digest = hashlib.sha256(sql.encode()).hexdigest()
            old = db.execute(
                "SELECT digest FROM md_migrations WHERE name=%s", (file.name,)
            ).fetchone()
            if old and old["digest"] != digest:
                raise RuntimeError(f"Applied migration changed: {file.name}")
            if not old:
                db.execute(sql)
                db.execute(
                    "INSERT INTO md_migrations VALUES(%s,%s)", (file.name, digest)
                )

        if not marked and mode == "demo":
            db.execute("UPDATE md_instance SET mode='demo'")


ALL_RUNS = """SELECT r.id,r.number,r.model_id,r.parent_id,r.created,r.filename,r.digest,
 m.name AS model,p.name AS project,p.id AS project_id,v.id AS run_id,v.engine,
 v.review_state,v.elapsed_ms,k.id AS rule_id,k.version AS rule_version,k.minimum_mm AS minimum
 FROM revisions r JOIN models m ON m.id=r.model_id JOIN projects p ON p.id=m.project_id
 JOIN validation_runs v ON v.revision_id=r.id JOIN rule_versions k ON k.id=v.rule_id """


HEADER = ALL_RUNS.replace("v.revision_id=r.id", "v.revision_id=r.id AND v.is_initial")


def catalog(db):
    return db.execute(HEADER + "ORDER BY r.created DESC").fetchall()


def load(db, key, mesh=True, run_id=None, *, legacy=False):
    if run_id:
        d = db.execute(ALL_RUNS + "WHERE r.id=%s AND v.id=%s", (key, run_id)).fetchone()
    else:
        d = db.execute(
            (ALL_RUNS if legacy else HEADER) + "WHERE r.id=%s", (key,)
        ).fetchone()
    if not d:
        raise LookupError("Revision not found.")
    cols = "mesh" if mesh else "'{}'::jsonb AS mesh"
    parts = db.execute(
        f"SELECT id, signature, properties,{cols} FROM occurrences WHERE revision_id=%s ORDER BY ordinal",
        (key,),
    ).fetchall()
    d["parts"] = [
        dict(id=r["id"], signature=r["signature"], **r["properties"], **r["mesh"])
        for r in parts
    ]
    extra = "" if legacy else "f.evaluation,"
    d["pairs"] = db.execute(
        f"""SELECT {extra}f.id,x.ordinal AS a,y.ordinal AS b,f.left_id,f.right_id,
      f.status,f.severity,f.gap_mm AS gap,f.deficit_mm AS deficit,f.overlap_mm3 AS overlap,f.points_mm AS points
      FROM findings f JOIN occurrences x ON x.id=f.left_id JOIN occurrences y ON y.id=f.right_id
      WHERE run_id=%s ORDER BY CASE status WHEN 'clash' THEN 0 WHEN 'clearance' THEN 1
      WHEN 'contact' THEN 2 ELSE 3 END, gap_mm,y.ordinal,x.ordinal""",
        (d["run_id"],),
    ).fetchall()
    d.update(
        units="mm",
        unchecked=["Maintenance access", "Tool access", "Removal path", "Installation"],
    )
    return d


def save(db, project, model, parent, filename, raw, data):
    # Only the isolated demo uses labels to select a project.
    db.execute("SELECT pg_advisory_xact_lock(319912,hashtext(%s))", (project,))
    row = db.execute("SELECT id FROM projects WHERE name=%s", (project,)).fetchone()
    if not row:
        row = db.execute(
            "INSERT INTO projects(name) VALUES(%s) RETURNING id", (project,)
        ).fetchone()
    pid = row["id"]
    mid = db.execute(
        """INSERT INTO models(project_id,name) VALUES(%s,%s)
      ON CONFLICT(project_id,name) DO UPDATE SET name=excluded.name RETURNING id""",
        (pid, model),
    ).fetchone()["id"]
    return save_revision(db, mid, parent, filename, raw, data)


def save_revision(db, mid, parent, filename, raw, data, *, protected=None):
    head = db.execute(
        (HEADER if protected else ALL_RUNS)
        + "WHERE r.model_id=%s ORDER BY number DESC LIMIT 1",
        (mid,),
    ).fetchone()
    if (
        head
        and head["parent_id"] == parent
        and head["digest"] == data["digest"]
        and head["minimum"] == data["minimum"]
        and head["engine"] == data["engine"]
    ):
        return load(db, head["id"], legacy=not protected)
    if parent != (head["id"] if head else None):
        raise ValueError(
            "Model already exists or has a newer revision. Open its latest revision and retry."
        )
    number = head["number"] + 1 if head else 1
    rule = minimum_rule(db, mid, data["minimum"])
    rev = db.execute(
        """INSERT INTO revisions(model_id,number,parent_id,filename,digest,source_step)
       VALUES(%s,%s,%s,%s,%s,%s) RETURNING id""",
        (mid, number, parent, filename, data["digest"], raw),
    ).fetchone()["id"]
    ids = []
    for i, part in enumerate(data["parts"]):
        ids.append(
            db.execute(
                """INSERT INTO occurrences(revision_id,ordinal,signature,properties,mesh)
          VALUES(%s,%s,%s,%s,%s) RETURNING id""",
                (
                    rev,
                    i,
                    part["signature"],
                    Jsonb(
                        {
                            k: part[k]
                            for k in ("size", "center", "volume", "source_unit")
                        }
                    ),
                    Jsonb({k: part[k] for k in ("v", "f")}),
                ),
            ).fetchone()["id"]
        )
        if protected and part.get("identity"):
            db.execute(
                "UPDATE occurrences SET identity_data=%s WHERE id=%s",
                (Jsonb(part["identity"]), ids[-1]),
            )
    if protected:
        import runs

        project, actor = protected
        inputs = runs.snapshot(db, project, mid, rev, data["engine"], ids)
        run = runs.insert(
            db, actor, mid, rule, inputs, data["pairs"], ids, data["elapsed_ms"]
        )
        return load(db, rev, run_id=run)
    run = db.execute(
        """INSERT INTO validation_runs(model_id,revision_id,rule_id,engine,elapsed_ms)
       VALUES(%s,%s,%s,%s,%s) RETURNING id""",
        (mid, rev, rule, data["engine"], data["elapsed_ms"]),
    ).fetchone()["id"]
    with db.cursor() as cur:
        cur.executemany(
            """INSERT INTO findings(revision_id,run_id,left_id,right_id,status,severity,
            gap_mm,deficit_mm,overlap_mm3,points_mm) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            [
                (
                    rev,
                    run,
                    ids[p["a"]],
                    ids[p["b"]],
                    p["status"],
                    p["severity"],
                    p["gap"],
                    p["deficit"],
                    p["overlap"],
                    Jsonb(p["points"]),
                )
                for p in data["pairs"]
            ],
        )
    return load(db, rev, legacy=True)


def minimum_rule(db, mid, minimum):
    return db.execute(
        """INSERT INTO rule_versions(model_id,version,minimum_mm)
      SELECT %s,coalesce(max(version),0)+1,%s FROM rule_versions WHERE model_id=%s
      ON CONFLICT(model_id,minimum_mm) DO UPDATE SET minimum_mm=excluded.minimum_mm RETURNING id""",
        (mid, minimum, mid),
    ).fetchone()["id"]
