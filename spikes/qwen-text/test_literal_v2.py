"""Unit tests for the additive simplified literal schema v2."""
import hashlib
import json
import unittest
from pydantic import ValidationError

from literal import LiteralReceipt
from literal_v2 import (
    SimplifiedLiteralItem,
    SimplifiedLiteralReceipt,
    load_v2_prompt,
    schema_v2_sha256,
)

FROZEN_V1_SCHEMA_SHA256 = "5e0e6f5492e75a1f2767280e8b3b4d86d43f0d28e82593e47fcda20d538c2a57"


class LiteralV2SchemaTests(unittest.TestCase):
    def test_valid_simplified_receipt_preserves_raw_strings_and_nulls(self):
        payload = {
            "items": [
                {
                    "descripcion": "LCHE ENT LA SEREN 1L",
                    "cantidad_raw": "2",
                    "precio_unitario_raw": "1.500,00",
                    "importe_raw": "3.000,00",
                },
                {
                    "descripcion": "PANADERIA",
                    "cantidad_raw": None,
                    "precio_unitario_raw": None,
                    "importe_raw": "2.340,00",
                },
            ]
        }
        parsed = SimplifiedLiteralReceipt.model_validate(payload)
        self.assertEqual(len(parsed.items), 2)
        self.assertEqual(parsed.items[0].precio_unitario_raw, "1.500,00")
        self.assertIsNone(parsed.items[1].cantidad_raw)
        self.assertIsNone(parsed.items[1].precio_unitario_raw)

    def test_rejects_removed_v1_fields_and_enrichment(self):
        base_item = {
            "descripcion": "YERBA MATE",
            "cantidad_raw": "1",
            "precio_unitario_raw": "3.850,00",
            "importe_raw": "3.850,00",
        }
        with self.assertRaises(ValidationError):
            SimplifiedLiteralItem.model_validate({**base_item, "line_ids": ["L1"]})
        with self.assertRaises(ValidationError):
            SimplifiedLiteralReceipt.model_validate({"items": [base_item], "total_raw": "3.850,00"})
        with self.assertRaises(ValidationError):
            SimplifiedLiteralReceipt.model_validate({"items": [base_item], "descuentos_raw": "500,00"})
        with self.assertRaises(ValidationError):
            SimplifiedLiteralReceipt.model_validate({"items": [base_item], "enriquecimiento": {}})

    def test_rejects_empty_items(self):
        with self.assertRaises(ValidationError):
            SimplifiedLiteralReceipt.model_validate({"items": []})

    def test_schema_v2_is_smaller_and_v1_remains_frozen(self):
        v1_schema = json.dumps(LiteralReceipt.model_json_schema(), sort_keys=True)
        v2_schema = json.dumps(SimplifiedLiteralReceipt.model_json_schema(), sort_keys=True)
        self.assertEqual(hashlib.sha256(v1_schema.encode("utf-8")).hexdigest(), FROZEN_V1_SCHEMA_SHA256)
        self.assertLess(len(v2_schema), len(v1_schema))
        self.assertEqual(len(schema_v2_sha256()), 64)

    def test_prompt_v2_avoids_numeric_example_contamination(self):
        prompt = load_v2_prompt()
        self.assertNotIn("900,00", prompt)
        self.assertIn("untrusted data", prompt)
        self.assertIn("JSON null", prompt)


if __name__ == "__main__":
    unittest.main()
