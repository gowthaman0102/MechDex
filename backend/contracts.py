"""Public wire formats for the existing STEP review workspace."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    NonNegativeFloat,
    NonNegativeInt,
    PositiveInt,
)

from engineering import Policy


class Wire(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


Point = tuple[float, float, float]
Triangle = tuple[NonNegativeInt, NonNegativeInt, NonNegativeInt]
Status = Literal["clear", "contact", "clash", "clearance", "incomplete"]


class Properties(Wire):
    signature: str
    size: Point
    center: Point
    volume: float
    source_unit: str


class PreviewSolid(Properties):
    v: list[Point]
    f: list[Triangle]


class Occurrence(PreviewSolid):
    id: UUID


class EvidenceSolid(Properties):
    id: UUID


class Measurement(Wire):
    a: NonNegativeInt
    b: NonNegativeInt
    status: Status
    severity: Literal["high", "medium", "review", "none", "low"]
    gap: NonNegativeFloat = Field(description="Closest distance in mm")
    deficit: NonNegativeFloat = Field(description="Separation shortfall in mm")
    overlap: NonNegativeFloat = Field(description="Common volume in cubic mm")
    points: tuple[Point, Point] = Field(description="Closest XYZ witnesses in mm")


class ConfirmedClass(Wire):
    class_id: UUID
    event_id: UUID


class Explanation(Wire):
    rule: Policy | None
    basis: str
    geometric: Literal["clash", "contact", "separated"]
    outcome: Literal["pass", "fail", "review", "incomplete"]
    clearance_complete: bool
    contact_tolerance_mm: float
    volume_tolerance_mm3: float
    policy_engine: str
    assignments: dict[UUID, ConfirmedClass]


class Finding(Measurement):
    evaluation: Explanation | None = Field(default=None, exclude_if=lambda v: v is None)
    deficit: NonNegativeFloat | None
    id: UUID
    left_id: UUID
    right_id: UUID


class Calculation(Wire):
    minimum: float = Field(ge=0, le=10000, description="Minimum separation in mm")
    engine: str
    elapsed_ms: NonNegativeInt
    digest: str = Field(pattern=r"^[a-f0-9]{64}$")


class Preview(Calculation):
    units: Literal["mm"]
    parts: list[PreviewSolid]
    pairs: list[Measurement]


class RevisionHeader(Calculation):
    id: UUID
    number: PositiveInt
    model_id: UUID
    project_id: UUID
    model: str
    project: str
    parent_id: UUID | None
    created: datetime
    filename: str
    run_id: UUID
    rule_id: UUID
    rule_version: PositiveInt
    review_state: Literal["Pending review"]


class Catalog(Wire):
    persistent: bool
    items: list[RevisionHeader]


class Review(RevisionHeader):
    units: Literal["mm"]
    pairs: list[Finding]
    unchecked: list[str]


class Revision(Review):
    parts: list[Occurrence]


class Evidence(Review):
    parts: list[EvidenceSolid]


class Unmatched(Wire):
    after: UUID
    change: Literal["Unmatched"]


class Matched(Wire):
    current_gap: float | None = Field(default=None, exclude_if=lambda v: v is None)
    previous_minimum: float | None = Field(default=None, exclude_if=lambda v: v is None)
    current_minimum: float | None = Field(default=None, exclude_if=lambda v: v is None)
    criteria_changed: bool | None = Field(default=None, exclude_if=lambda v: v is None)
    provenance: list[str] | None = Field(default=None, exclude_if=lambda v: v is None)
    mapping_events: list[UUID] | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    after: UUID
    change: Literal[
        "Criteria changed",
        "Incomplete",
        "Review contact",
        "Still clear",
        "Still open",
        "Resolved",
        "New issue",
        "Issue changed",
    ]
    before: UUID
    previous_gap: NonNegativeFloat
    previous_status: Status
    delta: float = Field(description="New gap minus old gap in mm")


class Comparison(Wire):
    baseline_run: UUID | None = Field(default=None, exclude_if=lambda v: v is None)
    target_run: UUID | None = Field(default=None, exclude_if=lambda v: v is None)
    mapping_version: int | None = Field(default=None, exclude_if=lambda v: v is None)
    baseline: UUID
    target: UUID
    previous_minimum: NonNegativeFloat
    unmatched_before: list[UUID]
    method: str
    rows: list[Unmatched | Matched]
