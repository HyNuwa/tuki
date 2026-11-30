import copy
import hashlib
import json
import unittest


def fictional_example():
    lines = [{"line_id": "L1", "text": "LCHE 1L 0,00"}]
    return {
        "schema_version": "lab-example.v1", "source_id": "fictional",
        "source_revision": "fixture-v1", "source_kind": "synthetic",
        "task": "extraction", "coverage": "complete", "locale": "es-AR",
        "group_id": "purchase-1", "template_family": "fictional-v1", "split": "unassigned",
        "input": {"ocr_lines": lines},
        "target": {"items": [{"descripcion": "LCHE 1L", "cantidad_raw": None,
                              "precio_unitario_raw": None, "importe_raw": "0,00", "line_ids": ["L1"]}],
                   "descuentos_raw": None, "total_raw": None},
        "evidence": [
            {"pointer": "/items/0/descripcion", "line_id": "L1", "span": [0, 7],
             "role": "product", "alignment": "supported", "abstention_reason": None},
            {"pointer": "/items/0/cantidad_raw", "line_id": None, "span": None,
             "role": "purchase_quantity", "alignment": "abstained", "abstention_reason": "missing"},
            {"pointer": "/items/0/precio_unitario_raw", "line_id": None, "span": None,
             "role": "unit_price", "alignment": "abstained", "abstention_reason": "missing"},
            {"pointer": "/items/0/importe_raw", "line_id": "L1", "span": [8, 12],
             "role": "item_amount", "alignment": "supported", "abstention_reason": None},
            {"pointer": "/descuentos_raw", "line_id": None, "span": None,
             "role": "general_discount", "alignment": "abstained", "abstention_reason": "missing"},
            {"pointer": "/total_raw", "line_id": None, "span": None,
             "role": "total", "alignment": "abstained", "abstention_reason": "missing"}],
        "label_origin": "synthetic_truth", "eligibility": {"included": True, "reason": "fixture_checked"},
        "privacy_profile": {"status": "reviewed_synthetic", "profile_id": "fixture-v1"},
        "lineage": {"ocr_sha256": hashlib.sha256(json.dumps(lines, sort_keys=True,
                    ensure_ascii=True, separators=(",", ":")).encode()).hexdigest()},
    }


class Records(unittest.TestCase):
    def test_nonfinite_imported_quantity_returns_safe_error_without_changing_record(self):
        from receipt_lab.records import make_example
        from receipt_lab.workspace import LabError
        value = fictional_example()
        value["target"]["items"][0]["cantidad_raw"] = float("nan")
        before = json.dumps(value, sort_keys=True)
        with self.assertRaises(LabError) as error:
            make_example(value)
        self.assertEqual(error.exception.code, "invalid_example")
        self.assertEqual(error.exception.exit_code, 4)
        self.assertEqual(json.dumps(value, sort_keys=True), before)

    def test_unannotated_null_is_not_eligible_but_can_be_retained_unscored(self):
        from receipt_lab.records import make_example
        from receipt_lab.workspace import LabError
        source = fictional_example()
        source["evidence"][1].update(alignment="unannotated", abstention_reason="unannotated")
        with self.assertRaises(LabError):
            make_example(source)
        source["eligibility"] = {"included": False, "reason": "missing_annotation"}
        self.assertFalse(make_example(source).eligibility.included)

    def test_role_span_and_privacy_violations_are_rejected_without_inference(self):
        from receipt_lab.records import make_example
        from receipt_lab.workspace import LabError
        mutations = {
            "expanded_description": lambda x: x["target"]["items"][0].update(descripcion="LECHE 1L"),
            "default_quantity": lambda x: x["target"]["items"][0].update(cantidad_raw="1"),
            "wrong_role": lambda x: x["evidence"][3].update(role="total"),
            "wrong_span": lambda x: x["evidence"][3].update(span=[7, 12]),
            "unknown_line": lambda x: x["target"]["items"][0].update(line_ids=["L2"]),
            "duplicate_line": lambda x: x["input"]["ocr_lines"].append(x["input"]["ocr_lines"][0].copy()),
            "hidden_title": lambda x: x["input"].update(source_title="Unobserved product"),
            "extra_brand": lambda x: x["target"]["items"][0].update(marca="Invented"),
            "string_quantity_type": lambda x: x["target"]["items"][0].update(cantidad_raw=1),
            "unreviewed": lambda x: x["privacy_profile"].update(status="unreviewed"),
            "assistant_gold": lambda x: x.update(label_origin="assistant_proposal"),
            "changed_ocr_hash": lambda x: x["lineage"].update(ocr_sha256="0" * 64),
            "empty_items": lambda x: x["target"].update(items=[]),
        }
        for name, mutate in mutations.items():
            with self.subTest(name=name):
                value = fictional_example()
                mutate(value)
                with self.assertRaises(LabError) as error:
                    make_example(value)
                self.assertEqual(str(error.exception), "invalid_example")

    def test_package_text_cannot_supply_purchased_quantity(self):
        from receipt_lab.records import make_example
        from receipt_lab.workspace import LabError
        value = fictional_example()
        value["target"]["items"][0]["cantidad_raw"] = "1"
        value["evidence"][1].update(line_id="L1", span=[5, 6], alignment="supported", abstention_reason=None)
        with self.assertRaises(LabError):
            make_example(value)

    def test_payment_control_has_null_target_and_never_fabricates_an_item(self):
        from receipt_lab.records import make_example
        from receipt_lab.workspace import LabError
        source = fictional_example()
        source.update(task="document_kind", target=None, evidence=[])
        self.assertIsNone(make_example(source).target)
        source["target"] = fictional_example()["target"]
        with self.assertRaises(LabError):
            make_example(source)

    def test_literal_target_zero_null_and_stable_identity_are_preserved(self):
        from receipt_lab.records import make_example, validate_example
        source = fictional_example()
        first = make_example(source)
        second = make_example(copy.deepcopy(source))
        self.assertEqual(first.example_id, second.example_id)
        self.assertEqual(first.target.items[0].descripcion, "LCHE 1L")
        self.assertIsNone(first.target.items[0].cantidad_raw)
        self.assertEqual(first.target.items[0].importe_raw, "0,00")
        self.assertEqual(validate_example(first.model_dump()).model_dump(), first.model_dump())


if __name__ == "__main__":
    unittest.main()
