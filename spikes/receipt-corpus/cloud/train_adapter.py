"""Manual, offline cloud experiment. Only check is supported on Windows/CPU."""
import argparse
import hashlib
import importlib.metadata as metadata
import json
import math
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

sys.dont_write_bytecode = True

if __package__:
    from .validate_data import validate_data
    from .training_data import encode_row, pad_features, LengthError
    from .contract import LiteralReceipt
else:
    from validate_data import validate_data
    from training_data import encode_row, pad_features, LengthError
    from contract import LiteralReceipt

HERE = Path(__file__).resolve().parent


class Parser(argparse.ArgumentParser):
    def error(self, message):
        print(json.dumps({"error": "invalid_arguments"}), file=sys.stderr)
        raise SystemExit(2)


def validate_execution_environment(environment):
    distributed = {"LOCAL_RANK", "RANK", "WORLD_SIZE", "LOCAL_WORLD_SIZE", "MASTER_ADDR", "MASTER_PORT",
                   "GROUP_RANK", "ROLE_RANK", "NODE_RANK", "TORCHELASTIC_RUN_ID", "PMI_RANK", "PMI_SIZE",
                   "OMPI_COMM_WORLD_RANK", "OMPI_COMM_WORLD_SIZE", "MPI_LOCALRANKID", "MPI_LOCALNRANKS"}
    if any(key in distributed or key.startswith(("ACCELERATE_", "DEEPSPEED_")) for key in environment):
        raise ValueError("distributed_or_ambient_recipe_not_supported")


def child_environment(output, environment):
    allowed = {"PATH", "LD_LIBRARY_PATH", "CUDA_VISIBLE_DEVICES", "NVIDIA_VISIBLE_DEVICES",
               "NVIDIA_DRIVER_CAPABILITIES", "NVIDIA_REQUIRE_CUDA", "CUDA_DEVICE_ORDER", "LANG", "LC_ALL", "TZ"}
    clean = {key: value for key, value in environment.items() if key in allowed}
    cache = output / "cache"
    clean.update(PYTHONDONTWRITEBYTECODE="1", PYTHONNOUSERSITE="1", PYTHONUTF8="1", PYTHONIOENCODING="utf-8",
        HOME=str(cache / "home"), XDG_CACHE_HOME=str(cache), TMPDIR=str(cache / "tmp"),
        HF_HOME=str(cache / "hf"), TORCH_HOME=str(cache / "torch"), CUDA_CACHE_PATH=str(cache / "cuda"),
        TORCHINDUCTOR_CACHE_DIR=str(cache / "inductor"), TRITON_CACHE_DIR=str(cache / "triton"),
        HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1",
        HF_HUB_DISABLE_IMPLICIT_TOKEN="1", DO_NOT_TRACK="1", TOKENIZERS_PARALLELISM="false", WANDB_DISABLED="true",
        OMP_NUM_THREADS="2", MKL_NUM_THREADS="2", OPENBLAS_NUM_THREADS="2", NUMEXPR_NUM_THREADS="2")
    return clean


def normalize_paths(args):
    for name in ("data", "model_dir", "config", "output", "preflight", "adapter"):
        if args.get(name):
            raw = Path(args[name]).absolute()
            if any(p.is_symlink() or p.is_junction() for p in [raw, *raw.parents]):
                raise ValueError("linked_input_or_output")
            args[name] = str(raw.resolve())
    return args


def file_hash(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(1024**2), b""):
            h.update(chunk)
    return h.hexdigest()


def identity(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def write_new(path, value):
    with Path(path).open("x", encoding="utf-8") as f:
        json.dump(value, f, sort_keys=True, indent=2, allow_nan=False)
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())


def offline():
    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1",
                      HF_HUB_DISABLE_IMPLICIT_TOKEN="1", TOKENIZERS_PARALLELISM="false", WANDB_DISABLED="true")
    def deny(event, args):
        if event == "socket.connect":
            raise RuntimeError("network_disabled")
    sys.addaudithook(deny)


def inputs(args):
    config = json.loads(Path(args["config"]).read_bytes())
    default = json.loads((HERE / "train_config.json").read_bytes())
    if config != default:
        raise ValueError("new_configuration_requires_explicit_recipe")
    manifest, rows = validate_data(args["data"])
    model = Path(args["model_dir"])
    plan = json.loads((HERE / "model-files.json").read_bytes())
    if plan["model"] != manifest["model"] or model.is_symlink() or model.is_junction():
        raise ValueError("model_identity")
    for name, spec in plan["files"].items():
        p = model / name
        if p.is_symlink() or p.is_junction() or not p.is_file() or p.stat().st_size != spec["bytes"] or file_hash(p) != spec["sha256"]:
            raise ValueError("model_integrity")
    code = {name: file_hash(HERE / name) for name in ("train_adapter.py", "training_data.py", "contract.py", "validate_data.py", "model-files.json")}
    binding = {"data_manifest_sha256": file_hash(Path(args["data"]) / "manifest.json"),
               "config_sha256": identity(config), "model_plan_sha256": file_hash(HERE / "model-files.json"), "code": code}
    return config, rows, binding


def tokenize(args, config, rows):
    from transformers import AutoTokenizer
    tokenizer = AutoTokenizer.from_pretrained(args["model_dir"], local_files_only=True, trust_remote_code=False)
    features, lengths, excluded = {}, {}, []
    started = time.monotonic()
    for split, records in rows.items():
        features[split], lengths[split] = [], []
        for index, row in enumerate(records):
            if time.monotonic() - started > 300:
                raise RuntimeError("tokenization_time_budget")
            try:
                feature = encode_row(tokenizer, row["messages"], config["max_length"])
                features[split].append(feature)
                lengths[split].append(len(feature["input_ids"]))
            except LengthError as error:
                excluded.append({"split": split, "index": index, "tokens": error.tokens})
    report = {"counts": {s: len(v) for s, v in features.items()},
              "max_tokens": {s: max(v, default=0) for s, v in lengths.items()}, "over_limit": excluded,
              "mask_policy": "verified_full_render_offsets_json_and_eos.v1", "padding_labels": -100}
    if excluded:
        return tokenizer, features, {**report, "status": "over_limit_rejected"}
    return tokenizer, features, {**report, "status": "tokenization_valid"}


def parameter_hash(model, trainable):
    h = hashlib.sha256()
    for name, parameter in model.named_parameters():
        if parameter.requires_grad != trainable:
            continue
        h.update(name.encode())
        flat = parameter.detach().view(-1)
        for start in range(0, flat.numel(), 262144):
            h.update(flat[start:start + 262144].view(__import__("torch").uint8).cpu().numpy().tobytes())
    return h.hexdigest()


def score(expected, text):
    try:
        parsed = json.loads(text)
        actual = LiteralReceipt.model_validate(parsed).model_dump()
        valid = True
    except (ValueError, TypeError):
        actual, valid = {}, False
    return {"json_schema_valid": valid, "strict_receipt_match": actual == expected,
            "ordered_item_count_match": len(actual.get("items", [])) == len(expected["items"]),
            "raw_numeric_fields_match": valid and all(
                actual.get(key) == expected[key] for key in ("total_raw", "descuentos_raw")) and
                len(actual.get("items", [])) == len(expected["items"]) and all(
                    all(a.get(k) == e[k] for k in ("cantidad_raw", "precio_unitario_raw", "importe_raw"))
                    for a, e in zip(actual.get("items", []), expected["items"]))}


def worker(args):
    validate_execution_environment(os.environ)
    offline()
    output = Path(args["output"])
    os.environ.update(HF_HOME=str(output / "cache"), TORCHINDUCTOR_CACHE_DIR=str(output / "cache" / "torch"))
    config, rows, binding = inputs(args)
    import torch
    from transformers import Qwen3_5ForCausalLM, Qwen3_5TextConfig, Trainer, TrainingArguments
    from peft import LoraConfig, TaskType, get_peft_model, PeftModel
    torch.set_num_threads(2)
    torch.set_num_interop_threads(2)
    if sys.version_info[:2] != (3, 12) or not torch.cuda.is_available() or torch.cuda.device_count() != 1:
        raise RuntimeError("exactly_one_visible_cuda_device_required")
    versions = {name: metadata.version(name) for name in ("torch", "transformers", "peft", "accelerate", "pydantic", "psutil")}
    if versions["torch"].split("+")[0] != "2.10.0" or versions["transformers"] != "5.3.0" or versions["peft"] != "0.18.1":
        raise RuntimeError("unsupported_runtime_versions")
    tokenizer, features, audit = tokenize(args, config, rows)
    write_new(output / "length-audit.json", audit)
    if audit["status"] != "tokenization_valid":
        raise RuntimeError("over_limit_rejected")
    torch.manual_seed(config["seed"])
    text_config = Qwen3_5TextConfig.from_pretrained(args["model_dir"], local_files_only=True, trust_remote_code=False)
    model, loading = Qwen3_5ForCausalLM.from_pretrained(args["model_dir"], config=text_config, dtype=torch.float32,
        attn_implementation="eager", local_files_only=True, trust_remote_code=False, output_loading_info=True)
    missing = loading.get("missing_keys", [])
    unexpected = loading.get("unexpected_keys", [])
    tied = model.get_input_embeddings().weight is model.get_output_embeddings().weight
    if any(k != "lm_head.weight" or not tied for k in missing) or any(not k.startswith(("model.visual.", "mtp.")) for k in unexpected):
        raise RuntimeError("unexplained_language_weights")
    model.config.use_cache = False
    model.to("cuda")
    if args["mode"] in {"preflight", "train"}:
        model = get_peft_model(model, LoraConfig(task_type=TaskType.CAUSAL_LM, target_modules="all-linear",
            r=8, lora_alpha=16, lora_dropout=0.0, bias="none"))
        adapted = [name for name, p in model.named_parameters() if p.requires_grad]
        if not adapted or any("lora_" not in name or "visual" in name or "mtp" in name for name in adapted):
            raise RuntimeError("unsupported_adapter_targets")
    elif args.get("adapter"):
        adapter = Path(args["adapter"])
        saved = json.loads((adapter / "adapter-manifest.json").read_bytes())
        if saved["binding"] != binding:
            raise RuntimeError("adapter_lineage_changed")
        for name, value in saved["files"].items():
            if Path(name).name != name or file_hash(adapter / name) != value:
                raise RuntimeError("adapter_integrity")
        model = PeftModel.from_pretrained(model, str(adapter), local_files_only=True, is_trainable=False)
    pad_id = tokenizer.pad_token_id if tokenizer.pad_token_id is not None else tokenizer.eos_token_id
    def collate(batch):
        return {k: torch.tensor(v, dtype=torch.long) for k, v in pad_features(batch, pad_id).items()}
    def generate(messages):
        data = tokenizer.apply_chat_template(messages, tokenize=True, add_generation_prompt=True,
                                              enable_thinking=False, return_tensors="pt")
        data = {k: v.to("cuda") for k, v in data.items()}
        with torch.no_grad():
            result = model.generate(**data, do_sample=False, max_new_tokens=config["max_new_tokens"], pad_token_id=pad_id)
        return tokenizer.decode(result[0, data["input_ids"].shape[1]:], skip_special_tokens=True)
    report = {"binding": binding, "versions": versions, "gpu": torch.cuda.get_device_name(0),
              "loading": loading, "intentional_omissions": {"vision": 153, "mtp": 15}, "mode": args["mode"],
              "production_promotion": False, "gpu_integration": "observed_by_this_user_run"}
    if args["mode"] in {"preflight", "train"}:
        base_before, adapter_before = parameter_hash(model, False), parameter_hash(model, True)
        if args["mode"] == "preflight":
            model.train()
            batch = {k: v.to("cuda") for k, v in collate([features["train"][0]]).items()}
            optimizer = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad], lr=config["learning_rate"])
            loss = model(**batch).loss
            if not torch.isfinite(loss):
                raise RuntimeError("nonfinite_loss")
            loss.backward()
            if any(p.grad is not None and not torch.isfinite(p.grad).all() for p in model.parameters() if p.requires_grad):
                raise RuntimeError("nonfinite_gradient")
            optimizer.step()
            optimizer.zero_grad(set_to_none=True)
            report.update(loss=loss.item(), optimizer_updates=1, status="preflight_complete")
        else:
            updates = min(config["max_steps"], math.ceil(len(features["train"]) / config["gradient_accumulation"]))
            training_args = TrainingArguments(output_dir=str(output / "checkpoints"), per_device_train_batch_size=1,
                gradient_accumulation_steps=config["gradient_accumulation"], max_steps=updates, num_train_epochs=1,
                learning_rate=config["learning_rate"], seed=config["seed"], data_seed=config["seed"],
                save_strategy="steps", save_steps=25, report_to="none", dataloader_num_workers=0,
                fp16=False, bf16=False, optim="adamw_torch", logging_nan_inf_filter=False)
            trainer = Trainer(model=model, args=training_args, train_dataset=features["train"], data_collator=collate)
            trained = trainer.train()
            if not math.isfinite(trained.training_loss):
                raise RuntimeError("nonfinite_loss")
            report.update(loss=trained.training_loss, optimizer_updates=trainer.state.global_step,
                          observed_epoch=trainer.state.epoch,
                          status="training_complete" if trainer.state.epoch >= 1 else "budget_limited")
        if parameter_hash(model, False) != base_before or parameter_hash(model, True) == adapter_before:
            raise RuntimeError("base_or_adapter_update_guard")
        if any(not torch.isfinite(p).all() for p in model.parameters() if p.requires_grad):
            raise RuntimeError("nonfinite_adapter")
        destination = output / "adapter"
        model.save_pretrained(destination, safe_serialization=True, save_embedding_layers=False)
        files = {p.name: file_hash(p) for p in destination.iterdir() if p.is_file()}
        write_new(destination / "adapter-manifest.json", {"binding": binding, "files": files})
        if args["mode"] == "preflight":
            expected_adapter = parameter_hash(model, True)
            base = model.unload()
            model = PeftModel.from_pretrained(base, str(destination), local_files_only=True, is_trainable=True)
            if parameter_hash(model, True) != expected_adapter:
                raise RuntimeError("adapter_reload_changed")
            model.eval()
            prediction = generate(rows["train"][0]["messages"][:-1])
            write_new(output / "probe-generation.json", {"text": prediction,
                "metrics": score(json.loads(rows["train"][0]["messages"][-1]["content"]), prediction)})
            report.update(adapter_reload=True, frozen_base_unchanged=True, adapter_changed=True)
    else:
        model.eval()
        results = []
        for index, row in enumerate(rows[args["split"]][:config["evaluation_limit"]]):
            prediction = generate(row["messages"][:-1])
            results.append({"index": index, "text": prediction, "metrics": score(json.loads(row["messages"][-1]["content"]), prediction)})
        write_new(output / "predictions.json", results)
        report.update(status="evaluation_complete", split=args["split"], examples=len(results),
            arm="adapter" if args.get("adapter") else "base",
            metrics={k: {"numerator": sum(r["metrics"][k] for r in results), "denominator": len(results)} for k in results[0]["metrics"]},
            normalized_numeric_metric="not_implemented_raw_fidelity_only")
    report["gpu_peak_allocated_bytes"] = torch.cuda.max_memory_allocated()
    write_new(output / "run.json", report)


def main(argv=None):
    p = Parser(description=__doc__, allow_abbrev=False)
    commands = p.add_subparsers(dest="mode", required=True, parser_class=Parser)
    for mode in ("check", "preflight", "train", "evaluate"):
        sub = commands.add_parser(mode, allow_abbrev=False)
        sub.add_argument("--data", required=True)
        sub.add_argument("--model-dir", required=True)
        sub.add_argument("--config", default=str(HERE / "train_config.json"))
        if mode != "check":
            sub.add_argument("--output", required=True)
        if mode == "train":
            sub.add_argument("--preflight", required=True, help="Successful run.json from this exact data/model/code/config.")
        if mode == "evaluate":
            sub.add_argument("--split", choices=("dev", "test"), required=True)
            sub.add_argument("--adapter")
    args = vars(p.parse_args(argv))
    try:
        args = normalize_paths(args)
        if args["mode"] != "check":
            validate_execution_environment(os.environ)
        offline()
        config, rows, binding = inputs(args)
        if args["mode"] == "check":
            _, _, report = tokenize(args, config, rows)
            print(json.dumps(report))
            return 0 if report["status"] == "tokenization_valid" else 4
        if not sys.platform.startswith("linux"):
            raise RuntimeError("linux_gpu_execution_required")
        if args["mode"] == "train":
            prior = json.loads(Path(args["preflight"]).read_bytes())
            if prior.get("status") != "preflight_complete" or prior.get("binding") != binding:
                raise ValueError("preflight_failed_or_changed")
        output = Path(args["output"]).absolute()
        protected = [HERE, *[Path(args[k]).resolve() for k in ("data", "model_dir")]]
        if args.get("adapter"):
            protected.append(Path(args["adapter"]).resolve())
        if args.get("preflight"):
            protected.append(Path(args["preflight"]).resolve().parent)
        if (output.exists() or any(output.resolve().is_relative_to(p) for p in protected)
                or any(p.is_symlink() or p.is_junction() or (p / ".git").exists() for p in [output, *output.parents])):
            raise ValueError("new_outside_git_output_required")
        import psutil
        if psutil.virtual_memory().available < config["host_available_floor_bytes"]:
            raise RuntimeError("host_memory_floor")
        output.mkdir(parents=True)
        command = [sys.executable, "-B", "-c", "import json,sys;from train_adapter import worker;worker(json.loads(sys.argv[1]))", json.dumps(args)]
        (output / "cache" / "tmp").mkdir(parents=True)
        env = child_environment(output, os.environ)
        limit = config[{"preflight": "preflight_seconds", "train": "train_seconds", "evaluate": "evaluate_seconds"}[args["mode"]]]
        start, peak, minimum = time.monotonic(), 0, psutil.virtual_memory().available
        with (output / "stdout.log").open("xb") as stdout, (output / "stderr.log").open("xb") as stderr:
            child = subprocess.Popen(command, cwd=HERE, env=env, stdout=stdout, stderr=stderr, start_new_session=True)
            reason = None
            try:
                while child.poll() is None:
                    available = psutil.virtual_memory().available
                    try:
                        process = psutil.Process(child.pid)
                        owned = [process, *process.children(recursive=True)]
                        rss = sum(p.memory_info().rss for p in owned if p.is_running())
                    except (psutil.NoSuchProcess, psutil.ZombieProcess):
                        if child.poll() is not None:
                            break
                        reason = "resource_monitor_unavailable"
                        break
                    except psutil.AccessDenied:
                        reason = "resource_monitor_unavailable"
                        break
                    peak, minimum = max(peak, rss), min(minimum, available)
                    if available < config["host_available_floor_bytes"] or rss > config["rss_ceiling_bytes"]:
                        reason = "resource_budget"
                        break
                    if time.monotonic() - start >= limit:
                        reason = "wall_budget"
                        break
                    time.sleep(0.5)
            finally:
                try:
                    os.killpg(child.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                child.wait()
            write_new(output / "resources.json", {"seconds": time.monotonic() - start, "peak_rss_bytes": peak,
                "minimum_host_available_bytes": minimum, "exit_code": child.returncode, "stop_reason": reason})
        if reason or child.returncode != 0 or not (output / "run.json").is_file():
            write_new(output / "failure.json", {"status": "budget_limited" if reason else "failed", "reason": reason or "worker_failed"})
            print(json.dumps({"status": "budget_limited" if reason else "failed", "reason": reason or "worker_failed"}))
            return 5 if reason else 6
        print(json.dumps({"status": json.loads((output / "run.json").read_bytes())["status"], "production_promotion": False}))
        return 0
    except (ValueError, KeyError, TypeError, OSError, RuntimeError):
        print(json.dumps({"error": "cloud_prerequisite_or_contract_failed"}), file=sys.stderr)
        return 4


if __name__ == "__main__":
    raise SystemExit(main())
