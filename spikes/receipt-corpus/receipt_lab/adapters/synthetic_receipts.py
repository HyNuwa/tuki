"""Keep generator fields canonical; rendered boxes/text are not recorded OCR."""

from receipt_lab.adapters import AnnotationField, ITEM_ROLES, SourceMapping, canonical_field, parse_annotation
from receipt_lab.workspace import LabError


SOURCE_ID = "synthetic-receipts-ocr"
REVISION = "ed46e02b9b1136f6b54847c1d4bce9e94d11e55c"
SPLITS = ("train", "eval")
KEYS = {"descripcion": "name", "cantidad_raw": "qty", "precio_unitario_raw": "unit_price", "importe_raw": "total"}


def adapt(record, split):
    if split not in SPLITS or not isinstance(record, dict):
        raise LabError("invalid_source_record", 4)
    annotation = parse_annotation(record.get("fields"))
    if not isinstance(annotation, dict) or not isinstance(annotation.get("lines"), list):
        raise LabError("invalid_source_record", 4)
    fields, blockers = [], set()
    expected_policy = "train" if split == "train" else "heldout-font+vocab+merchants"
    if record.get("split_policy") != expected_policy:
        blockers.add("split_policy_unverified")
    for index, line in enumerate(annotation["lines"]):
        if not isinstance(line, dict):
            raise LabError("invalid_source_record", 4)
        if set(line) - {"name", "qty", "unit_price", "total", "tax_rate", "source_title"}:
            blockers.add("unsupported_item_structure")
        for key, role in ITEM_ROLES.items():
            upstream = KEYS[key]
            fields.append(canonical_field(f"/items/{index}/{key}", role, line, upstream, f"/lines/{index}/{upstream}"))
    fields.append(canonical_field("/total_raw", "total", annotation, "total", "/total"))
    fields.append(AnnotationField("/descuentos_raw", "general_discount"))
    if not annotation["lines"]:
        blockers.add("no_item_annotations")
    return SourceMapping(SOURCE_ID, split, REVISION, "/fields", tuple(fields), tuple(sorted(blockers)))
