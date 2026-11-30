"""Strict audit envelopes. Literal targets reuse the existing experiment model."""

import hashlib
import json
from pathlib import Path
import sys
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from receipt_lab.workspace import LabError


QWEN = Path(__file__).resolve().parents[2] / "qwen-text"
for name in ("literal", "run"):
    loaded = sys.modules.get(name)
    if loaded is not None and Path(loaded.__file__).resolve() != QWEN / (name + ".py"):
        raise RuntimeError("unexpected_schema_module")
sys.path.insert(0, str(QWEN))
try:
    from literal import LiteralReceipt
finally:
    sys.path.pop(0)


SafeID = Annotated[str, Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,95}$")]
Hash = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class OCRLine(Strict):
    line_id: SafeID
    text: str


class ObservedInput(Strict):
    ocr_lines: list[OCRLine] = Field(min_length=1)


class Evidence(Strict):
    pointer: str
    line_id: SafeID | None
    span: list[int] | None = Field(min_length=2, max_length=2)
    role: Literal["product", "purchase_quantity", "unit_price", "item_amount",
                  "general_discount", "total", "document_kind"]
    alignment: Literal["supported", "abstained", "unannotated"]
    abstention_reason: Literal["missing", "unreadable", "unsafe", "unannotated"] | None


class Eligibility(Strict):
    included: bool
    reason: SafeID


class PrivacyProfile(Strict):
    status: Literal["unreviewed", "reviewed_synthetic", "reviewed_private_projection",
                    "reviewed_public_projection"]
    profile_id: SafeID


class LabExample(Strict):
    schema_version: Literal["lab-example.v1"]
    example_id: Hash
    source_id: SafeID
    source_revision: str = Field(min_length=1)
    source_kind: Literal["synthetic", "external", "private"]
    task: Literal["extraction", "document_kind"]
    coverage: Literal["complete", "fragment", "unannotated"]
    locale: str = Field(min_length=2, max_length=35)
    group_id: SafeID
    template_family: SafeID | None
    split: Literal["unassigned", "train", "dev", "test"]
    input: ObservedInput
    target: LiteralReceipt | None
    evidence: list[Evidence]
    label_origin: Literal["synthetic_truth", "source_annotation", "assistant_proposal", "human_confirmed"]
    eligibility: Eligibility
    privacy_profile: PrivacyProfile
    lineage: dict[SafeID, Hash]

    @model_validator(mode="after")
    def check_contract(self):
        if self.example_id != content_hash(self.model_dump(exclude={"example_id"})):
            raise ValueError("identity")
        lines = {line.line_id: line.text for line in self.input.ocr_lines}
        if len(lines) != len(self.input.ocr_lines):
            raise ValueError("duplicate_line")
        if self.lineage.get("ocr_sha256") != content_hash(self.input.model_dump()["ocr_lines"]):
            raise ValueError("ocr_lineage")
        if self.eligibility.included:
            expected_privacy = {"synthetic": "reviewed_synthetic", "private": "reviewed_private_projection",
                                "external": "reviewed_public_projection"}[self.source_kind]
            if (self.privacy_profile.status != expected_privacy or self.coverage == "unannotated"
                    or self.label_origin == "assistant_proposal"):
                raise ValueError("ineligible_label")
        if self.task == "document_kind":
            if self.target is not None or self.evidence:
                raise ValueError("document_kind_target")
            return self
        if self.target is None:
            raise ValueError("extraction_target_required")
        fields = {"/total_raw": (self.target.total_raw, "total"),
                  "/descuentos_raw": (self.target.descuentos_raw, "general_discount")}
        for index, item in enumerate(self.target.items):
            for key, role in (("descripcion", "product"), ("cantidad_raw", "purchase_quantity"),
                              ("precio_unitario_raw", "unit_price"), ("importe_raw", "item_amount")):
                fields[f"/items/{index}/{key}"] = (getattr(item, key), role)
        evidence = {entry.pointer: entry for entry in self.evidence}
        if len(evidence) != len(self.evidence) or evidence.keys() != fields.keys():
            raise ValueError("field_coverage")
        occupied = []
        for pointer, (value, role) in fields.items():
            entry = evidence[pointer]
            if entry.role != role:
                raise ValueError("field_role")
            if entry.alignment == "supported":
                if (entry.line_id not in lines or entry.span is None or entry.abstention_reason is not None
                        or value is None or not value.strip()):
                    raise ValueError("unsupported_value")
                start, end = entry.span
                if not 0 <= start < end <= len(lines[entry.line_id]) or lines[entry.line_id][start:end] != value:
                    raise ValueError("nonliteral_value")
                for line_id, left, right in occupied:
                    if line_id == entry.line_id and max(left, start) < min(right, end):
                        raise ValueError("cross_role_span")
                occupied.append((entry.line_id, start, end))
            elif (value is not None or entry.span is not None or entry.line_id is not None
                  or entry.abstention_reason is None):
                raise ValueError("invalid_abstention")
            if entry.alignment == "unannotated" or entry.abstention_reason == "unannotated":
                if self.eligibility.included or entry.alignment != "unannotated" or entry.abstention_reason != "unannotated":
                    raise ValueError("unknown_annotation")
        for index, item in enumerate(self.target.items):
            used = {entry.line_id for pointer, entry in evidence.items()
                    if pointer.startswith(f"/items/{index}/") and entry.line_id is not None}
            if item.line_ids != [line_id for line_id in lines if line_id in used]:
                raise ValueError("item_lines")
        return self


def content_hash(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=True,
                          allow_nan=False, separators=(",", ":")).encode()).hexdigest()


def validate_example(value):
    try:
        example = LabExample.model_validate(value, strict=True)
        return example
    except (ValidationError, ValueError, TypeError):
        raise LabError("invalid_example", 4) from None


def make_example(content):
    """Assign a content ID; do not infer or normalize any target fields."""
    if "example_id" in content:
        raise LabError("example_identity_already_set", 4)
    try:
        return validate_example({**content, "example_id": content_hash(content)})
    except (ValueError, TypeError, RecursionError):
        raise LabError("invalid_example", 4) from None
