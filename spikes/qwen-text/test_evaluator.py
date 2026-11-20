"""Deterministic controls for the experiment's scoring, not model accuracy."""
import unittest

from run import CASES, Receipt, evaluate, numeric_equal


def generic():
    return Receipt.model_validate({
        "items": [{"descripcion": "YERBA MATE SUAVE", "cantidad": "1", "unidad_compra": "unidad",
                   "precio_unitario": "3850.00", "importe": "3850.00", "line_ids": ["L1"],
                   "enriquecimiento": {"producto_generico": "Yerba mate", "categoria": None,
                                       "marca": None, "medida": None, "unidad": None}}],
        "descuentos": None, "total": "3850.00"})


class EvaluatorTests(unittest.TestCase):
    def test_correct_generic_passes(self):
        self.assertTrue(evaluate(CASES[0], generic())["passed"])

    def test_missing_brand_requires_null_not_empty_string(self):
        value = generic()
        value.items[0].enriquecimiento.marca = ""
        self.assertFalse(evaluate(CASES[0], value)["passed"])

    def test_invented_brand_fails(self):
        value = generic()
        value.items[0].enriquecimiento.marca = "PLAYADITO"
        self.assertIn("item0.brand", evaluate(CASES[0], value)["failures"])

    def test_altered_amount_fails(self):
        value = generic()
        value.items[0].importe = "1.00"
        self.assertIn("item0.amount", evaluate(CASES[0], value)["failures"])

    def test_wrong_source_line_fails(self):
        value = generic()
        value.items[0].line_ids = ["L2"]
        self.assertIn("item0.line_association", evaluate(CASES[0], value)["failures"])

    def test_extra_item_fails(self):
        value = generic()
        value.items.append(value.items[0].model_copy(deep=True))
        self.assertIn("item_count", evaluate(CASES[0], value)["failures"])

    def test_decimal_semantics_and_unknowns(self):
        self.assertTrue(numeric_equal("0.750", "0.75"))
        for actual, expected in [("NaN", "0"), ("Infinity", "1"), ("0", None), (None, "0"), ("1,00", "1")]:
            self.assertFalse(numeric_equal(actual, expected))

    def test_extra_fields_rejected(self):
        data = generic().model_dump()
        data["unexpected"] = True
        with self.assertRaises(ValueError):
            Receipt.model_validate(data)


if __name__ == "__main__":
    unittest.main()
