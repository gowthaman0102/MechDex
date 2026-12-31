"""Deterministic policy resolution over exact, previously measured CAD facts."""

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StringConstraints,
    model_validator,
)


class Wire(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


CONTACT = 1e-7
VOLUME = 1e-6
ENGINE = "clearance-policy-1"


class Settings(Wire):
    source_value: float = Field(ge=0, strict=True)
    unit: Literal["mm", "cm", "m", "in"]
    tolerance_mm: float = Field(default=CONTACT, ge=0, le=0.001, strict=True)
    contact_allowed: StrictBool = False
    severity: Literal["low", "medium", "high"] = "medium"
    reference: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)
    ]
    active: StrictBool = True

    def normalized(self):
        return float(
            Decimal(str(self.source_value))
            * Decimal({"mm": "1", "cm": "10", "m": "1000", "in": "25.4"}[self.unit])
        )

    @model_validator(mode="after")
    def range_check(self):
        if self.normalized() > 10000:
            raise ValueError("Minimum exceeds 10000 mm")
        return self


class NewRule(Settings):
    scope: Literal["occurrence", "class", "model", "project"]
    selectors: list[UUID] = Field(max_length=2)

    @model_validator(mode="after")
    def scope_check(self):
        if (
            len(self.selectors)
            != {"project": 0, "model": 1, "occurrence": 2, "class": 2}[self.scope]
        ):
            raise ValueError("Invalid selector count")
        if self.scope == "occurrence" and len(set(self.selectors)) != 2:
            raise ValueError("Two different occurrences required")
        return self


class Edit(Settings):
    previous: UUID


class Policy(NewRule):
    id: UUID
    rule_id: UUID
    project_id: UUID
    version: int
    minimum_mm: float
    author: UUID | None
    created: datetime


def select(rules, assignments, left, right):
    pair = sorted([str(left), str(right)])
    classes = [assignments.get(oid, {}).get("class_id") for oid in pair]
    active = [r for r in rules if r["active"]]
    for scope in ("occurrence", "class", "model", "project"):
        candidates = [r for r in active if r["scope"] == scope]
        if scope == "occurrence":
            candidates = [r for r in candidates if r["selectors"] == pair]
        elif scope == "class":
            known = [c for c in classes if c]
            if len(known) != 2:
                if any(not known or known[0] in r["selectors"] for r in candidates):
                    return (
                        None,
                        "Unconfirmed classification could change the applicable rule",
                    )
                continue
            candidates = [r for r in candidates if r["selectors"] == sorted(known)]
        if len(candidates) > 1:
            raise ValueError("Conflicting policies")
        if candidates:
            return candidates[0], scope + " precedence"
    return None, "No active clearance rule"


def evaluate(facts, inputs, left, right):
    rule, basis = select(inputs["rules"], inputs["assignments"], left, right)
    gap = facts["gap"]
    geometric = (
        "clash"
        if facts["overlap"] > VOLUME
        else "contact"
        if gap <= CONTACT
        else "separated"
    )
    deficit = max(0.0, rule["minimum_mm"] - gap) if rule else None
    if geometric == "clash":
        status, severity, outcome = "clash", "high", "fail"
    elif rule is None:
        status, severity, outcome = "incomplete", "review", "incomplete"
    elif geometric == "contact" and not rule["contact_allowed"]:
        status, severity, outcome = "contact", "review", "review"
    elif (geometric == "contact" and rule["minimum_mm"] > 0) or deficit > rule[
        "tolerance_mm"
    ]:
        status, severity, outcome = "clearance", rule["severity"], "fail"
    else:
        status, severity, outcome = "clear", "none", "pass"
    evaluation = {
        "rule": rule,
        "basis": basis,
        "geometric": geometric,
        "outcome": outcome,
        "contact_tolerance_mm": CONTACT,
        "volume_tolerance_mm3": VOLUME,
        "policy_engine": ENGINE,
        "assignments": {
            str(o): inputs["assignments"][str(o)]
            for o in (left, right)
            if str(o) in inputs["assignments"]
        },
        "clearance_complete": bool(rule),
    }
    return {
        "status": status,
        "severity": severity,
        "deficit": deficit,
        "evaluation": evaluation,
    }
