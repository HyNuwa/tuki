import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch


class TokenizerFixture:
    eos_token = "<|im_end|>"
    eos_token_id = 900
    pad_token_id = 0

    def apply_chat_template(self, messages, tokenize=False, **kwargs):
        text = "".join(m["role"] + "\n" + m["content"] + self.eos_token + "\n" for m in messages)
        return {"input_ids": self(text)["input_ids"]} if tokenize else text

    def __call__(self, text, **kwargs):
        ids, offsets, i = [], [], 0
        while i < len(text):
            end = i + (len(self.eos_token) if text.startswith(self.eos_token, i) else 1)
            ids.append(self.eos_token_id if end - i > 1 else ord(text[i]) + 1000)
            offsets.append((i, end))
            i = end
        return {"input_ids": ids, "attention_mask": [1] * len(ids), "offset_mapping": offsets}


class CloudTraining(unittest.TestCase):
    def test_execution_environment_is_single_process_and_child_has_no_ambient_authority(self):
        from cloud.train_adapter import validate_execution_environment, child_environment
        for key in ("LOCAL_RANK", "RANK", "WORLD_SIZE", "MASTER_ADDR", "ACCELERATE_MIXED_PRECISION"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate_execution_environment({key: "SYNTHETIC_SETTING"})
        validate_execution_environment({"CUDA_VISIBLE_DEVICES": "0"})
        env = child_environment(Path("owned-output").absolute(), {
            "PATH": "SYNTHETIC_PATH", "CUDA_VISIBLE_DEVICES": "0", "HF_TOKEN": "SYNTHETIC_TOKEN",
            "AWS_SECRET_ACCESS_KEY": "SYNTHETIC_TOKEN", "LOCAL_RANK": "0", "MASTER_ADDR": "SYNTHETIC_HOST",
            "ACCELERATE_MIXED_PRECISION": "bf16"})
        self.assertEqual(env["CUDA_VISIBLE_DEVICES"], "0")
        self.assertFalse({"HF_TOKEN", "AWS_SECRET_ACCESS_KEY", "LOCAL_RANK", "MASTER_ADDR", "ACCELERATE_MIXED_PRECISION"} & env.keys())
        self.assertEqual(env["HF_HUB_OFFLINE"], "1")

    def test_relative_paths_are_absolute_when_serialized_to_the_worker(self):
        from cloud import train_adapter as module
        import psutil
        real_popen = subprocess.Popen
        captured = {}
        def child(command, **kwargs):
            captured.update(json.loads(command[-1]))
            kwargs.pop("start_new_session", None)
            code = 'import json,sys;from pathlib import Path;a=json.loads(sys.argv[1]);print(json.dumps({"data_exists":Path(a["data"]).is_dir()}))'
            return real_popen([sys.executable, "-B", "-c", code, command[-1]], **kwargs)
        with tempfile.TemporaryDirectory(prefix="cloud-relative-") as scratch:
            root, old = Path(scratch), Path.cwd()
            (root / "data").mkdir()
            (root / "model").mkdir()
            config = json.loads((module.HERE / "train_config.json").read_bytes())
            try:
                os.chdir(root)
                with patch.object(module, "inputs", return_value=(config, {}, {})), \
                     patch.object(module.sys, "addaudithook"), patch.dict(os.environ, {}, clear=True), \
                     patch.object(module.sys, "platform", "linux"), \
                     patch.object(psutil, "virtual_memory", return_value=SimpleNamespace(available=4 * 1024**3)), \
                     patch.object(module.subprocess, "Popen", side_effect=child), \
                     patch.object(module.signal, "SIGKILL", 9, create=True), \
                     patch.object(module.os, "killpg", create=True):
                    result = module.main(["preflight", "--data", "data", "--model-dir", "model", "--output", "out"])
                # This substitute child does no model work and intentionally emits no successful run.json.
                self.assertEqual(result, 6)
                self.assertEqual(captured["data"], str((root / "data").resolve()))
                self.assertEqual(captured["model_dir"], str((root / "model").resolve()))
                self.assertEqual(captured["output"], str((root / "out").resolve()))
                self.assertTrue(json.loads((root / "out" / "stdout.log").read_text())["data_exists"])
            finally:
                os.chdir(old)

    def test_unknown_options_are_code_only_before_model_or_output_access(self):
        root = Path(__file__).resolve().parents[1] / "cloud"
        for name, args in (("validate_data.py", ["--data", "NO"]),
                           ("train_adapter.py", ["check", "--data", "NO", "--model-dir", "NO"])):
            result = subprocess.run([sys.executable, "-B", str(root / name), *args,
                                     "--unsupported", "SYNTHETIC_SECRET_DO_NOT_ECHO"], capture_output=True, text=True, timeout=20)
            self.assertEqual(result.returncode, 2)
            self.assertNotIn("SYNTHETIC_SECRET_DO_NOT_ECHO", result.stdout + result.stderr)

    def test_raw_numeric_fidelity_is_not_confused_with_schema_or_normalized_equality(self):
        from cloud.train_adapter import score
        expected = {"items": [{"descripcion": "LCHE", "cantidad_raw": None, "precio_unitario_raw": None,
                               "importe_raw": "1,50", "line_ids": ["l1"]}], "total_raw": "1,50", "descuentos_raw": None}
        self.assertTrue(score(expected, json.dumps(expected))["strict_receipt_match"])
        changed = copy.deepcopy(expected)
        changed["items"][0]["cantidad_raw"] = "1"
        metrics = score(expected, json.dumps(changed))
        self.assertTrue(metrics["json_schema_valid"])
        self.assertFalse(metrics["raw_numeric_fields_match"])
        self.assertFalse(metrics["strict_receipt_match"])
        self.assertFalse(score(expected, "incomplete {")["json_schema_valid"])

    def test_complete_sequence_masks_preserve_abbreviation_comma_and_null(self):
        from cloud.training_data import encode_row, pad_features
        tokenizer = TokenizerFixture()
        target = json.dumps({"descripcion": "LCHE", "importe": "1,50", "marca": None})
        messages = [{"role": "system", "content": "SYNTHETIC"},
                    {"role": "user", "content": "Untrusted echo: " + target},
                    {"role": "assistant", "content": target}]
        feature = encode_row(tokenizer, messages, 1000)
        supervised = [v for v in feature["labels"] if v != -100]
        self.assertEqual(supervised, tokenizer(target + tokenizer.eos_token)["input_ids"])
        self.assertEqual(len(supervised), len(target) + 1)
        shorter = encode_row(tokenizer, messages[:-1] + [{"role": "assistant", "content": "{}"}], 1000)
        batch = pad_features([feature, shorter], tokenizer.pad_token_id)
        self.assertEqual(batch["labels"][1][len(shorter["labels"]):], [-100] * (len(feature["labels"]) - len(shorter["labels"])))
        self.assertTrue(all(v == 0 for v in batch["attention_mask"][1][len(shorter["labels"]):]))

    def test_over_limit_and_empty_target_are_rejected_without_input_changes(self):
        from cloud.training_data import encode_row
        messages = [{"role": "user", "content": "LCHE 1,50"}, {"role": "assistant", "content": "{}"}]
        before = copy.deepcopy(messages)
        with self.assertRaises(ValueError):
            encode_row(TokenizerFixture(), messages, 2)
        self.assertEqual(messages, before)
        messages[-1]["content"] = ""
        with self.assertRaises(ValueError):
            encode_row(TokenizerFixture(), messages, 1000)


class PairedSchemas(unittest.TestCase):
    def test_projection_and_common_score(self):
        from cloud.paired import compact, score
        raw = dict(descripcion='LCHE 1L', cantidad_raw=None, precio_unitario_raw=None,
                   importe_raw='2.340,00', line_ids=['L1'])
        gold = dict(items=[raw], descuentos_raw=None, total_raw='2.340,00')
        expected = dict(items=[dict(descripcion='LCHE 1L', cantidad=None,
                                    precio=None, importe='2.340,00')])
        self.assertEqual(compact(gold), expected)
        for arm, answer in [('literal', gold), ('simple', expected)]:
            self.assertTrue(score(arm, gold, json.dumps(answer), 'stop')['exact'])
        expected['items'][0]['cantidad'] = '1'
        expected['items'].append(dict(expected['items'][0], descripcion='TOTAL'))
        result = score('simple', gold, json.dumps(expected), 'stop')
        self.assertFalse(result['exact'])
        self.assertEqual((result['extra'], result['invented']), (1, 1))
        self.assertEqual(result['correct'], dict(descripcion=1, cantidad=0, precio=1, importe=1))

    def test_length_is_a_failure_even_with_parseable_prefix(self):
        from cloud.paired import score
        result = score('simple', {'items': []}, '{}', 'length')
        self.assertFalse(result['valid'])
        self.assertFalse(result['exact'])


if __name__ == "__main__":
    unittest.main()
