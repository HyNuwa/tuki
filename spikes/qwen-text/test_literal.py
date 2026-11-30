"""Deterministic controls for literal evidence and the existing money normalizer."""
import unittest

from literal import CASES, LiteralReceipt, evaluate, normalize_batch, normalize_receipt, supported_literal


class LiteralTests(unittest.TestCase):
    def test_description_number_cannot_substitute_for_printed_quantity(self):
        case = {"id": "quantity_not_package_number",
                "lines": ["QUESO 0.75 KG ENVASE 0,750 x 1000,00 = 750,00", "TOTAL 750,00"],
                "expected": [["QUESO 0.75 KG ENVASE", "0.750", "1000.00", "750.00"]],
                "total": "750.00"}
        receipt = LiteralReceipt.model_validate({"items": [{"descripcion": "QUESO 0.75 KG ENVASE",
            "cantidad_raw": "0.75", "precio_unitario_raw": "1000,00", "importe_raw": "750,00",
            "line_ids": ["L1"]}], "descuentos_raw": None, "total_raw": "750,00"})
        original = receipt.model_dump_json()
        normalized = normalize_receipt(receipt)
        self.assertEqual(normalized["items"][0]["cantidad"], "0.75")
        result = evaluate(case, receipt, normalized)
        self.assertFalse(result["passed"])
        self.assertIn("item0.cantidad_raw.unsupported", result["failures"])
        self.assertEqual(receipt.model_dump_json(), original)
        receipt.items[0].cantidad_raw = "0,750"
        self.assertEqual(normalize_receipt(receipt), normalized)
        self.assertEqual(evaluate(case, receipt, normalized), {"passed": True, "failures": []})

    def test_zero_is_not_supported_by_digits_inside_a_price(self):
        self.assertFalse(supported_literal("0", "YERBA 3850,00"))

    def test_exact_printed_literals_and_real_zero_are_supported(self):
        self.assertTrue(supported_literal("3850,00", "YERBA 1 x 3850,00 = 3850,00"))
        self.assertTrue(supported_literal("0,00", "DESCUENTO 0,00"))
        self.assertFalse(supported_literal("3850.00", "YERBA 3850,00"))

    def test_null_is_not_an_empty_string_or_literal_null(self):
        self.assertTrue(supported_literal(None, "ILEGIBLE"))
        self.assertFalse(supported_literal("", "ILEGIBLE"))
        self.assertFalse(supported_literal("null", "ILEGIBLE"))

    def test_existing_domain_normalizers_preserve_values_and_unknowns(self):
        fields = [{"kind": "money", "raw": "$ 1.234,50"}, {"kind": "money", "raw": "1.23,45"},
                  {"kind": "quantity", "raw": "0,750"}, {"kind": "money", "raw": None},
                  {"kind": "money", "raw": "0,00"}]
        self.assertEqual(normalize_batch(fields), ["1234.50", None, "0.75", None, "0.00"])

    def test_normalization_keeps_raw_receipt_unchanged(self):
        receipt = LiteralReceipt.model_validate({"items": [{"descripcion": "YERBA MATE", "cantidad_raw": "2",
            "precio_unitario_raw": "1.234,50", "importe_raw": "2.469,00", "line_ids": ["L1"]}],
            "descuentos_raw": None, "total_raw": "2.469,00"})
        original = receipt.model_dump_json()
        normalized = normalize_receipt(receipt)
        self.assertEqual(normalized["items"][0]["precio_unitario"], "1234.50")
        self.assertEqual(normalized["items"][0]["importe"], "2469.00")
        self.assertEqual(normalized["total"], "2469.00")
        self.assertEqual(receipt.model_dump_json(), original)

    def test_enrichment_fields_are_not_accepted(self):
        data = {"items": [{"descripcion": "YERBA MATE", "cantidad_raw": "1", "precio_unitario_raw": None,
                           "importe_raw": None, "line_ids": ["L1"]}], "total_raw": None, "descuentos_raw": None}
        LiteralReceipt.model_validate(data)
        data["enriquecimiento"] = {"marca": "invented"}
        with self.assertRaises(ValueError):
            LiteralReceipt.model_validate(data)

    def test_complete_correct_fixture_passes(self):
        receipt = LiteralReceipt.model_validate({"items": [{"descripcion": "YERBA MATE SUAVE", "cantidad_raw": "1",
            "precio_unitario_raw": "3850,00", "importe_raw": "3850,00", "line_ids": ["L1"]}],
            "descuentos_raw": None, "total_raw": "3850,00"})
        self.assertTrue(evaluate(CASES[0], receipt, normalize_receipt(receipt))["passed"])

    def test_invented_zero_fails_even_if_normalization_succeeds(self):
        receipt = LiteralReceipt.model_validate({"items": [{"descripcion": "YERBA MATE", "cantidad_raw": "1",
            "precio_unitario_raw": "0", "importe_raw": "0", "line_ids": ["L1"]}],
            "descuentos_raw": None, "total_raw": "0"})
        result = evaluate(CASES[5], receipt, normalize_receipt(receipt))
        self.assertFalse(result["passed"])
        self.assertIn("item0.importe_raw.unsupported", result["failures"])
        self.assertIn("item0.importe_raw.must_be_null", result["failures"])


if __name__ == "__main__":
    unittest.main()
