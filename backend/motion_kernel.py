"""Isolated exact CAD computation. All distances in world millimetres."""

import hashlib
import json
import math
import sys
from dataclasses import dataclass
from pathlib import Path

import cadquery as cq
import numpy as np
from engineering import CONTACT as EPS
from engineering import VOLUME
from geometry import describe, read_solids
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
from OCP.BRepExtrema import BRepExtrema_DistShapeShape


class Unsupported(Exception):
    pass


def restore(src, data):
    if hashlib.sha256(src.read_bytes()).hexdigest() != data["digest"]:
        raise Unsupported("STEP digest mismatch")
    parts, unit, traces = read_solids(src)
    records = data["occurrences"]
    if not 2 <= len(parts) == len(records) <= 25:
        raise Unsupported("Incomplete obstacle set")
    mapped = {}
    for part, trace in zip(parts, traces):
        if not part.isValid():
            raise Unsupported("Invalid CAD solid")
        actual = describe(part)
        candidates = [
            o
            for o, r in records.items()
            if r["source_unit"] == unit
            and r["signature"] == actual["signature"]
            and math.dist(actual["center"], r["center"]) <= EPS
            and abs(actual["volume"] - r["volume"]) <= VOLUME
            and trace == r["trace"]
        ]
        if len(candidates) != 1 or candidates[0] in mapped:
            raise Unsupported("Ambiguous or changed occurrence")
        mapped[candidates[0]] = part
    return mapped


@dataclass
class Primitive:
    origin: np.ndarray
    axes: np.ndarray  # columns
    dims: np.ndarray  # box lengths or cylinder radius, length

    def solid(self):
        if len(self.dims) == 2:
            return cq.Solid.makeCylinder(
                *self.dims, tuple(self.origin), tuple(self.axes[:, 2])
            )
        location = cq.Plane(
            tuple(self.origin), tuple(self.axes[:, 0]), tuple(self.axes[:, 2])
        ).location
        return cq.Solid.makeBox(*self.dims).moved(location)

    def extend(self, motion):
        v = self.axes.T @ motion
        i = int(np.argmax(abs(v)))
        if np.linalg.norm(np.delete(v, i)) > min(EPS, np.linalg.norm(v) * 1e-10) or (
            len(self.dims) == 2 and i != 2
        ):
            raise Unsupported("Stroke must follow a supported principal axis")
        dims = self.dims.copy()
        dims[i if len(dims) == 3 else 1] += abs(v[i])
        return Primitive(
            self.origin + np.minimum(0, v[i]) * self.axes[:, i], self.axes, dims
        )

    def bounds(self, n):
        v = self.axes.T @ n
        start = self.origin @ n
        if len(self.dims) == 2:
            r, h = self.dims
            radius = r * math.hypot(*v[:2])
            return start + min(0, h * v[2]) - radius, start + max(0, h * v[2]) + radius
        return start + np.minimum(v, 0) @ self.dims, start + np.maximum(
            v, 0
        ) @ self.dims

    def wire(self):
        return {
            "shape": "box" if len(self.dims) == 3 else "cylinder",
            "origin": self.origin.tolist(),
            "rotation": self.axes.tolist(),
            "dimensions": self.dims.tolist(),
        }


def common(a, b):
    op = BRepAlgoAPI_Common(a.wrapped, b.wrapped)
    if not op.IsDone() or op.Shape().IsNull():
        raise RuntimeError
    shape = cq.Shape.cast(op.Shape())
    if not shape.isValid():
        raise RuntimeError
    volume = sum(s.Volume() for s in shape.Solids())
    if not math.isfinite(volume) or volume < 0:
        raise RuntimeError
    return volume


def recognize(s):
    faces = s.Faces()
    planes = [f for f in faces if f.geomType() == "PLANE"]
    p = None
    if (
        len(planes) == len(faces) == 6
        and len(s.Vertices()) == 8
        and len(s.Edges()) == 12
        and all(e.geomType() == "LINE" for e in s.Edges())
    ):
        normals = np.array([f.normalAt().toTuple() for f in planes])
        x = normals[0]
        for y in normals[1:]:
            if abs(x @ y) > 1e-12:
                continue
            axes = np.column_stack([x, y, np.cross(x, y)])
            if np.any(
                np.linalg.norm(np.sort(abs(normals @ axes))[:, :2], axis=1) > 1e-12
            ):
                continue
            corners = np.array([v.Center().toTuple() for v in s.Vertices()]) @ axes
            lo, hi = corners.min(0), corners.max(0)
            if np.max(np.minimum(corners - lo, hi - corners)) > EPS:
                continue
            p = Primitive(axes @ lo, axes, hi - lo)
            break
    elif len(planes) == 2 and len(faces) == 3 and len(s.Edges()) == 3:
        side = next(f for f in faces if f.geomType() != "PLANE")
        if (
            side.geomType() != "CYLINDER"
            or sum(e.geomType() == "CIRCLE" for e in s.Edges()) != 2
        ):
            return None
        cyl = BRepAdaptor_Surface(side.wrapped).Cylinder()
        a, b = [np.array(f.Center().toTuple()) for f in planes]
        h = np.linalg.norm(b - a)
        z = (b - a) / h
        x = np.array(cyl.XAxis().Direction().Coord())
        if np.linalg.norm(np.cross(z, cyl.Axis().Direction().Coord())) > 1e-12 or any(
            np.linalg.norm(np.cross(z, f.normalAt().toTuple())) > 1e-12 for f in planes
        ):
            return None
        p = Primitive(
            a, np.column_stack([x, np.cross(z, x), z]), np.array([cyl.Radius(), h])
        )
    if p is None or min(p.dims) <= EPS:
        return None
    candidate = p.solid()
    vol = s.Volume()
    if abs(vol - candidate.Volume()) > max(VOLUME, vol * 1e-10) or abs(
        vol - common(s, candidate)
    ) > max(VOLUME, vol * 1e-10):
        return None
    return p


def interval(a, b, d, length):
    # Projection of A is translated by t * (direction dot normal).
    lo, hi = 0.0, length
    for n in [
        *a.axes.T,
        *b.axes.T,
        *(np.cross(x, y) for x in a.axes.T for y in b.axes.T),
    ]:
        scale = np.linalg.norm(n)
        if scale < 1e-14:
            continue
        n = n / scale
        l, r = a.bounds(n)
        u, v = b.bounds(n)
        rate = d @ n
        if abs(rate) * length < 1e-12:
            if r < u - EPS or v < l - EPS:
                return None
        else:
            start, end = sorted([(u - r) / rate, (v - l) / rate])
            lo, hi = max(lo, start), min(hi, end)
    if lo <= hi:
        return [float(lo), float(hi)]


def distance(a, b):
    op = BRepExtrema_DistShapeShape(a.wrapped, b.wrapped)
    if (
        not op.IsDone()
        or not op.NbSolution()
        or not math.isfinite(op.Value())
        or op.Value() < 0
    ):
        raise RuntimeError
    return op.Value(), [p.Coord() for p in (op.PointOnShape1(1), op.PointOnShape2(1))]


def permitted(rule, target, oid, sweep, obstacle, motion):
    if not obstacle or not rule or not rule["contact_allowed"]:
        return False
    for i in rule["interfaces"]:
        if (i["target_id"], i["obstacle_id"]) != (target, oid):
            continue
        n = np.array(i["normal"])
        n = n / math.hypot(*n)
        offset = n @ i["point_mm"]
        phase = (
            "static"
            if not np.any(motion)
            else "start"
            if motion @ n > EPS
            else "end"
            if motion @ n < -EPS
            else None
        )
        if (
            phase == i["phase"]
            and abs(sweep.bounds(n)[0] - offset) <= EPS
            and abs(obstacle.bounds(n)[1] - offset) <= EPS
        ):
            return True
    return False


def calculate(data, src):
    s = data["spec"]["normalized"]
    target = s["target_id"]
    if not target:
        raise Unsupported("Missing target")
    trace = data["occurrences"][target]["trace"]
    if not trace or trace["solid_count"] != 1:
        raise Unsupported("Unresolved or multi-solid occurrence")
    if s["rotation_degrees"] or s["trajectory"] != "linear":
        raise Unsupported("Only fixed orientation linear paths supported")
    R = np.eye(3)
    origin = np.zeros(3)
    if s["frame"] == "local":
        if trace["identity"] != "source":
            raise Unsupported("Uncertain local frame")
        transform = np.array(trace["path"][-1]["world"])
        R, origin = transform[:, :3], transform[:, 3]
        if np.linalg.norm(R.T @ R - np.eye(3)) > 1e-12 or np.linalg.det(R) < 0:
            raise Unsupported("Invalid occurrence transform")
    kind = s["kind"]
    actual = kind in ("installation", "removal")
    length = s["travel"] or 0.0
    if (actual or s["direction"] or length) and (length <= EPS or not s["direction"]):
        raise Unsupported("Missing or sub-tolerance stroke")
    if kind == "installation" and not (s["from_destination"] or s["start_offset"]):
        raise Unsupported("Specify installation start")
    direction = R @ (s["direction"] or [0, 0, 0])
    motion = direction * length
    parts = restore(src, data)
    if actual:
        start = parts.pop(target)
        if kind == "installation":
            start = start.translate(tuple(-motion))
        p = recognize(start)
        if not p:
            raise Unsupported("Moving solid is not a verified box or finite cylinder")
    else:
        e = s["envelope"]
        if not e:
            raise Unsupported("Missing envelope")
        dims = e["size"] if e["shape"] == "box" else [e["radius"], e["length"]]
        if min(dims) <= EPS:
            raise Unsupported("Envelope below kernel resolution")
        p = Primitive(
            origin + R @ e["origin"], R @ e["rotation"], np.array(dims, dtype=float)
        )
        start = p.solid()
    swept = p.extend(motion) if length else p
    body = swept.solid() if length else start
    end = start.translate(tuple(motion)) if length else start
    if not all(o.isValid() for o in (body, start, end)):
        raise RuntimeError
    rows = []
    for oid, solid in parts.items():
        gap, points = distance(body, solid)
        a = distance(start, solid)[0] if length else gap
        b = distance(end, solid)[0] if length else gap
        vol = common(body, solid) if gap <= EPS else 0.0
        if gap > min(a, b) + EPS:
            raise RuntimeError
        obstacle = recognize(solid) if gap <= EPS else None
        span = first = None
        proof = (
            "Static pose"
            if not length
            else "Separated"
            if gap > EPS
            else "Entry not proven"
        )
        if length and gap <= EPS:
            if obstacle and len(p.dims) == len(obstacle.dims) == 3:
                span = interval(p, obstacle, direction, length)
                if span and all(
                    distance(start.translate(tuple(direction * t)), solid)[0] <= EPS
                    for t in span
                ):
                    first = span[0]
                    proof = "Box separating axes, closed occupancy"
                else:
                    span = None
            if (
                first is None
                and a <= length
                and distance(start.translate(tuple(direction * a)), solid)[0] <= EPS
            ):
                first = a
                proof = "Initial distance lower bound attained"
        rule = data["resolution"][oid]["rule"]
        state = "clash" if vol > VOLUME else "contact" if gap <= EPS else "separated"
        allowed = state == "contact" and permitted(
            rule, target, oid, swept, obstacle, motion
        )
        deficit = max(0, rule["minimum_mm"] - gap) if rule else None
        if state == "clash":
            outcome = "blocked"
        elif not rule:
            outcome = "incomplete"
        elif deficit > rule["tolerance_mm"] or (
            state == "contact" and rule["minimum_mm"] > 0
        ):
            outcome = "blocked"
        elif state == "contact" and not allowed:
            outcome = "review"
        else:
            outcome = "clear"
        rows.append(
            {
                "obstacle_id": oid,
                "role": "mount" if target == oid else "obstacle",
                "rule_id": rule["id"] if rule else None,
                "geometric": state,
                "outcome": outcome,
                "deficit_mm": deficit,
                "minimum_gap_mm": gap,
                "start_gap_mm": a,
                "end_gap_mm": b,
                "swept_overlap_mm3": vol,
                "points_world_mm": points,
                "first_contact_mm": first,
                "contact_method": proof,
                "contact_interval_mm": span,
                "permitted_interface": allowed,
            }
        )
    if not any(r["role"] == "obstacle" for r in rows):
        raise Unsupported("Empty obstacle scope")
    return {
        "overlay": {
            "frame": "world",
            "unit": "mm",
            "start": p.wire(),
            "displacement": motion.tolist(),
            "occupied": swept.wire(),
            "scope": "occurrence" if actual else "envelope only",
        },
        "obstacles": rows,
    }


if __name__ == "__main__":
    root = Path(sys.argv[1])
    try:
        result = calculate(
            json.loads((root / "input.json").read_text()), root / "part.step"
        )
    except Unsupported as exc:
        result = {"reason": str(exc)}
    (root / "output.json").write_text(json.dumps(result, allow_nan=False))
