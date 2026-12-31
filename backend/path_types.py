"""Nominal inputs and immutable path evidence."""

from datetime import datetime
from math import dist, hypot
from typing import Annotated, Literal
from uuid import UUID

from engineering import CONTACT, NewRule, Wire
from pydantic import Field, StrictBool, StrictFloat, model_validator

Kind = Literal["installation", "removal", "maintenance", "tool"]
Number = Annotated[StrictFloat, Field(ge=-1e7, le=1e7)]
Length = Annotated[Number, Field(gt=0)]
Vec = tuple[Number, Number, Number]
I = ((1, 0, 0), (0, 1, 0), (0, 0, 1))


def unit(v):
    n = hypot(*v)
    if not n:
        raise ValueError("Zero vector")
    return [x / n for x in v]


class Interface(Wire):
    target_id: UUID
    obstacle_id: UUID
    phase: Literal["start", "end", "static"]
    point_mm: Vec
    normal: Vec


class Margin(NewRule):
    kind: Kind
    previous: UUID | None = None
    interfaces: list[Interface] = Field(default_factory=list, max_length=25)

    @model_validator(mode="after")
    def permissions(self):
        if self.contact_allowed != bool(self.interfaces):
            raise ValueError("Contact permission requires specific interfaces")
        for i in self.interfaces:
            unit(i.normal)
        return self


class Record(Wire):
    id: UUID
    project_id: UUID
    version: int
    author: UUID
    created: datetime


class Rule(Record):
    policy: Margin


class Pose(Wire):
    origin: Vec
    rotation: tuple[Vec, Vec, Vec] = I

    @model_validator(mode="after")
    def rigid(self):
        a, b, c = self.rotation
        cross = [
            a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0],
        ]
        if (
            any(abs(hypot(*v) - 1) > 1e-12 for v in self.rotation)
            or dist(cross, c) > 1e-12
            or abs(sum(x * y for x, y in zip(a, b))) > 1e-12
        ):
            raise ValueError("Expected proper orthonormal rotation")
        return self


class Box(Pose):
    shape: Literal["box"]
    size: tuple[Length, Length, Length]


class Cylinder(Pose):
    shape: Literal["cylinder"]
    radius: Length
    length: Length


class PathInput(Wire):
    required: StrictBool = True
    kind: Kind
    previous: UUID | None = None
    target_id: UUID | None = None
    reference: str = Field(min_length=1, max_length=500, pattern=r"\S")
    unit: Literal["mm", "cm", "m", "in"]
    frame: Literal["world", "local"]
    envelope: Box | Cylinder | None = None
    direction: Vec | None = None
    travel: Length | None = None
    from_destination: StrictBool = False
    start_offset: Vec | None = None
    rotation_degrees: Number = 0
    trajectory: Literal["linear", "curved", "multi_segment"] = "linear"

    @model_validator(mode="after")
    def check(self):
        if self.kind != "installation" and (
            self.from_destination or self.start_offset is not None
        ):
            raise ValueError("Only installation has a destination offset")
        if self.kind == "maintenance" and (self.direction or self.travel):
            raise ValueError("Maintenance is static")
        if self.envelope and self.kind in ("removal", "installation"):
            raise ValueError("Translation requires actual occurrence")
        for v in [
            self.travel,
            *(self.start_offset or []),
            *(self.envelope.origin if self.envelope else []),
            *(
                self.envelope.size
                if isinstance(self.envelope, Box)
                else [self.envelope.radius, self.envelope.length]
                if self.envelope
                else []
            ),
        ]:
            if v is not None and abs(v) * self.factor() > 1e7:
                raise ValueError("Normalized dimension exceeds supported range")
        if self.direction:
            d = unit(self.direction)
            if (
                self.travel
                and self.start_offset
                and dist(self.start_offset, [-x * self.travel for x in d])
                * self.factor()
                > CONTACT
            ):
                raise ValueError("Start plus stroke must reach destination")
        return self

    def factor(self):
        return {"mm": 1, "cm": 10, "m": 1000, "in": 25.4}[self.unit]

    def normalized(self):
        s = self.model_dump(mode="json")
        k = self.factor()
        for obj, keys in [
            (s, ["travel", "start_offset"]),
            (s["envelope"], ["origin", "radius", "length", "size"]),
        ]:
            for key in keys:
                if obj and (v := obj.get(key)) is not None:
                    obj[key] = [x * k for x in v] if isinstance(v, list) else v * k
        if self.direction:
            s["direction"] = unit(self.direction)
        s["unit"] = "mm"
        return s


class Spec(Record):
    series: UUID
    revision_id: UUID
    model_id: UUID
    target_id: UUID | None
    nominal: PathInput
    normalized: PathInput


class Execute(Wire):
    configuration: str = Field(pattern="^[0-9a-f]{64}$")


class PathConfiguration(Execute):
    inputs: dict


class Summary(Execute):
    id: UUID
    project_id: UUID
    revision_id: UUID
    spec_id: UUID
    run_id: UUID
    kind: Kind
    outcome: Literal["clear", "blocked", "review", "incomplete"]
    reason: str | None
    retryable: bool
    author: UUID
    created: datetime


class PathMeasurement(Wire):
    obstacle_id: UUID
    role: Literal["mount", "obstacle"]
    rule_id: UUID | None
    geometric: Literal["clash", "contact", "separated"]
    outcome: Literal["blocked", "clear", "review", "incomplete"]
    deficit_mm: float | None
    minimum_gap_mm: float
    start_gap_mm: float
    end_gap_mm: float
    swept_overlap_mm3: float
    points_world_mm: tuple[
        tuple[StrictFloat, StrictFloat, StrictFloat],
        tuple[StrictFloat, StrictFloat, StrictFloat],
    ]
    first_contact_mm: float | None
    contact_method: str
    contact_interval_mm: tuple[float, float] | None
    permitted_interface: bool


class PathEvidence(Summary):
    inputs: dict
    overlay: dict | None
    obstacles: list[PathMeasurement]
