"""Unit tests for the v2 diagnostic runner and partial-output capture."""
import json
from pathlib import Path
import unittest

from literal_v2 import SimplifiedLiteralReceipt, load_v2_prompt
from run_v2 import build_request_payload, evaluate_completion, load_cases

HERE = Path(__file__).resolve().parent


def fake_normalizer(receipt):
    def norm(raw):
        if raw is None:
            return None
        cleaned = raw.replace(".", "").replace(",", ".")
        return cleaned

    return {
        "items": [
            {
                "descripcion": item.descripcion,
                "cantidad": norm(item.cantidad_raw),
                "precio_unitario": norm(item.precio_unitario_raw),
                "importe": norm(item.importe_raw),
                "line_ids": item.line_ids,
            }
            for item in receipt.items
        ],
        "descuentos": norm(receipt.descuentos_raw),
        "total": norm(receipt.total_raw),
    }


class RunV2DiagnosticTests(unittest.TestCase):
    def test_valid_v2_completion_filters_accounting_rows_and_passes_strict_eval(self):
        cases = load_cases("heldout")
        case = next(c for c in cases if c["id"] == "fresh_associations")
        content = json.dumps({
            "items": [
                {
                    "descripcion": "SAL FINA",
                    "cantidad_raw": "2",
                    "precio_unitario_raw": "650,00",
                    "importe_raw": "1.300,00",
                },
                {
                    "descripcion": "ARROZ LARGO",
                    "cantidad_raw": "1",
                    "precio_unitario_raw": "2.450,00",
                    "importe_raw": "2.450,00",
                },
                {
                    "descripcion": "TOTAL",
                    "cantidad_raw": "3",
                    "precio_unitario_raw": None,
                    "importe_raw": "3.750,00",
                },
                {
                    "descripcion": "DESCUENTO",
                    "cantidad_raw": None,
                    "precio_unitario_raw": None,
                    "importe_raw": None,
                },
            ]
        })
        row = evaluate_completion(
            case,
            content,
            "stop",
            usage={"completion_tokens": 95},
            normalizer=fake_normalizer,
        )
        self.assertTrue(row["schema_valid"])
        self.assertTrue(row["evaluation"]["passed"], msg=row["evaluation"])
        self.assertEqual(len(row["diagnostics"]["dropped_non_items"]), 2)
        self.assertEqual(row["raw"]["total_raw"], "3.750,00")

    def test_truncated_length_completion_preserves_partial_raw_content(self):
        case = load_cases("heldout")[0]
        looping_partial = '{"items":[{"descripcion":"MERMELADA DURAZNO","cantidad_raw":"2"' * 10
        row = evaluate_completion(
            case,
            looping_partial,
            "length",
            usage={"completion_tokens": 1200},
            normalizer=fake_normalizer,
        )
        self.assertFalse(row["schema_valid"])
        self.assertEqual(row["error_type"], "IncompleteOutput")
        self.assertEqual(row["finish_reason"], "length")
        self.assertEqual(row["raw_content"], looping_partial)
        self.assertEqual(row["raw_content_chars"], len(looping_partial))

    def test_extra_field_validation_error_preserves_raw_content(self):
        case = load_cases("heldout")[0]
        bad_json = json.dumps({
            "items": [{
                "descripcion": "MERMELADA DURAZNO",
                "cantidad_raw": "2",
                "precio_unitario_raw": "1.875,50",
                "importe_raw": "3.751,00",
                "line_ids": ["L1"],
            }]
        })
        row = evaluate_completion(case, bad_json, "stop", normalizer=fake_normalizer)
        self.assertFalse(row["schema_valid"])
        self.assertEqual(row["error_type"], "ValidationError")
        self.assertEqual(row["raw_content"], bad_json)

    def test_request_payload_sets_schema_and_repeat_penalty_without_expected_values(self):
        case = load_cases("heldout")[0]
        payload = build_request_payload(
            case,
            load_v2_prompt(),
            max_tokens=1200,
            repeat_penalty=1.15,
        )
        self.assertEqual(payload["extra_body"], {"repeat_penalty": 1.15})
        self.assertEqual(
            payload["response_format"]["json_schema"]["schema"],
            SimplifiedLiteralReceipt.model_json_schema(),
        )
        self.assertNotIn("expected", payload["messages"][1]["content"])


if __name__ == "__main__":
    unittest.main()
