"""Measurements are made on CAD solids, never the viewer triangles."""

import hashlib
import json
import math
import sys
from pathlib import Path

import cadquery as cq
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPCAFControl import STEPCAFControl_Reader
from OCP.TColStd import TColStd_SequenceOfAsciiString as Sequence

from identity import metadata


def check(a, b, minimum):
    distance = BRepExtrema_DistShapeShape(a.wrapped, b.wrapped)
    if not distance.IsDone():
        raise ValueError("Distance calculation incomplete")
    gap = distance.Value()
    volume = a.intersect(b).Volume() if gap <= 1e-7 else 0.0
    status = (
        "clash"
        if volume > 1e-6
        else "contact"
        if gap <= 1e-7
        else "clearance"
        if gap + 1e-7 < minimum
        else "clear"
    )
    points = [
        list(p.Coord()) for p in (distance.PointOnShape1(1), distance.PointOnShape2(1))
    ]
    return {
        "status": status,
        "gap": gap,
        "overlap": volume,
        "points": points,
        "deficit": max(0, minimum - gap),
    }


def describe(part):
    """Candidate signature only. Translation cancels, orientation remains significant."""
    box = part.BoundingBox()
    lengths = [box.xlen, box.ylen, box.zlen]
    center = part.Center()

    def rounded(x):
        return round(x, 5) + 0.0

    stats = [
        rounded(part.Volume()),
        rounded(part.Area()),
        list(map(rounded, lengths)),
        sorted((face.geomType(), rounded(face.Area())) for face in part.Faces()),
        sorted((e.geomType(), rounded(e.Length())) for e in part.Edges()),
        sorted(
            tuple(map(rounded, (v.Center() - center).toTuple()))
            for v in part.Vertices()
        ),
    ]
    return {
        "signature": hashlib.sha256(json.dumps(stats).encode()).hexdigest(),
        "size": lengths,
        "center": center.toTuple(),
        "volume": part.Volume(),
    }


def read_solids(path):
    """Use CadQuery's STEP reader directly to check units and transfer outcomes."""
    xde = STEPCAFControl_Reader()
    reader = xde.ChangeReader()
    if reader.ReadFile(str(path)) != IFSelect_RetDone:
        raise ValueError("STEP file could not be loaded.")
    lengths = Sequence()
    reader.FileUnits(lengths, Sequence(), Sequence())
    units = {
        lengths.Value(i + 1).ToCString().strip().lower()
        for i in range(lengths.Length())
    }
    if len(units) != 1 or not units <= {
        "millimetre",
        "centimetre",
        "metre",
        "inch",
        "foot",
    }:
        raise ValueError(
            "STEP units missing, mixed or unsupported. Re-export in millimetres."
        )
    reader.SetSystemLengthUnit(1.0)
    for i in range(reader.NbRootsForTransfer()):
        if not reader.TransferRoot(i + 1):
            raise ValueError("STEP transfer incomplete. Check all roots before review.")
    if not reader.NbShapes():
        raise ValueError("STEP model contains no shapes.")
    shape = cq.Shape.cast(reader.OneShape())
    parts = shape.Solids()
    if len(shape.Faces()) != sum(len(p.Faces()) for p in parts):
        raise ValueError(
            "STEP includes loose or shared faces. Export separate closed solids."
        )
    # Do not resolve external files from an upload.
    info = [None] * len(parts)
    if (
        2 <= len(parts) <= 25
        and b"DOCUMENT_FILE" not in Path(path).read_bytes().upper()
    ):
        try:
            info = metadata(xde, parts)
        except (ValueError, RuntimeError, TypeError, AttributeError):
            pass
    return parts, units.pop(), info


def analyze(path, minimum):
    if not math.isfinite(minimum) or not 0 <= minimum <= 10000:
        raise ValueError("Invalid threshold")
    parts, source_unit, identities = read_solids(path)
    if not 2 <= len(parts) <= 25:
        raise ValueError("Use a STEP model with 2 to 25 separate solids.")
    meshes = []
    count = 0
    for part in parts:
        if not part.isValid():
            raise ValueError("Invalid solid. Repair the STEP file before review.")
        properties = describe(part)
        properties["identity"] = identities[len(meshes)]
        properties["source_unit"] = source_unit
        vertices, faces = part.tessellate(0.12, 0.28)
        count += len(faces)
        if not faces or count > 60000:
            raise ValueError("Use a simpler model (60,000 triangles maximum).")
        meshes.append(dict(v=[v.toTuple() for v in vertices], f=faces, **properties))
    pairs = [
        dict(a=j, b=i, **check(parts[j], parts[i], minimum))
        for i in range(len(parts))
        for j in range(i)
    ]
    pairs.sort(
        key=lambda p: (
            ["clash", "clearance", "contact", "clear"].index(p["status"]),
            p["gap"],
        )
    )
    for p in pairs:
        p["severity"] = {
            "clash": "high",
            "contact": "review",
            "clearance": "medium",
            "clear": "none",
        }[p["status"]]
    return {"parts": meshes, "pairs": pairs, "minimum": minimum, "units": "mm"}


if __name__ == "__main__":
    try:
        result = analyze(sys.argv[1], float(sys.argv[2]))
    except ValueError as e:
        result = {
            "error": str(e)
            if "STEP" in str(e) or "triangle" in str(e)
            else "Could not read the model. Check the STEP solids."
        }
    Path(sys.argv[3]).write_text(json.dumps(result, allow_nan=False))
