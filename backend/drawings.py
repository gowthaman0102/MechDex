"""Derived approved-revision DXF review drawing generation and bounded DXF checker."""

from __future__ import annotations

import hashlib
import io
import json
import logging
import re
import subprocess
import sys
import tempfile
import threading
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any, Literal
from uuid import UUID

import bundles
import cad
import components
import ezdxf
import reviews
import store
from access import EXPORT, audit, membership, transaction
from contracts import Wire
from ezdxf.enums import TextEntityAlignment
from fastapi import APIRouter, Form, HTTPException, Request, Response, UploadFile
from psycopg.types.json import Jsonb
from pydantic import Field

ROOT = Path(__file__).resolve().parent
TEMPLATE_VERSION = "mechdex-dxf-review-v1"
LIMITATIONS_DRAWING = (
    "Review drawing derived only from approved STEP geometry and pinned static run. "
    "Human engineering review required; no fabrication release, standard tolerance, or weld certification."
)
LIMITATIONS_CHECKER = (
    "Bounded ASCII DXF reader validates documented MechDex review drawing entities, units, views, extents, and findings. "
    "Unrestricted PDF interpretation, DWG parsing, OCR, and unconfigured drafting standards or welds remain unsupported/unknown."
)
MAX_DXF_UPLOAD_BYTES = 2_000_000
MAX_DXF_ENTITIES = 20_000
FORBIDDEN_DXF_ENTITIES = frozenset(
    {
        "IMAGE",
        "IMAGEDEF",
        "PDFUNDERLAY",
        "DGNUNDERLAY",
        "DWFUNDERLAY",
        "OLE2FRAME",
        "ACAD_PROXY_ENTITY",
        "WIPEOUT",
    }
)
REQUIRED_VIEW_LABELS = (
    "FRONT VIEW",
    "TOP VIEW",
    "RIGHT SIDE VIEW",
    "ISOMETRIC VIEW",
)
STANDARD_SCALES = (2.0, 1.0, 0.5, 0.25, 0.2, 0.1, 0.05, 0.02, 0.01, 0.005, 0.002, 0.001)
_projection_lock = threading.Lock()
logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/projects/{project}")


class DrawingMetadata(Wire):
    id: UUID
    seq: int
    project_id: UUID
    model_id: UUID
    revision_id: UUID
    bundle_id: UUID
    run_id: UUID
    approval_event_id: UUID
    approval_version: int
    configuration: str
    template_version: str
    format: Literal["dxf"]
    filename: str
    digest: str
    metadata: dict[str, Any]
    author: UUID
    created: datetime
    limitations: str = LIMITATIONS_DRAWING


class GenerateDrawingRequest(Wire):
    title_note: Annotated[str | None, Field(max_length=160)] = None


class DrawingCheckItem(Wire):
    field_id: str
    location: str
    category: Literal[
        "metadata",
        "views",
        "geometry_extent",
        "functional_dimension",
        "tolerance_or_standard",
        "security_or_format",
    ]
    status: Literal[
        "verified_match",
        "mismatch",
        "missing_required_field",
        "unreadable",
        "ambiguous",
        "unknown",
        "unsupported",
    ]
    observed_value: str | None = None
    expected_rule: str
    reason: str
    corrective_action: str


class DrawingCheckReport(Wire):
    id: UUID
    seq: int
    project_id: UUID
    model_id: UUID
    revision_id: UUID
    bundle_id: UUID | None = None
    source_filename: str
    source_digest: str
    source_format: str
    overall_status: Literal["verified_match", "mismatch", "incomplete", "unsupported"]
    verified_count: int
    mismatch_count: int
    missing_count: int
    unknown_count: int
    unsupported_count: int
    items: list[DrawingCheckItem]
    limitations: str = LIMITATIONS_CHECKER
    author: UUID
    created: datetime


def _clean_text(value: Any, limit: int = 160) -> str:
    txt = re.sub(r"[\x00-\x1f\x7f]+", " ", str(value or "")).strip()
    return txt[:limit]


def _fmt_mm(val: float) -> str:
    rounded = round(float(val), 4)
    return "0" if abs(rounded) <= 1e-9 else f"{rounded:g}"


def _run_projection(
    raw_step: bytes, expected_digest: str, *, request_id: str | None = None
) -> dict[str, Any]:
    if not _projection_lock.acquire(False):
        raise HTTPException(
            409, "Another drawing projection is running. Retry shortly."
        )
    req_tag = request_id or cad.request_id_var.get()
    try:
        with tempfile.TemporaryDirectory() as folder:
            src = Path(folder) / "model.step"
            dest = Path(folder) / "projection.json"
            src.write_bytes(raw_step)
            proc = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "drawing_projection.py"),
                    str(src),
                    expected_digest,
                    str(dest),
                ],
                timeout=60,
                check=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
            )
            if proc.returncode != 0:
                logger.warning(
                    "Drawing projection worker exit=%s req=%s", proc.returncode, req_tag
                )
                raise HTTPException(
                    503, "Drawing projection worker failed unexpectedly. Retry shortly."
                )
            if not dest.is_file():
                logger.warning("Drawing projection missing output req=%s", req_tag)
                raise HTTPException(
                    503, "Drawing projection produced no output. Retry shortly."
                )
            data = json.loads(dest.read_text(encoding="utf-8"))
            if "error" in data:
                raise HTTPException(422, data["error"])
            return data
    except subprocess.TimeoutExpired:
        logger.warning("Drawing projection timeout req=%s", req_tag)
        raise HTTPException(408, "Drawing projection exceeded 60 seconds.")
    except HTTPException:
        raise
    except (subprocess.SubprocessError, OSError, ValueError) as exc:
        logger.warning(
            "Drawing projection error=%s req=%s", type(exc).__name__, req_tag
        )
        raise HTTPException(
            503, "Drawing projection worker unavailable. Retry shortly."
        )
    finally:
        _projection_lock.release()


def _verify_approved_head_bundle(
    db, project: UUID, bundle_id: UUID
) -> tuple[dict, dict, Any]:
    record = bundles.fetch(db, project, bundle_id)
    status, initial, *_ = bundles.plan(db, project, record["revision_id"])
    if (
        status.stale
        or not status.head
        or status.latest != bundle_id
        or record["retryable"]
    ):
        raise HTTPException(
            409,
            "Current non-stale head bundle required before generating a review drawing.",
        )
    checks = record["snapshot"]["checks"]
    if not checks or any(c["state"] != "passed" for c in checks):
        raise HTTPException(
            409,
            "All requested validation checks must pass before generating a review drawing.",
        )
    events = reviews.history(db, bundle_id)
    if not events or events[-1]["decision"] != "approve":
        raise HTTPException(
            409,
            "An approved human review decision is required before generating a review drawing.",
        )
    approval = events[-1]
    scope = db.execute(
        """SELECT rs.active, rs.membership_event,
         (SELECT max(id) FROM audit_events WHERE project_id=%s AND subject=%s AND action IN ('member.set','member.remove')) AS current_member_event
         FROM reviewer_scope rs WHERE rs.id=%s""",
        (project, approval["actor"], approval["designation"]),
    ).fetchone()
    if (
        not scope
        or not scope["active"]
        or scope["membership_event"] != scope["current_member_event"]
    ):
        raise HTTPException(
            409,
            "Approval designation is no longer current; re-review before generating a drawing.",
        )
    return record, approval, initial


def _pick_scale(raw_scale: float) -> tuple[float, str]:
    if not raw_scale or raw_scale <= 0:
        return 1.0, "1:1"
    for s in STANDARD_SCALES:
        if s <= raw_scale:
            if s >= 1.0:
                return s, f"{int(s)}:1" if s.is_integer() else f"{s:g}:1"
            inv = 1.0 / s
            return s, f"1:{int(inv)}" if abs(inv - round(inv)) < 1e-6 else f"{s:g}:1"
    return raw_scale * 0.9, f"{raw_scale * 0.9:.4g}:1"


def _build_review_dxf(
    bundle_record: dict,
    approval: dict,
    projection: dict[str, Any],
    title_note: str | None = None,
) -> tuple[bytes, dict[str, Any]]:
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 4  # millimetres
    doc.header["$MEASUREMENT"] = 1  # metric

    for lname, color in (
        ("VIEW_FRAMES", 8),
        ("OUTLINES_FRONT", 7),
        ("OUTLINES_TOP", 7),
        ("OUTLINES_SIDE", 7),
        ("OUTLINES_ISO", 5),
        ("DIMENSIONS_EXTENTS", 3),
        ("DIMENSIONS_FUNCTIONAL", 1),
        ("TITLE_BLOCK", 7),
        ("NOTES", 4),
    ):
        if lname not in doc.layers:
            doc.layers.add(lname, color=color)

    msp = doc.modelspace()
    # A3 landscape sheet border (420 x 297 mm)
    msp.add_lwpolyline(
        [(5.0, 5.0), (415.0, 5.0), (415.0, 292.0), (5.0, 292.0), (5.0, 5.0)],
        dxfattribs={"layer": "VIEW_FRAMES"},
    )

    # Third-angle orthographic layout + isometric + title block
    boxes = {
        "front": (14.0, 22.0, 164.0, 144.0, "FRONT VIEW", "OUTLINES_FRONT"),
        "top": (14.0, 152.0, 164.0, 278.0, "TOP VIEW", "OUTLINES_TOP"),
        "side": (172.0, 22.0, 286.0, 144.0, "RIGHT SIDE VIEW", "OUTLINES_SIDE"),
        "iso": (172.0, 152.0, 410.0, 278.0, "ISOMETRIC VIEW", "OUTLINES_ISO"),
    }

    views = projection["views"]
    pad_u = 16.0
    pad_v = 18.0
    ortho_candidates = []
    for key in ("front", "top", "side"):
        x0, y0, x1, y1, _, _ = boxes[key]
        umin, vmin, umax, vmax = views[key]["bounds"]
        span_u = max(umax - umin, 1e-3)
        span_v = max(vmax - vmin, 1e-3)
        ortho_candidates.append((x1 - x0 - 2 * pad_u) / span_u)
        ortho_candidates.append((y1 - y0 - 2 * pad_v) / span_v)
    ortho_scale, ortho_label = _pick_scale(min(ortho_candidates))

    iso_x0, iso_y0, iso_x1, iso_y1, _, _ = boxes["iso"]
    iumin, ivmin, iumax, ivmax = views["iso"]["bounds"]
    iso_scale_raw = min(
        (iso_x1 - iso_x0 - 2 * pad_u) / max(iumax - iumin, 1e-3),
        (iso_y1 - iso_y0 - 2 * pad_v) / max(ivmax - ivmin, 1e-3),
    )
    iso_scale, iso_label = _pick_scale(iso_scale_raw)

    placed_bounds: dict[str, list[float]] = {}
    for key, (x0, y0, x1, y1, label, layer) in boxes.items():
        msp.add_lwpolyline(
            [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)],
            dxfattribs={"layer": "VIEW_FRAMES"},
        )
        msp.add_text(
            label,
            height=3.5,
            dxfattribs={"layer": "VIEW_FRAMES"},
        ).set_placement((x0 + 3.0, y1 - 5.5), align=TextEntityAlignment.LEFT)

        scale = iso_scale if key == "iso" else ortho_scale
        umin, vmin, umax, vmax = views[key]["bounds"]
        uc = 0.5 * (umin + umax)
        vc = 0.5 * (vmin + vmax)
        cx = 0.5 * (x0 + x1)
        cy = 0.5 * (y0 + y1) - 1.5

        for pl in views[key]["polylines"]:
            pts_2d = [
                (
                    round(cx + (pt[0] - uc) * scale, 4),
                    round(cy + (pt[1] - vc) * scale, 4),
                )
                for pt in pl
            ]
            if len(pts_2d) >= 2:
                msp.add_lwpolyline(pts_2d, dxfattribs={"layer": layer})

        placed_bounds[key] = [
            round(cx + (umin - uc) * scale, 4),
            round(cy + (vmin - vc) * scale, 4),
            round(cx + (umax - uc) * scale, 4),
            round(cy + (vmax - vc) * scale, 4),
        ]

    # Overall extent dimensions (strictly distinguished from functional clearances)
    ext = projection["extents_mm"]
    fbox = placed_bounds["front"]
    tbox = placed_bounds["top"]
    # EXT_X below front view
    dim_y_front = max(boxes["front"][1] + 5.0, fbox[1] - 6.0)
    msp.add_line(
        (fbox[0], fbox[1]),
        (fbox[0], dim_y_front),
        dxfattribs={"layer": "DIMENSIONS_EXTENTS"},
    )
    msp.add_line(
        (fbox[2], fbox[1]),
        (fbox[2], dim_y_front),
        dxfattribs={"layer": "DIMENSIONS_EXTENTS"},
    )
    msp.add_line(
        (fbox[0], dim_y_front),
        (fbox[2], dim_y_front),
        dxfattribs={"layer": "DIMENSIONS_EXTENTS"},
    )
    msp.add_text(
        f"EXT_X: {_fmt_mm(ext['x'])} mm",
        height=2.6,
        dxfattribs={"layer": "DIMENSIONS_EXTENTS"},
    ).set_placement(
        (0.5 * (fbox[0] + fbox[2]), dim_y_front - 3.2), align=TextEntityAlignment.CENTER
    )

    # EXT_Z right of front view
    dim_x_front = min(boxes["front"][2] - 8.0, fbox[2] + 6.0)
    msp.add_line(
        (fbox[2], fbox[1]),
        (dim_x_front, fbox[1]),
        dxfattribs={"layer": "DIMENSIONS_EXTENTS"},
    )
    msp.add_line(
        (fbox[2], fbox[3]),
        (dim_x_front, fbox[3]),
        dxfattribs={"layer": "DIMENSIONS_EXTENTS"},
    )
    msp.add_line(
        (dim_x_front, fbox[1]),
        (dim_x_front, fbox[3]),
        dxfattribs={"layer": "DIMENSIONS_EXTENTS"},
    )
    msp.add_text(
        f"EXT_Z: {_fmt_mm(ext['z'])} mm",
        height=2.6,
        dxfattribs={"layer": "DIMENSIONS_EXTENTS"},
    ).set_placement(
        (boxes["front"][2] - 2.0, 0.5 * (fbox[1] + fbox[3])),
        align=TextEntityAlignment.RIGHT,
    )

    # EXT_Y right of top view
    dim_x_top = min(boxes["top"][2] - 8.0, tbox[2] + 6.0)
    msp.add_line(
        (tbox[2], tbox[1]),
        (dim_x_top, tbox[1]),
        dxfattribs={"layer": "DIMENSIONS_EXTENTS"},
    )
    msp.add_line(
        (tbox[2], tbox[3]),
        (dim_x_top, tbox[3]),
        dxfattribs={"layer": "DIMENSIONS_EXTENTS"},
    )
    msp.add_line(
        (dim_x_top, tbox[1]),
        (dim_x_top, tbox[3]),
        dxfattribs={"layer": "DIMENSIONS_EXTENTS"},
    )
    msp.add_text(
        f"EXT_Y: {_fmt_mm(ext['y'])} mm",
        height=2.6,
        dxfattribs={"layer": "DIMENSIONS_EXTENTS"},
    ).set_placement(
        (boxes["top"][2] - 2.0, 0.5 * (tbox[1] + tbox[3])),
        align=TextEntityAlignment.RIGHT,
    )

    # Traceable functional dimensions from pinned static snapshot
    static = bundle_record["snapshot"]["static"]
    pairs = list(static.get("pairs") or [])
    pairs.sort(
        key=lambda p: (
            {"clash": 0, "clearance": 1, "contact": 2, "clear": 3}.get(
                p.get("status", "clear"), 4
            ),
            float(p.get("gap", 0.0)),
        )
    )
    func_dims: list[dict[str, Any]] = []
    # Functional callout box below sheets (14..286, y=8..20)
    msp.add_lwpolyline(
        [(14.0, 7.0), (286.0, 7.0), (286.0, 20.0), (14.0, 20.0), (14.0, 7.0)],
        dxfattribs={"layer": "DIMENSIONS_FUNCTIONAL"},
    )
    fy = 17.0
    for idx, p in enumerate(pairs[:4]):
        short_id = str(p["id"])[:8]
        min_req = ((p.get("evaluation") or {}).get("rule") or {}).get("minimum_mm")
        if min_req is None:
            min_req = static.get("minimum", 0.0)
        line_txt = f"CLR_{short_id}: {_fmt_mm(p['gap'])} mm (Min {_fmt_mm(min_req)} mm) [{p['status']}]"
        msp.add_text(
            line_txt,
            height=2.2,
            dxfattribs={"layer": "DIMENSIONS_FUNCTIONAL"},
        ).set_placement(
            (16.0 + (idx % 2) * 135.0, fy - (idx // 2) * 5.0),
            align=TextEntityAlignment.LEFT,
        )
        func_dims.append(
            {
                "field_id": f"CLR_{short_id}",
                "finding_id": str(p["id"]),
                "gap_mm": float(p["gap"]),
                "minimum_mm": float(min_req),
                "status": str(p["status"]),
            }
        )

    # Title block on layer TITLE_BLOCK (292..410, 7..144)
    tb_x0, tb_y0, tb_x1, tb_y1 = 292.0, 7.0, 410.0, 144.0
    msp.add_lwpolyline(
        [
            (tb_x0, tb_y0),
            (tb_x1, tb_y0),
            (tb_x1, tb_y1),
            (tb_x0, tb_y1),
            (tb_x0, tb_y0),
        ],
        dxfattribs={"layer": "TITLE_BLOCK"},
    )
    scale_summary = f"{ortho_label} (ortho), {iso_label} (iso)"
    tb_rows = [
        ("DOCUMENT_TITLE", "REVIEW DRAWING - NO FABRICATION RELEASE"),
        ("PROJECT_ID", str(bundle_record["project_id"])),
        ("PROJECT_NAME", _clean_text(static.get("project"), 64)),
        ("MODEL_ID", str(bundle_record["model_id"])),
        ("MODEL_NAME", _clean_text(static.get("model"), 64)),
        ("REVISION_ID", str(bundle_record["revision_id"])),
        ("REVISION_NUMBER", f"R{static.get('number')}"),
        ("BUNDLE_ID", str(bundle_record["id"])),
        ("RUN_ID", str(bundle_record["run_id"])),
        ("APPROVAL_ID", str(approval["id"])),
        ("APPROVAL_VERSION", f"v{approval['version']}"),
        ("PROJECTION", "Third-angle orthographic + isometric"),
        ("UNITS", "mm"),
        ("SCALE", scale_summary),
        ("MINIMUM_MM", f"{_fmt_mm(static.get('minimum', 0.0))} mm"),
        ("SOLID_COUNT", str(projection["solid_count"])),
        ("TEMPLATE_VERSION", TEMPLATE_VERSION),
    ]
    if title_note:
        tb_rows.append(("NOTE", _clean_text(title_note, 90)))
    ty = tb_y1 - 5.5
    for k, v in tb_rows:
        msp.add_text(
            f"{k}: {v}",
            height=2.1,
            dxfattribs={"layer": "TITLE_BLOCK"},
        ).set_placement((tb_x0 + 2.5, ty), align=TextEntityAlignment.LEFT)
        ty -= 6.8

    msp.add_text(
        LIMITATIONS_DRAWING[:140],
        height=1.9,
        dxfattribs={"layer": "NOTES"},
    ).set_placement((14.0, 282.0), align=TextEntityAlignment.LEFT)

    buf = io.StringIO()
    doc.write(buf)
    dxf_bytes = buf.getvalue().encode("ascii", errors="replace")
    meta = {
        "projection": "Third-angle orthographic + isometric",
        "units": "mm",
        "ortho_scale": ortho_scale,
        "ortho_scale_label": ortho_label,
        "iso_scale": iso_scale,
        "iso_scale_label": iso_label,
        "extents_mm": ext,
        "functional_dimensions": func_dims,
        "view_bounds": placed_bounds,
        "solid_count": projection["solid_count"],
        "segment_count": projection["segment_count"],
    }
    return dxf_bytes, meta


def _row_to_drawing_meta(row: dict) -> DrawingMetadata:
    return DrawingMetadata(**row)


@router.post(
    "/bundles/{bundle}/drawings", response_model=DrawingMetadata, status_code=201
)
def generate_review_drawing(
    request: Request,
    project: UUID,
    bundle: UUID,
    body: GenerateDrawingRequest | None = None,
) -> DrawingMetadata:
    title_note = body.title_note if body else None
    with transaction(request) as (db, actor):
        membership(db, actor, project, EXPORT)
        record, approval, _initial = _verify_approved_head_bundle(db, project, bundle)
        existing = db.execute(
            """SELECT id,seq,project_id,model_id,revision_id,bundle_id,run_id,
               approval_event_id,approval_version,configuration,template_version,
               format,filename,digest,metadata,author,created
               FROM review_drawings
               WHERE project_id=%s AND bundle_id=%s AND approval_event_id=%s AND template_version=%s AND format='dxf'""",
            (project, bundle, approval["id"], TEMPLATE_VERSION),
        ).fetchone()
        if existing:
            return _row_to_drawing_meta(existing)
        step_row = db.execute(
            "SELECT digest, source_step FROM revisions WHERE id=%s",
            (record["revision_id"],),
        ).fetchone()
        if not step_row:
            raise HTTPException(404, "Revision source unavailable")
        raw_step = bytes(step_row["source_step"])
        step_digest = step_row["digest"]
        initial_config = record["configuration"]

    projection = _run_projection(raw_step, step_digest)
    dxf_bytes, meta = _build_review_dxf(
        record, approval, projection, title_note=title_note
    )
    if len(dxf_bytes) > 5_000_000:
        raise HTTPException(413, "Generated drawing exceeds 5 MB storage bound.")
    dxf_digest = hashlib.sha256(dxf_bytes).hexdigest()

    with transaction(request) as (db, actor):
        membership(db, actor, project, EXPORT, exclusive=True)
        record2, approval2, _ = _verify_approved_head_bundle(db, project, bundle)
        if (
            record2["configuration"] != initial_config
            or approval2["id"] != approval["id"]
        ):
            raise HTTPException(
                409,
                "Revision, validation, or approval state changed during generation.",
            )
        existing = db.execute(
            """SELECT id,seq,project_id,model_id,revision_id,bundle_id,run_id,
               approval_event_id,approval_version,configuration,template_version,
               format,filename,digest,metadata,author,created
               FROM review_drawings
               WHERE project_id=%s AND bundle_id=%s AND approval_event_id=%s AND template_version=%s AND format='dxf'""",
            (project, bundle, approval["id"], TEMPLATE_VERSION),
        ).fetchone()
        if existing:
            return _row_to_drawing_meta(existing)
        rev_num = record2["snapshot"]["static"]["number"]
        filename = f"MechDex-Review-R{rev_num}-v{approval2['version']}.dxf"
        inserted = db.execute(
            """INSERT INTO review_drawings(
                project_id,model_id,revision_id,bundle_id,run_id,approval_event_id,
                approval_version,configuration,template_version,format,filename,
                digest,content_bytes,metadata,author
               ) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,'dxf',%s,%s,%s,%s,%s)
               RETURNING id,seq,project_id,model_id,revision_id,bundle_id,run_id,
                approval_event_id,approval_version,configuration,template_version,
                format,filename,digest,metadata,author,created""",
            (
                project,
                record2["model_id"],
                record2["revision_id"],
                bundle,
                record2["run_id"],
                approval2["id"],
                approval2["version"],
                record2["configuration"],
                TEMPLATE_VERSION,
                filename,
                dxf_digest,
                dxf_bytes,
                Jsonb(meta),
                actor,
            ),
        ).fetchone()
        audit(db, actor, "drawing.generate", project, inserted["id"])
        return _row_to_drawing_meta(inserted)


@router.get("/bundles/{bundle}/drawings", response_model=list[DrawingMetadata])
def list_bundle_drawings(
    request: Request, project: UUID, bundle: UUID
) -> list[DrawingMetadata]:
    with transaction(request) as (db, actor):
        membership(db, actor, project)
        bundles.fetch(db, project, bundle)
        rows = db.execute(
            """SELECT id,seq,project_id,model_id,revision_id,bundle_id,run_id,
               approval_event_id,approval_version,configuration,template_version,
               format,filename,digest,metadata,author,created
               FROM review_drawings WHERE project_id=%s AND bundle_id=%s ORDER BY seq DESC""",
            (project, bundle),
        ).fetchall()
        return [_row_to_drawing_meta(r) for r in rows]


@router.get(
    "/drawings/{drawing}/download",
    response_class=Response,
    responses={
        200: {
            "content": {
                "application/dxf": {"schema": {"type": "string", "format": "binary"}}
            }
        }
    },
)
def download_review_drawing(request: Request, project: UUID, drawing: UUID) -> Response:
    with transaction(request) as (db, actor):
        membership(db, actor, project, EXPORT)
        row = components.require(
            db.execute(
                "SELECT * FROM review_drawings WHERE project_id=%s AND id=%s",
                (project, drawing),
            ).fetchone()
        )
        raw = bytes(row["content_bytes"])
        if hashlib.sha256(raw).hexdigest() != row["digest"]:
            raise HTTPException(503, "Persisted drawing digest verification failed.")
        audit(db, actor, "drawing.export", project, drawing)
        return Response(
            raw,
            media_type="application/dxf",
            headers={
                "Content-Disposition": f'attachment; filename="MechDex-Drawing-{drawing}.dxf"',
                "X-Content-Type-Options": "nosniff",
                "Cache-Control": "private, no-store",
            },
        )


def _extract_rendered_dxf_fields(raw_text: str) -> tuple[dict[str, Any], list[str]]:
    """Parse actual DXF entities cleanly without trusting XDATA or external references."""
    doc = ezdxf.read(io.StringIO(raw_text))
    total_entities = sum(len(layout) for layout in doc.layouts)
    if total_entities > MAX_DXF_ENTITIES:
        raise ValueError(
            f"DXF entity count ({total_entities}) exceeds bounded limit ({MAX_DXF_ENTITIES})."
        )

    security_flags: list[str] = []
    for block in doc.blocks:
        blk_ent = getattr(block, "block", None)
        xref_path = (getattr(blk_ent.dxf, "xref_path", "") if blk_ent else "") or ""
        is_xref = bool(
            getattr(block.block_record, "is_xref", False)
            or (getattr(blk_ent.dxf, "flags", 0) & 4 if blk_ent else 0)
            or xref_path.strip()
        )
        if is_xref:
            security_flags.append(f"External XREF block '{block.name}' rejected.")
        for ent in block:
            etype = ent.dxftype()
            if etype in FORBIDDEN_DXF_ENTITIES:
                security_flags.append(
                    f"Unsupported entity '{etype}' inside block '{block.name}' rejected."
                )
    for layout in doc.layouts:
        if layout.name == doc.modelspace().name:
            continue
        for ent in layout:
            etype = ent.dxftype()
            if etype in FORBIDDEN_DXF_ENTITIES:
                security_flags.append(
                    f"Unsupported entity '{etype}' on layout '{layout.name}' rejected."
                )
    for obj in doc.objects:
        if obj.dxftype() in FORBIDDEN_DXF_ENTITIES:
            security_flags.append(
                f"Unsupported object entity '{obj.dxftype()}' rejected."
            )

    msp = doc.modelspace()
    rendered_texts: list[tuple[str, str, str]] = []
    outlines_present: dict[str, int] = {
        "OUTLINES_FRONT": 0,
        "OUTLINES_TOP": 0,
        "OUTLINES_SIDE": 0,
        "OUTLINES_ISO": 0,
    }
    for ent in msp:
        etype = ent.dxftype()
        if etype in FORBIDDEN_DXF_ENTITIES:
            security_flags.append(
                f"Unsupported entity '{etype}' on layer '{ent.dxf.layer}'."
            )
            continue
        layer = str(getattr(ent.dxf, "layer", "0") or "0")
        if layer in outlines_present and etype in (
            "LINE",
            "LWPOLYLINE",
            "POLYLINE",
            "CIRCLE",
            "ARC",
            "SPLINE",
        ):
            outlines_present[layer] += 1
        if etype == "TEXT":
            rendered_texts.append(
                (layer, str(ent.dxf.handle), str(ent.dxf.text or "").strip())
            )
        elif etype == "MTEXT":
            rendered_texts.append(
                (layer, str(ent.dxf.handle), str(ent.plain_text() or "").strip())
            )
        elif etype == "ATTRIB":
            rendered_texts.append(
                (layer, str(ent.dxf.handle), str(ent.dxf.text or "").strip())
            )
        elif etype == "INSERT":
            for att in getattr(ent, "attribs", ()):
                att_layer = str(getattr(att.dxf, "layer", layer) or layer)
                rendered_texts.append(
                    (att_layer, str(att.dxf.handle), str(att.dxf.text or "").strip())
                )
        elif etype == "DIMENSION":
            dim_txt = str(getattr(ent.dxf, "text", "") or "").strip()
            rendered_texts.append((layer, str(ent.dxf.handle), dim_txt))

    kv_fields: dict[str, tuple[str, str, str]] = {}
    views_found: dict[str, tuple[str, str]] = {}
    func_lines: dict[str, tuple[str, str, str]] = {}
    ext_lines: dict[str, tuple[str, str, str]] = {}

    for layer, handle, text in rendered_texts:
        up = text.upper()
        for vlabel in REQUIRED_VIEW_LABELS:
            if up == vlabel or up.startswith(vlabel + " "):
                views_found[vlabel] = (layer, handle)
        if m := re.match(r"^(EXT_[XYZ])\s*:\s*(.+)$", text, flags=re.IGNORECASE):
            ext_lines[m.group(1).upper()] = (m.group(2).strip(), layer, handle)
        elif m := re.match(r"^(CLR_[A-Za-z0-9-]+)\s*:\s*(.+)$", text):
            func_lines[m.group(1)] = (m.group(2).strip(), layer, handle)
        elif m := re.match(r"^([A-Z][A-Z0-9_]{1,40})\s*:\s*(.*)$", text):
            kv_fields[m.group(1).upper()] = (m.group(2).strip(), layer, handle)

    insunits = doc.header.get("$INSUNITS", None)
    return {
        "insunits": insunits,
        "kv_fields": kv_fields,
        "views_found": views_found,
        "outlines_present": outlines_present,
        "ext_lines": ext_lines,
        "func_lines": func_lines,
        "entity_count": total_entities,
    }, security_flags


def _parse_first_mm(text: str) -> float | None:
    m = re.search(r"(-?\d+(?:\.\d+)?)\s*mm\b", text, flags=re.IGNORECASE)
    if not m:
        return None
    try:
        return float(m.group(1))
    except ValueError:
        return None


def _build_check_items(
    parsed: dict[str, Any],
    revision_row: dict,
    cad_extents: dict[str, float],
    findings: list[dict],
    expected_tolerance_mm: float | None,
    require_weld_check: bool,
) -> list[DrawingCheckItem]:
    items: list[DrawingCheckItem] = []
    kv = parsed["kv_fields"]

    # 1. Required metadata fields
    for field_id, expected_val, desc in (
        ("DOCUMENT_TITLE", "REVIEW DRAWING", "Review drawing disclaimer"),
        (
            "TEMPLATE_VERSION",
            TEMPLATE_VERSION,
            f"Supported template {TEMPLATE_VERSION}",
        ),
        ("UNITS", "mm", "Units in mm"),
        ("PROJECTION", "Third-angle", "Explicit projection convention"),
        ("SCALE", None, "Explicit sheet scale"),
        (
            "REVISION_ID",
            str(revision_row["id"]),
            f"Matching revision UUID {revision_row['id']}",
        ),
        (
            "MODEL_ID",
            str(revision_row["model_id"]),
            f"Matching model UUID {revision_row['model_id']}",
        ),
    ):
        found = kv.get(field_id)
        if not found or not found[0]:
            items.append(
                DrawingCheckItem(
                    field_id=field_id,
                    location="TITLE_BLOCK",
                    category="metadata",
                    status="missing_required_field",
                    observed_value=None,
                    expected_rule=expected_val or "Non-empty declared value",
                    reason=f"Required field {field_id} is missing or blank in rendered DXF text.",
                    corrective_action=f"Include explicit {field_id} field in the DXF title block.",
                )
            )
            continue
        obs, layer, handle = found
        loc = f"{layer} (#{handle})"
        ok = True
        if field_id == "DOCUMENT_TITLE":
            ok = "REVIEW DRAWING" in obs.upper()
        elif field_id == "PROJECTION":
            ok = "THIRD-ANGLE" in obs.upper() or "FIRST-ANGLE" in obs.upper()
        elif field_id in ("UNITS", "REVISION_ID", "MODEL_ID", "TEMPLATE_VERSION"):
            ok = obs.lower() == str(expected_val).lower()
        items.append(
            DrawingCheckItem(
                field_id=field_id,
                location=loc,
                category="metadata",
                status="verified_match" if ok else "mismatch",
                observed_value=obs,
                expected_rule=desc if ok or not expected_val else str(expected_val),
                reason=(
                    f"{field_id} matches authoritative model record."
                    if ok
                    else f"{field_id} rendered '{obs}' does not match expected '{expected_val}'."
                ),
                corrective_action=(
                    "No action required."
                    if ok
                    else "Regenerate or correct drawing against the selected revision."
                ),
            )
        )

    # Check DXF $INSUNITS == 4 (mm) when present
    if parsed["insunits"] not in (None, 4):
        items.append(
            DrawingCheckItem(
                field_id="DXF_INSUNITS",
                location="HEADER:$INSUNITS",
                category="metadata",
                status="mismatch",
                observed_value=str(parsed["insunits"]),
                expected_rule="4 (millimetres)",
                reason=f"DXF $INSUNITS={parsed['insunits']} conflicts with millimetre drawing policy.",
                corrective_action="Export DXF with $INSUNITS = 4 (millimetres).",
            )
        )

    # 2. Required 4 views & non-empty geometry outlines
    view_to_layer = {
        "FRONT VIEW": "OUTLINES_FRONT",
        "TOP VIEW": "OUTLINES_TOP",
        "RIGHT SIDE VIEW": "OUTLINES_SIDE",
        "ISOMETRIC VIEW": "OUTLINES_ISO",
    }
    for vlabel, layer_name in view_to_layer.items():
        vfound = parsed["views_found"].get(vlabel)
        geom_cnt = parsed["outlines_present"].get(layer_name, 0)
        if not vfound or geom_cnt == 0:
            items.append(
                DrawingCheckItem(
                    field_id=vlabel.replace(" ", "_"),
                    location=layer_name,
                    category="views",
                    status="missing_required_field",
                    observed_value=f"label={'yes' if vfound else 'no'}, geometry={geom_cnt}",
                    expected_rule=f"View label '{vlabel}' and vector geometry on {layer_name}",
                    reason=f"Required view '{vlabel}' label or outline geometry is missing.",
                    corrective_action=f"Ensure {vlabel} and projected vector lines on {layer_name} are present.",
                )
            )
        else:
            items.append(
                DrawingCheckItem(
                    field_id=vlabel.replace(" ", "_"),
                    location=f"{vfound[0]} (#{vfound[1]})",
                    category="views",
                    status="verified_match",
                    observed_value=f"{geom_cnt} entities",
                    expected_rule=f"{vlabel} present with CAD edges",
                    reason=f"{vlabel} label and {geom_cnt} CAD edge entities verified.",
                    corrective_action="No action required.",
                )
            )

    # 3. Overall extents parsed from rendered DIMENSIONS_EXTENTS text vs STEP CAD bounds
    for axis, ext_key in (("x", "EXT_X"), ("y", "EXT_Y"), ("z", "EXT_Z")):
        cad_val = cad_extents[axis]
        efound = parsed["ext_lines"].get(ext_key)
        if not efound:
            items.append(
                DrawingCheckItem(
                    field_id=ext_key,
                    location="DIMENSIONS_EXTENTS",
                    category="geometry_extent",
                    status="missing_required_field",
                    observed_value=None,
                    expected_rule=f"{_fmt_mm(cad_val)} mm",
                    reason=f"Rendered overall extent {ext_key} is missing.",
                    corrective_action=f"Add {ext_key}: {_fmt_mm(cad_val)} mm callout on DIMENSIONS_EXTENTS.",
                )
            )
            continue
        obs_str, layer, handle = efound
        obs_val = _parse_first_mm(obs_str)
        if obs_val is None:
            items.append(
                DrawingCheckItem(
                    field_id=ext_key,
                    location=f"{layer} (#{handle})",
                    category="geometry_extent",
                    status="unreadable",
                    observed_value=obs_str,
                    expected_rule=f"{_fmt_mm(cad_val)} mm",
                    reason=f"Could not parse millimetre number from {ext_key}='{obs_str}'.",
                    corrective_action="Use numeric value with explicit 'mm' unit.",
                )
            )
        elif abs(obs_val - cad_val) > 0.01:
            items.append(
                DrawingCheckItem(
                    field_id=ext_key,
                    location=f"{layer} (#{handle})",
                    category="geometry_extent",
                    status="mismatch",
                    observed_value=obs_str,
                    expected_rule=f"{_fmt_mm(cad_val)} mm",
                    reason=f"Rendered {ext_key} ({_fmt_mm(obs_val)} mm) differs from authoritative STEP extent ({_fmt_mm(cad_val)} mm).",
                    corrective_action=f"Correct {ext_key} to {_fmt_mm(cad_val)} mm from verified STEP geometry.",
                )
            )
        else:
            items.append(
                DrawingCheckItem(
                    field_id=ext_key,
                    location=f"{layer} (#{handle})",
                    category="geometry_extent",
                    status="verified_match",
                    observed_value=obs_str,
                    expected_rule=f"{_fmt_mm(cad_val)} mm",
                    reason=f"Rendered {ext_key} matches authoritative STEP bounding extent.",
                    corrective_action="No action required.",
                )
            )

    # 4. Functional clearance dimensions parsed from rendered DIMENSIONS_FUNCTIONAL
    findings_by_short = {str(f["id"])[:8]: f for f in findings}
    if not parsed["func_lines"] and findings:
        items.append(
            DrawingCheckItem(
                field_id="FUNCTIONAL_DIMENSIONS",
                location="DIMENSIONS_FUNCTIONAL",
                category="functional_dimension",
                status="missing_required_field",
                observed_value=None,
                expected_rule="At least 1 traceable CLR_<id> annotation matching static findings",
                reason="Drawing omits functional clearance callouts while static findings exist.",
                corrective_action="Include traceable functional clearance annotations on DIMENSIONS_FUNCTIONAL.",
            )
        )
    for clr_key, (obs_str, layer, handle) in sorted(parsed["func_lines"].items()):
        short_id = clr_key[4:]
        matching = findings_by_short.get(short_id)
        loc = f"{layer} (#{handle})"
        if not matching:
            items.append(
                DrawingCheckItem(
                    field_id=clr_key,
                    location=loc,
                    category="functional_dimension",
                    status="mismatch",
                    observed_value=obs_str,
                    expected_rule="Matching finding UUID in selected revision",
                    reason=f"Annotation {clr_key} does not match any finding in the selected revision.",
                    corrective_action="Regenerate drawing from the target revision's active findings.",
                )
            )
            continue
        m_vals = re.match(
            r"^\s*(-?\d+(?:\.\d+)?)\s*mm\s*\(\s*Min\s+(-?\d+(?:\.\d+)?)\s*mm\s*\)",
            obs_str,
            flags=re.IGNORECASE,
        )
        if not m_vals:
            items.append(
                DrawingCheckItem(
                    field_id=clr_key,
                    location=loc,
                    category="functional_dimension",
                    status="unreadable",
                    observed_value=obs_str,
                    expected_rule=f"{_fmt_mm(matching['gap'])} mm (Min {_fmt_mm(matching['min_mm'])} mm)",
                    reason=f"Could not parse gap and minimum requirement from '{obs_str}'.",
                    corrective_action="Format functional dimension as '<gap> mm (Min <req> mm) [<status>]'.",
                )
            )
            continue
        obs_gap = float(m_vals.group(1))
        obs_min = float(m_vals.group(2))
        exp_gap = float(matching["gap"])
        exp_min = float(matching["min_mm"])
        if abs(obs_gap - exp_gap) > 0.01 or abs(obs_min - exp_min) > 0.01:
            items.append(
                DrawingCheckItem(
                    field_id=clr_key,
                    location=loc,
                    category="functional_dimension",
                    status="mismatch",
                    observed_value=obs_str,
                    expected_rule=f"{_fmt_mm(exp_gap)} mm (Min {_fmt_mm(exp_min)} mm)",
                    reason=(
                        f"Rendered clearance/rule ({_fmt_mm(obs_gap)} mm, Min {_fmt_mm(obs_min)} mm) "
                        f"does not match authoritative run ({_fmt_mm(exp_gap)} mm, Min {_fmt_mm(exp_min)} mm)."
                    ),
                    corrective_action="Update functional dimension callout to match the authoritative run measurement.",
                )
            )
        else:
            items.append(
                DrawingCheckItem(
                    field_id=clr_key,
                    location=loc,
                    category="functional_dimension",
                    status="verified_match",
                    observed_value=obs_str,
                    expected_rule=f"{_fmt_mm(exp_gap)} mm (Min {_fmt_mm(exp_min)} mm)",
                    reason="Rendered clearance value and rule minimum match pinned static finding.",
                    corrective_action="No action required.",
                )
            )

    # 5. Missing authoritative tolerances & welds remain explicitly unknown unless configured
    tol_field = kv.get("GENERAL_TOLERANCE_MM")
    if expected_tolerance_mm is None:
        items.append(
            DrawingCheckItem(
                field_id="GENERAL_TOLERANCES",
                location="TITLE_BLOCK",
                category="tolerance_or_standard",
                status="unknown",
                observed_value=tol_field[0] if tol_field else None,
                expected_rule="No general drafting tolerance rule configured",
                reason="Missing authoritative drafting tolerance requirement; general dimensional tolerances remain unknown.",
                corrective_action="Configure an explicit project tolerance requirement before auditing drawing tolerances.",
            )
        )
    elif not tol_field:
        items.append(
            DrawingCheckItem(
                field_id="GENERAL_TOLERANCES",
                location="TITLE_BLOCK",
                category="tolerance_or_standard",
                status="missing_required_field",
                observed_value=None,
                expected_rule=f"+/- {_fmt_mm(expected_tolerance_mm)} mm",
                reason="Configured drafting tolerance requirement is missing from the drawing.",
                corrective_action=f"Declare GENERAL_TOLERANCE_MM: {_fmt_mm(expected_tolerance_mm)} mm on the drawing.",
            )
        )
    else:
        obs_tol = _parse_first_mm(tol_field[0])
        ok_tol = obs_tol is not None and abs(obs_tol - expected_tolerance_mm) <= 1e-4
        items.append(
            DrawingCheckItem(
                field_id="GENERAL_TOLERANCES",
                location=f"{tol_field[1]} (#{tol_field[2]})",
                category="tolerance_or_standard",
                status="verified_match" if ok_tol else "mismatch",
                observed_value=tol_field[0],
                expected_rule=f"{_fmt_mm(expected_tolerance_mm)} mm",
                reason=(
                    "Stated tolerance matches configured requirement."
                    if ok_tol
                    else "Stated drawing tolerance does not match configured tolerance requirement."
                ),
                corrective_action="No action required."
                if ok_tol
                else "Correct GENERAL_TOLERANCE_MM field.",
            )
        )

    weld_field = kv.get("WELD_SPEC")
    if not require_weld_check:
        items.append(
            DrawingCheckItem(
                field_id="WELD_SYMBOLS",
                location="SHEET",
                category="tolerance_or_standard",
                status="unknown",
                observed_value=weld_field[0] if weld_field else None,
                expected_rule="No weld standard configured for this model",
                reason="Model and criteria specify no weld symbols; weld checking remains unconfigured/unknown.",
                corrective_action="Supply weld criteria only when structural/drafting weld standards apply.",
            )
        )
    elif not weld_field or not weld_field[0]:
        items.append(
            DrawingCheckItem(
                field_id="WELD_SYMBOLS",
                location="TITLE_BLOCK",
                category="tolerance_or_standard",
                status="missing_required_field",
                observed_value=None,
                expected_rule="Explicit WELD_SPEC declaration required",
                reason="Weld specification requirement enabled but WELD_SPEC annotation is missing.",
                corrective_action="Add required WELD_SPEC callout to the engineering drawing.",
            )
        )
    else:
        items.append(
            DrawingCheckItem(
                field_id="WELD_SYMBOLS",
                location=f"{weld_field[1]} (#{weld_field[2]})",
                category="tolerance_or_standard",
                status="verified_match",
                observed_value=weld_field[0],
                expected_rule="Explicit WELD_SPEC declaration present",
                reason="Required WELD_SPEC annotation present (symbol graphic geometry requires human drafting inspection).",
                corrective_action="Verify weld leg/throat symbols visually on sheet.",
            )
        )

    return items


@router.post(
    "/revisions/{key}/drawings/check",
    response_model=DrawingCheckReport,
    status_code=201,
)
def check_uploaded_drawing(
    request: Request,
    project: UUID,
    key: UUID,
    file: UploadFile,
    bundle_id: Annotated[UUID | None, Form()] = None,
    expected_tolerance_mm: Annotated[float | None, Form(ge=0, le=100)] = None,
    require_weld_check: Annotated[bool, Form()] = False,
) -> DrawingCheckReport:
    raw_name = (file.filename or "").replace("\\", "/").split("/")[-1]
    if not raw_name or len(raw_name) > 255 or any(ord(c) < 32 for c in raw_name):
        raise HTTPException(422, "Provide a valid drawing filename.")
    raw = file.file.read(MAX_DXF_UPLOAD_BYTES + 1)
    if len(raw) > MAX_DXF_UPLOAD_BYTES:
        raise HTTPException(413, "Drawing file exceeds 2 MB limit.")
    if not raw:
        raise HTTPException(422, "Empty drawing file.")
    file_digest = hashlib.sha256(raw).hexdigest()
    ext = raw_name.rsplit(".", 1)[-1].lower() if "." in raw_name else "unknown"

    with transaction(request) as (db, actor):
        membership(db, actor, project, EXPORT)
        rev = components.revision(db, project, key)
        if bundle_id:
            b = bundles.fetch(db, project, bundle_id)
            if b["revision_id"] != key:
                raise HTTPException(409, "Bundle does not belong to selected revision.")
            rev_meta = b["snapshot"]["static"]
            findings_src = rev_meta["pairs"]
        else:
            loaded = store.load(db, key, False)
            rev_meta = loaded
            findings_src = loaded["pairs"]
        step_row = db.execute(
            "SELECT id, model_id, digest, source_step FROM revisions WHERE id=%s",
            (key,),
        ).fetchone()
        if not step_row:
            raise HTTPException(404, "Revision unavailable.")
        raw_step = bytes(step_row["source_step"])
        step_digest = step_row["digest"]
        model_id = step_row["model_id"]
        findings = [
            {
                "id": f["id"],
                "gap": f["gap"],
                "min_mm": ((f.get("evaluation") or {}).get("rule") or {}).get(
                    "minimum_mm"
                )
                if ((f.get("evaluation") or {}).get("rule") or {}).get("minimum_mm")
                is not None
                else rev_meta.get("minimum", 0.0),
            }
            for f in findings_src
        ]

    # Unsupported format or binary DXF short-circuit (zero untrusted parser execution)
    items: list[DrawingCheckItem] = []
    source_format = ext
    if ext != "dxf":
        items.append(
            DrawingCheckItem(
                field_id="FORMAT",
                location="FILE",
                category="security_or_format",
                status="unsupported",
                observed_value=f".{ext}",
                expected_rule=".dxf (ASCII R2000-R2018)",
                reason=(
                    f"Format '.{ext}' is outside the bounded ASCII DXF checker scope; "
                    "no PDF vector interpretation, DWG parsing, or OCR is performed."
                ),
                corrective_action="Upload a review drawing in supported ASCII DXF format.",
            )
        )
        overall_status = "unsupported"
    elif b"\x00" in raw or raw.lstrip().startswith(b"AutoCAD Binary DXF"):
        source_format = "dxf-binary"
        items.append(
            DrawingCheckItem(
                field_id="FORMAT",
                location="FILE",
                category="security_or_format",
                status="unsupported",
                observed_value="AutoCAD Binary DXF",
                expected_rule="ASCII DXF (R2000-R2018)",
                reason="Binary DXF files are rejected by the bounded ASCII DXF checker.",
                corrective_action="Re-export as ASCII DXF.",
            )
        )
        overall_status = "unsupported"
    else:
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            try:
                text = raw.decode("latin-1")
            except UnicodeDecodeError:
                text = ""
        parsed = None
        security_flags: list[str] = []
        if not text:
            items.append(
                DrawingCheckItem(
                    field_id="FILE_ENCODING",
                    location="FILE",
                    category="security_or_format",
                    status="unreadable",
                    observed_value=None,
                    expected_rule="Readable ASCII/UTF-8 DXF text",
                    reason="File could not be decoded as readable DXF text.",
                    corrective_action="Upload an uncorrupted ASCII DXF drawing.",
                )
            )
            overall_status = "incomplete"
        else:
            try:
                parsed, security_flags = _extract_rendered_dxf_fields(text)
            except (ezdxf.DXFError, ValueError, RuntimeError) as exc:
                items.append(
                    DrawingCheckItem(
                        field_id="DXF_STRUCTURE",
                        location="FILE",
                        category="security_or_format",
                        status="unsupported" if "limit" in str(exc) else "unreadable",
                        observed_value=None,
                        expected_rule="Valid bounded ASCII DXF R2000-R2018",
                        reason=f"Could not parse DXF entities safely: {_clean_text(exc, 160)}",
                        corrective_action="Check DXF export validity and entity limits.",
                    )
                )
                overall_status = "unsupported" if "limit" in str(exc) else "incomplete"
            else:
                if security_flags:
                    for idx, flag in enumerate(security_flags[:5]):
                        items.append(
                            DrawingCheckItem(
                                field_id=f"SECURITY_POLICY_{idx + 1}",
                                location="ENTITIES/BLOCKS",
                                category="security_or_format",
                                status="unsupported",
                                observed_value=flag,
                                expected_rule="Self-contained vector entities only (no XREF, raster, OLE, underlay, proxy)",
                                reason=flag,
                                corrective_action="Remove external references, raster images, OLE objects, and proxies.",
                            )
                        )
                    overall_status = "unsupported"
                else:
                    proj = _run_projection(raw_step, step_digest)
                    items = _build_check_items(
                        parsed,
                        {**rev, "model_id": model_id},
                        proj["extents_mm"],
                        findings,
                        expected_tolerance_mm,
                        require_weld_check,
                    )
                    if any(x.status == "mismatch" for x in items):
                        overall_status = "mismatch"
                    elif any(
                        x.status
                        in ("missing_required_field", "unreadable", "ambiguous")
                        for x in items
                    ):
                        overall_status = "incomplete"
                    elif any(x.status == "unsupported" for x in items):
                        overall_status = "unsupported"
                    else:
                        overall_status = "verified_match"

    counts = {
        "verified_count": sum(1 for x in items if x.status == "verified_match"),
        "mismatch_count": sum(1 for x in items if x.status == "mismatch"),
        "missing_count": sum(
            1
            for x in items
            if x.status in ("missing_required_field", "unreadable", "ambiguous")
        ),
        "unknown_count": sum(1 for x in items if x.status == "unknown"),
        "unsupported_count": sum(1 for x in items if x.status == "unsupported"),
    }
    report_payload = {
        **counts,
        "items": [x.model_dump(mode="json") for x in items],
        "limitations": LIMITATIONS_CHECKER,
    }

    with transaction(request) as (db, actor):
        membership(db, actor, project, EXPORT, exclusive=True)
        components.revision(db, project, key)
        if bundle_id:
            b2 = bundles.fetch(db, project, bundle_id)
            if b2["revision_id"] != key:
                raise HTTPException(409, "Bundle mismatch.")
        inserted = db.execute(
            """INSERT INTO drawing_checks(
                project_id,model_id,revision_id,bundle_id,source_filename,source_digest,
                source_format,overall_status,report,author
               ) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
               RETURNING id,seq,project_id,model_id,revision_id,bundle_id,source_filename,
                source_digest,source_format,overall_status,author,created""",
            (
                project,
                model_id,
                key,
                bundle_id,
                raw_name,
                file_digest,
                source_format,
                overall_status,
                Jsonb(report_payload),
                actor,
            ),
        ).fetchone()
        audit(db, actor, "drawing.check", project, inserted["id"])
        return DrawingCheckReport(
            **inserted,
            **counts,
            items=items,
            limitations=LIMITATIONS_CHECKER,
        )


@router.get("/revisions/{key}/drawings/checks", response_model=list[DrawingCheckReport])
def list_drawing_checks(
    request: Request, project: UUID, key: UUID
) -> list[DrawingCheckReport]:
    with transaction(request) as (db, actor):
        membership(db, actor, project)
        components.revision(db, project, key)
        rows = db.execute(
            """SELECT id,seq,project_id,model_id,revision_id,bundle_id,source_filename,
               source_digest,source_format,overall_status,report,author,created
               FROM drawing_checks WHERE project_id=%s AND revision_id=%s ORDER BY seq DESC LIMIT 50""",
            (project, key),
        ).fetchall()
        out: list[DrawingCheckReport] = []
        for r in rows:
            rep = r["report"]
            out.append(
                DrawingCheckReport(
                    id=r["id"],
                    seq=r["seq"],
                    project_id=r["project_id"],
                    model_id=r["model_id"],
                    revision_id=r["revision_id"],
                    bundle_id=r["bundle_id"],
                    source_filename=r["source_filename"],
                    source_digest=r["source_digest"],
                    source_format=r["source_format"],
                    overall_status=r["overall_status"],
                    verified_count=rep["verified_count"],
                    mismatch_count=rep["mismatch_count"],
                    missing_count=rep["missing_count"],
                    unknown_count=rep["unknown_count"],
                    unsupported_count=rep["unsupported_count"],
                    items=[DrawingCheckItem(**it) for it in rep["items"]],
                    limitations=rep.get("limitations", LIMITATIONS_CHECKER),
                    author=r["author"],
                    created=r["created"],
                )
            )
        return out
