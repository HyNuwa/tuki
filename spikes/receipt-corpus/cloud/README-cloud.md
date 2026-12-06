# Manual Linux GPU receipt experiment

This is a synthetic-only experimental handoff, not a trained adapter or a verified
GPU environment. The local Windows CPU wheels/venv and model weights are not in
this package. You choose the provider, account, GPU and spending; nothing uploads
data, starts a remote machine or downloads a model automatically.

## Before training

1. Use Linux, Python 3.12 and exactly one visible CUDA GPU. Install a compatible
   **GPU** build of PyTorch 2.10.0 using the [official instructions](https://pytorch.org/get-started/locally/),
   then `python -m pip install -r requirements-cloud.txt`. This requirements file
   is a candidate recipe, not a target-resolved lock. Do not substitute a Windows
   wheel or assume that a successful dependency install proves GPU compatibility.
2. Verify the package checksum supplied with the handoff. Run
   `python validate_data.py --data data`. Counts are actual eligible observations,
   not generated images. Read `data/coverage.json` for exclusions and recipe mix.
3. Explicitly acquire the public original checkpoint yourself, for example:

   ```sh
   hf download Qwen/Qwen3.5-0.8B --revision 2fc06364715b967f1860aea9cf38778875588b17 --local-dir /workspace/qwen-model
   python train_adapter.py check --data data --model-dir /workspace/qwen-model
   ```

   The script verifies all nine model files against `model-files.json`, uses only
   local files and refuses remote code/network access. It never trains GGUF bytes.
   All rows must fit the declared 4096-token cloud recipe without truncation.
   This is a different experiment identity from the earlier 1024-token CPU probe.

## One bounded candidate

Use new output directories outside every Git checkout. Preflight is mandatory:
Keep this package in its own folder (for example `/workspace/receipt-package`)
and put outputs beside it, never inside the package, dataset or model directory.
Launch from an ordinary single-process shell, not `torchrun`/`accelerate launch`.
Rank/master/distributed and ambient Accelerate overrides are rejected. The child
receives only explicitly allowed OS/GPU settings, owned caches and fixed offline
flags—not ambient tokens, proxy/session settings or distributed configuration.
The Python socket hook is defense in depth, not a native network sandbox.

```sh
python train_adapter.py preflight --data data --model-dir /workspace/qwen-model --output /workspace/run-preflight-v1
python train_adapter.py train --data data --model-dir /workspace/qwen-model --preflight /workspace/run-preflight-v1/run.json --output /workspace/run-train-v1
```

Preflight must observe finite forward/backward/update, changed LoRA parameters,
unchanged frozen base, adapter save/reload and bounded generation. Invalid generated
JSON is retained as a model result, not replaced by the expected answer.

Training is float32, batch one, accumulation four, LoRA rank8/alpha16/dropout0,
at most one epoch/200 updates/four hours. A supervisor samples host availability
and process-tree RSS every half second, enforcing 3 GiB available/12 GiB RSS.
Preflight is at most30minutes; each evaluation arm at most60minutes. CUDA OOM,
unsupported kernels or resource stops are failures, not permission for CPU,
quantized, fused-kernel or another-cloud fallback. No cloud hardware fit has been
measured by preparing this package.

Inputs stay unchanged. Adapter/checkpoints, complete predictions and logs stay in
your new output directory. A stopped worker can leave incomplete checkpoints;
this initial script has **no resume command** and never treats them as complete.
Do not unpickle checkpoints from untrusted sources. Existing attempts are not
overwritten and no adapter is automatically uploaded or promoted.

## Paired evaluation

Use dev for selection. Freeze the candidate before examining test responses:

```sh
python train_adapter.py evaluate --data data --model-dir /workspace/qwen-model --split dev --output /workspace/base-dev-v1
python train_adapter.py evaluate --data data --model-dir /workspace/qwen-model --split dev --adapter /workspace/run-train-v1/adapter --output /workspace/adapter-dev-v1
```

Both arms use the same frozen data, float32 runtime, greedy single-attempt decoder,
512-token output limit and first100 frozen membership rows. Incomplete/invalid
outputs count as failures. Reports include explicit numerators/denominators for
schema, exact receipt, ordered count and raw numeric fidelity. This first portable
version does **not** implement the legacy numeric-normalization bridge, complete
M7 slice analysis, automatic candidate selection or production qualification.
Compare bindings, package versions, GPU, coverage and failures—not merely loss.
Synthetic results do not establish transfer to real receipts or representative
market statistics. Keep real/private receipts local unless separately authorized.
