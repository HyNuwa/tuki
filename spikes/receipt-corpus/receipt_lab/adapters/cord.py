"""Map documented CORD valid_line categories, not gt_parse guesses or OCR."""

from receipt_lab.adapters import AnnotationField, ITEM_ROLES, JsonNumber, SourceMapping, parse_annotation
from receipt_lab.workspace import LabError


SOURCE_ID = "cord-v2"
REVISION = "7f0115a4b758a71d6473b8d085751692da2fef98"
SPLITS = ("train", "validation", "test")
CATEGORIES = {"menu.nm": "descripcion", "menu.cnt": "cantidad_raw",
              "menu.unitprice": "precio_unitario_raw", "menu.price": "importe_raw"}
RECEIPT = {"subtotal.discount_price": ("descuentos_raw", "general_discount"),
           "total.total_price": ("total_raw", "total")}


def adapt(record, split):
    if split not in SPLITS or not isinstance(record, dict):
        raise LabError("invalid_source_record", 4)
    annotation = parse_annotation(record.get("ground_truth"))
    if not isinstance(annotation, dict) or not isinstance(annotation.get("valid_line"), list):
        raise LabError("invalid_source_record", 4)
    groups, receipt, blockers = {}, {}, set()
    for index, line in enumerate(annotation["valid_line"]):
        if not isinstance(line, dict) or type(line.get("category")) is not str:
            raise LabError("invalid_source_record", 4)
        category = line["category"]
        if category.startswith("menu.") and "sub_group_id" in line:
            blockers.add("unverified_subgroup_structure")
        if category not in CATEGORIES and category not in RECEIPT:
            if category.startswith("menu."):
                blockers.add("unsupported_item_structure")
            continue
        words = line.get("words")
        if not isinstance(words, list) or any(not isinstance(w, dict) or type(w.get("text")) is not str for w in words):
            raise LabError("invalid_source_record", 4)
        tokens = tuple(word["text"] for word in words)
        origins = tuple(f"/valid_line/{index}/words/{j}/text" for j in range(len(words)))
        if category in RECEIPT:
            key, role = RECEIPT[category]
            receipt.setdefault(key, []).append((tokens, origins))
        else:
            group = line.get("group_id")
            if not isinstance(group, (str, JsonNumber)) or not group:
                blockers.add("missing_group_id")
                identity = ("unassigned", index)
            else:
                identity = (type(group).__name__, str(group))
            groups.setdefault(identity, {}).setdefault(CATEGORIES[category], []).append((tokens, origins))

    def field(pointer, role, candidates):
        if len(candidates) > 1:
            blockers.add("ambiguous_annotation_role")
        tokens = tuple(token for values, _ in candidates for token in values)
        origins = tuple(origin for _, pointers in candidates for origin in pointers)
        state = "ambiguous_role" if len(candidates) > 1 else "annotated_observed" if any(t.strip() for t in tokens) else "unannotated"
        return AnnotationField(pointer, role, state, origins, tokens)

    fields = []
    for index, values in enumerate(groups.values()):
        for key, role in ITEM_ROLES.items():
            fields.append(field(f"/items/{index}/{key}", role, values.get(key, [])))
    for key, role in RECEIPT.values():
        fields.append(field(f"/{key}", role, receipt.get(key, [])))
    if not groups:
        blockers.add("no_item_annotations")
    return SourceMapping(SOURCE_ID, split, REVISION, "/ground_truth", tuple(fields), tuple(sorted(blockers)))
