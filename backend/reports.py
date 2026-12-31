"""Self-contained v1 review document and offline advice boundary."""

from html import escape
from typing import Literal
from uuid import UUID

from access import EXPORT, audit, membership, transaction
from bundles import fetch
from contracts import Wire
from fastapi import APIRouter, HTTPException, Query, Request, Response
from fastapi.encoders import jsonable_encoder
from reviews import history

router = APIRouter(prefix="/api/projects/{project}/bundles/{bundle}")
LIMITS = "Only the specified static checks and supported straight translations are covered. Whole-sweep common volume is not instantaneous penetration. Unproved first contact is unavailable. Qualified human review is required. No fabrication release."


def table(value):
    if isinstance(value, list):
        if not value:
            return "None recorded"
        return "<ol>" + "".join("<li>" + table(x) + "</li>" for x in value) + "</ol>"
    if isinstance(value, dict):
        return (
            "<table>"
            + "".join(
                "<tr><th>"
                + escape(k.replace("_", " "))
                + "</th><td>"
                + table(v)
                + "</td></tr>"
                for k, v in sorted(value.items())
            )
            + "</table>"
        )
    return escape(str(value)) if value is not None else "Unavailable"


def document(bundle, events):
    data = bundle["snapshot"]
    s = data["static"]
    review = events[-1]["decision"] if events else "pending"
    heading = {
        k: s[k]
        for k in [
            "project",
            "model",
            "number",
            "id",
            "parent_id",
            "filename",
            "digest",
            "created",
            "engine",
            "run_id",
        ]
    }
    heading.update(
        bundle_id=bundle["id"],
        configuration=bundle["configuration"],
        static_evaluated=data["evaluated_at"],
        report_as_of=events[-1]["created"] if events else bundle["created"],
        review=review,
        decision_version=len(events),
    )
    sections = {
        "Scope and identity": heading,
        "Validation checks": data["checks"],
        "Remediation": [
            "Confirm the occurrence mapping, provide the missing inputs or rule, or select a supported axis. Revalidate before review."
            for c in data["checks"]
            if c["state"] in ("incomplete", "unsupported", "failed_to_compute")
        ],
        "Unrequested kinds": data["not_requested"],
        "Human decisions": events,
        "Static pair findings in mm and mm³": s["pairs"],
        "Occurrence identities": s["parts"],
        "Static policy snapshot": data["static_inputs"],
        "Motion checks and world witnesses": data["motions"],
        "Correspondence to parent": data["mappings"],
    }
    return (
        """<!doctype html><html lang="en"><meta charset="utf-8"><title>MechDex engineering evidence</title>
 <style>body{font:14px system-ui;margin:2em;color:#122434}table{border-collapse:collapse;width:100%}th,td{vertical-align:top;text-align:left;border:1px solid #bbb;padding:4px;overflow-wrap:anywhere}th{width:24%}ol{padding-left:1.4em}h2{break-after:avoid}@media print{body{margin:0;font-size:9pt}}</style>
 <h1>MechDex engineering evidence · v1</h1><p>Historical single-bundle snapshot. No baseline comparison requested. Distances in mm, volumes in mm³. UTC timestamps. """
        + LIMITS
        + "</p>"
        + "".join(
            "<h2>" + title + "</h2>" + table(value) for title, value in sections.items()
        )
        + "</html>"
    )


@router.get(
    "/report",
    response_class=Response,
    responses={200: {"content": {"text/html": {"schema": {"type": "string"}}}}},
)
def download(
    request: Request, project: UUID, bundle: UUID, decision_version: int = Query(ge=0)
):
    with transaction(request) as (db, actor):
        membership(db, actor, project, EXPORT)
        record = fetch(db, project, bundle)
        events = history(db, bundle)
        if decision_version > len(events):
            raise HTTPException(404, "Decision version unavailable")
        content = document(
            jsonable_encoder(record), jsonable_encoder(events[:decision_version])
        )
        audit(db, actor, "report.export", project, bundle)
        return Response(
            content,
            media_type="text/html",
            headers={
                "Content-Disposition": f'attachment; filename="MechDex-{bundle}-v{decision_version}.html"',
                "X-Content-Type-Options": "nosniff",
                "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; sandbox",
                "Cache-Control": "private, no-store",
            },
        )


class Fact(Wire):
    evidence: UUID
    gap_mm: float
    common_mm3: float
    rule: UUID | None
    obstacle: UUID | None = None


class Advice(Wire):
    version: Literal["1"] = "1"
    status: Literal["disabled"] = "disabled"
    bundle_id: UUID
    run_id: UUID
    facts: list[Fact]
    unresolved: list[UUID]
    limitations: str = LIMITS


@router.get("/advice", response_model=Advice)
def advice(request: Request, project: UUID, bundle: UUID):
    with transaction(request) as (db, actor):
        membership(db, actor, project)
        row = fetch(db, project, bundle)
        data = row["snapshot"]
        facts = [
            Fact(
                evidence=f["id"],
                gap_mm=f["gap"],
                common_mm3=f["overlap"],
                rule=((f.get("evaluation") or {}).get("rule") or {}).get("id"),
            )
            for f in data["static"]["pairs"]
        ]
        facts.extend(
            Fact(
                evidence=m["id"],
                obstacle=o["obstacle_id"],
                gap_mm=o["minimum_gap_mm"],
                common_mm3=o["swept_overlap_mm3"],
                rule=o["rule_id"],
            )
            for m in data["motions"]
            for o in m["obstacles"]
        )
        return Advice(
            bundle_id=bundle,
            run_id=row["run_id"],
            facts=facts,
            unresolved=[c["subject"] for c in data["checks"] if c["state"] != "passed"],
        )
