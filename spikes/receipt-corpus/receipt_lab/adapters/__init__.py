"""Source annotations only: these objects are never literal training targets."""

from dataclasses import dataclass
import json

from receipt_lab.workspace import LabError


ITEM_ROLES = {"descripcion": "product", "cantidad_raw": "purchase_quantity",
              "precio_unitario_raw": "unit_price", "importe_raw": "item_amount"}
STATES = ("annotated_observed", "known_absent", "unreadable", "unannotated", "ambiguous_role")


class JsonNumber(str):
    """Keep a canonical JSON number's lexeme without float rounding or OCR claims."""


def parse_annotation(text):
    from receipt_lab.sources import unique_object

    def reject_constant(value):
        raise ValueError("nonfinite_number")

    if type(text) is not str:
        raise LabError("invalid_source_record", 4)
    try:
        return json.loads(text, object_pairs_hook=unique_object, parse_int=JsonNumber,
                          parse_float=JsonNumber, parse_constant=reject_constant)
    except (ValueError, UnicodeError, RecursionError):
        raise LabError("invalid_source_record", 4) from None


@dataclass(frozen=True)
class AnnotationField:
    pointer: str
    role: str
    state: str = "unannotated"
    source_pointers: tuple[str, ...] = ()
    observed_tokens: tuple[str, ...] = ()
    canonical_value: dict | None = None


@dataclass(frozen=True)
class SourceMapping:
    source_id: str
    split: str
    schema_revision: str
    annotation_container: str
    fields: tuple[AnnotationField, ...]
    blockers: tuple[str, ...] = ()


def canonical_field(pointer, role, source, key, origin):
    if key not in source:
        return AnnotationField(pointer, role)
    value = source[key]
    if isinstance(value, JsonNumber):
        candidate = {"type": "json_number", "value": str(value)}
    elif type(value) is str:
        candidate = {"type": "string", "value": value}
    elif value is None:
        candidate = None
    else:
        raise LabError("invalid_source_record", 4)
    return AnnotationField(pointer, role, source_pointers=(origin,), canonical_value=candidate)
