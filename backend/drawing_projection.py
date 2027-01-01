"""Isolated CAD 2D orthographic and isometric projection helper (millimetres)."""

from __future__ import annotations

import hashlib
import json
import math
import sys
from pathlib import Path

from geometry import read_solids

MAX_SEGMENTS = 12_000
ISO_COS = math.cos(math.radians(30.0))
ISO_SIN = 0.5


def _round_pt2(u: float, v: float) -> list[float]:
    return [round(float(u), 4) + 0.0, round(float(v), 4) + 0.0]


def _project_pt(pt: tuple[float, float, float], view: str) -> list[float]:
    x, y, z = pt
    if view == "front":
        return _round_pt2(x, z)
    if view == "top":
        return _round_pt2(x, y)
    if view == "side":
        return _round_pt2(y, z)
    if view == "iso":
        return _round_pt2((x - y) * ISO_COS, z + (x + y) * ISO_SIN)
    raise ValueError(f"Unknown view {view}")


def _sample_edge_3d(edge) -> list[tuple[float, float, float]]:
    if edge.geomType() == "LINE":
        return [edge.startPoint().toTuple(), edge.endPoint().toTuple()]
    pts, _ = edge.sample(24)
    out = [p.toTuple() for p in pts]
    end_pt = edge.endPoint().toTuple()
    if not out or math.dist(out[-1], end_pt) > 1e-6:
        out.append(end_pt)
    if edge.IsClosed() and len(out) >= 2 and math.dist(out[0], out[-1]) > 1e-6:
        out.append(out[0])
    return out


def _cylinder_silhouette_edges(part) -> list[list[tuple[float, float, float]]]:
    """Add orthographic silhouette generator lines for cylindrical faces."""
    from OCP.BRepAdaptor import BRepAdaptor_Surface

    view_dirs = [(0.0, 1.0, 0.0), (0.0, 0.0, 1.0), (1.0, 0.0, 0.0)]
    extra: list[list[tuple[float, float, float]]] = []
    for face in part.Faces():
        if face.geomType() != "CYLINDER":
            continue
        surf = BRepAdaptor_Surface(face.wrapped)
        cyl = surf.Cylinder()
        radius = cyl.Radius()
        loc = cyl.Location()
        axis_dir = cyl.Axis().Direction()
        ax = (axis_dir.X(), axis_dir.Y(), axis_dir.Z())
        umin, umax, vmin, vmax = (
            surf.FirstUParameter(),
            surf.LastUParameter(),
            surf.FirstVParameter(),
            surf.LastVParameter(),
        )
        if not math.isfinite(vmin) or not math.isfinite(vmax):
            continue
        origin = (loc.X(), loc.Y(), loc.Z())
        p0 = tuple(origin[i] + vmin * ax[i] for i in range(3))
        p1 = tuple(origin[i] + vmax * ax[i] for i in range(3))
        if abs(umax - umin) < 2 * math.pi - 1e-3:
            continue
        for vd in view_dirs:
            cross = (
                ax[1] * vd[2] - ax[2] * vd[1],
                ax[2] * vd[0] - ax[0] * vd[2],
                ax[0] * vd[1] - ax[1] * vd[0],
            )
            norm = math.hypot(*cross)
            if norm < 1e-6:
                continue
            perp = tuple((c / norm) * radius for c in cross)
            for sign in (-1.0, 1.0):
                extra.append(
                    [
                        tuple(p0[i] + sign * perp[i] for i in range(3)),
                        tuple(p1[i] + sign * perp[i] for i in range(3)),
                    ]
                )
    return extra


def project_step(src: Path, expected_digest: str) -> dict:
    raw = src.read_bytes()
    actual_digest = hashlib.sha256(raw).hexdigest()
    if actual_digest != expected_digest:
        raise ValueError("Stored STEP digest mismatch")
    parts, unit, _traces = read_solids(src)
    if not 2 <= len(parts) <= 25:
        raise ValueError("STEP assembly must contain 2 to 25 solids")

    polylines_3d: list[list[tuple[float, float, float]]] = []
    solid_boxes: list[dict] = []
    seg_count = 0

    xmin = ymin = zmin = float("inf")
    xmax = ymax = zmax = float("-inf")

    for idx, part in enumerate(parts):
        if not part.isValid():
            raise ValueError("Invalid solid in stored STEP revision")
        bb = part.BoundingBox()
        xmin = min(xmin, bb.xmin)
        ymin = min(ymin, bb.ymin)
        zmin = min(zmin, bb.zmin)
        xmax = max(xmax, bb.xmax)
        ymax = max(ymax, bb.ymax)
        zmax = max(zmax, bb.zmax)
        solid_boxes.append(
            {
                "ordinal": idx,
                "min": [
                    round(bb.xmin, 6) + 0.0,
                    round(bb.ymin, 6) + 0.0,
                    round(bb.zmin, 6) + 0.0,
                ],
                "max": [
                    round(bb.xmax, 6) + 0.0,
                    round(bb.ymax, 6) + 0.0,
                    round(bb.zmax, 6) + 0.0,
                ],
                "size": [
                    round(bb.xlen, 6) + 0.0,
                    round(bb.ylen, 6) + 0.0,
                    round(bb.zlen, 6) + 0.0,
                ],
                "volume": round(part.Volume(), 6) + 0.0,
            }
        )
        for edge in part.Edges():
            if seg_count >= MAX_SEGMENTS:
                break
            pts = _sample_edge_3d(edge)
            if len(pts) >= 2:
                polylines_3d.append(pts)
                seg_count += len(pts) - 1
        for sil in _cylinder_silhouette_edges(part):
            if seg_count >= MAX_SEGMENTS:
                break
            polylines_3d.append(sil)
            seg_count += 1

    views: dict[str, dict] = {}
    for vname in ("front", "top", "side", "iso"):
        lines_2d: list[list[list[float]]] = []
        umin = vmin = float("inf")
        umax = vmax = float("-inf")
        for pl in polylines_3d:
            proj = [_project_pt(p, vname) for p in pl]
            for u, v in proj:
                umin = min(umin, u)
                vmin = min(vmin, v)
                umax = max(umax, u)
                vmax = max(vmax, v)
            lines_2d.append(proj)
        if not lines_2d:
            umin = vmin = umax = vmax = 0.0
        views[vname] = {
            "bounds": [umin, vmin, umax, vmax],
            "polylines": lines_2d,
        }

    return {
        "source_unit": unit,
        "solid_count": len(parts),
        "extents_mm": {
            "x": round(xmax - xmin, 6) + 0.0,
            "y": round(ymax - ymin, 6) + 0.0,
            "z": round(zmax - zmin, 6) + 0.0,
            "min": [round(xmin, 6) + 0.0, round(ymin, 6) + 0.0, round(zmin, 6) + 0.0],
            "max": [round(xmax, 6) + 0.0, round(ymax, 6) + 0.0, round(zmax, 6) + 0.0],
        },
        "solids": solid_boxes,
        "segment_count": seg_count,
        "views": views,
    }


if __name__ == "__main__":
    src_path = Path(sys.argv[1])
    digest = sys.argv[2]
    out_path = Path(sys.argv[3])
    try:
        payload = project_step(src_path, digest)
    except (ValueError, RuntimeError, OSError) as exc:
        payload = {"error": str(exc)}
    out_path.write_text(json.dumps(payload, allow_nan=False), encoding="utf-8")
