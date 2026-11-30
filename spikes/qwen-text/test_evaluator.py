"""Deterministic controls for the experiment's scoring, not model accuracy."""
import unittest
import tempfile
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import run as harness

from run import CASES, Receipt, evaluate, numeric_equal


def generic():
    return Receipt.model_validate({
        "items": [{"descripcion": "YERBA MATE SUAVE", "cantidad": "1", "unidad_compra": "unidad",
                   "precio_unitario": "3850.00", "importe": "3850.00", "line_ids": ["L1"],
                   "enriquecimiento": {"producto_generico": "Yerba mate", "categoria": None,
                                       "marca": None, "medida": None, "unidad": None}}],
        "descuentos": None, "total": "3850.00"})


@contextmanager
def local_run(folder, schema=False, fail_first=False):
    model = folder / "model.gguf"
    model.write_bytes(b"synthetic")
    process, opener, client, sock = (MagicMock() for _ in range(4))
    process.pid, process.poll.return_value = 1, None
    opener.open.return_value.__enter__.return_value.status = 200
    sock.__enter__.return_value.getsockname.return_value = ("127.0.0.1", 1)
    completion = SimpleNamespace(choices=[SimpleNamespace(finish_reason="stop")], usage=None)
    first = RuntimeError("synthetic fixture failure") if fail_first else (generic(), completion)
    client.chat.completions.create_with_completion.side_effect = [first, (generic(), completion)]
    args = SimpleNamespace(output=folder, model=model, server=Path("unused"), schema_in_prompt=schema)
    with patch("run.CASES", [CASES[0], CASES[0]]), patch("run.socket.socket", return_value=sock), \
         patch("run.subprocess.Popen", return_value=process), patch("run.threading.Thread"), \
         patch("run.urllib.request.build_opener", return_value=opener), patch("run.OpenAI"), \
         patch("run.httpx2.Client"), patch("run.instructor.from_openai", return_value=client), patch("builtins.print"):
        yield args, client
    process.terminate.assert_called_once()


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

    def test_comma_format_is_separate_from_wrong_value(self):
        comma, wrong = generic(), generic()
        comma.total, wrong.total = "3850,00", "1.00"
        formatted, incorrect = evaluate(CASES[0], comma), evaluate(CASES[0], wrong)
        self.assertNotEqual(formatted, incorrect)
        self.assertEqual(formatted["failures"], ["total"])
        self.assertEqual(formatted["format_failures"], ["total"])
        self.assertEqual(formatted["numeric_failures"], [])
        self.assertEqual(incorrect["format_failures"], [])
        self.assertEqual(incorrect["numeric_failures"], ["total"])
        self.assertFalse(formatted["passed"])

    def test_wrong_comma_value_reports_both_axes(self):
        value = generic()
        value.total = "1,00"
        result = evaluate(CASES[0], value)
        self.assertEqual(result["format_failures"], ["total"])
        self.assertEqual(result["numeric_failures"], ["total"])

    def test_checkpoint_write_failure_preserves_previous_results(self):
        for fail_first in (False, True):
            with self.subTest(fail_first=fail_first), tempfile.TemporaryDirectory(prefix="tuki-qwen-checkpoint-") as tmp:
                folder = Path(tmp)
                self.assertEqual(folder.resolve().parent, Path(tempfile.gettempdir()).resolve())
                checkpoint, state, original_open = folder / "results.json", {"writes": 0}, Path.open

                @contextmanager
                def failing_stream(path, mode, args, kwargs):
                    with original_open(path, mode, *args, **kwargs) as stream:
                        writer = MagicMock()
                        def fail(text):
                            stream.write(text[:1])
                            stream.flush()
                            raise OSError("simulated disk full")
                        writer.write.side_effect = fail
                        yield writer

                def interrupted_open(path, mode="r", *args, **kwargs):
                    if mode == "w" and path.parent == folder:
                        state["writes"] += 1
                        if state["writes"] == 2:
                            state["previous"] = checkpoint.read_bytes()
                            return failing_stream(path, mode, args, kwargs)
                    return original_open(path, mode, *args, **kwargs)

                with local_run(folder, fail_first=fail_first) as (args, _), patch.object(Path, "open", interrupted_open):
                    with self.assertRaises(OSError):
                        harness.run(args)
                self.assertEqual(checkpoint.read_bytes(), state["previous"])
                saved = harness.json.loads(checkpoint.read_text(encoding="utf-8"))
                self.assertEqual(len(saved), 1)
                self.assertIs(saved[0]["schema_valid"], not fail_first)
                if fail_first:
                    self.assertEqual(saved[0]["error_type"], "RuntimeError")
                    self.assertEqual(saved[0]["error"], "synthetic fixture failure")
                self.assertEqual(list(folder.glob(".*.tmp")), [])

    def test_successful_runs_preserve_both_prompt_modes(self):
        for schema in (False, True):
            with self.subTest(schema=schema), tempfile.TemporaryDirectory(prefix="tuki-qwen-checkpoint-") as tmp:
                folder = Path(tmp)
                self.assertEqual(folder.resolve().parent, Path(tempfile.gettempdir()).resolve())
                with local_run(folder, schema) as (args, client):
                    self.assertEqual(harness.run(args), 0)
                    messages = client.chat.completions.create_with_completion.call_args.kwargs["messages"]
                    self.assertEqual("Output JSON Schema:" in messages[0]["content"], schema)
                self.assertEqual(len(harness.json.loads((folder / "results.json").read_text(encoding="utf-8"))), 2)
                self.assertEqual(harness.json.loads((folder / "metadata.json").read_text(encoding="utf-8"))["schema_in_prompt"], schema)

    def test_extra_fields_rejected(self):
        data = generic().model_dump()
        data["unexpected"] = True
        with self.assertRaises(ValueError):
            Receipt.model_validate(data)


if __name__ == "__main__":
    unittest.main()
