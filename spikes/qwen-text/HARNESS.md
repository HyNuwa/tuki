# Synthetic Qwen experiment harness

This standalone research harness tests seven invented receipt-text cases with Qwen3.5-0.8B and Instructor. It is not a production extractor or an adopted dataset contract. No actual receipts or identities are included.

## Run locally

Use Windows x64 and Python 3.13. Keep the environment, model, runtime, outputs and logs outside Git. Acquisition downloads the pinned CPU runtime and text model from the official llama.cpp release and Ollama registry; it checks exact sizes and SHA-256 before execution. The Ollama quantization is not Qwen-authored. No service or global Python package is installed.

```powershell
$root = Join-Path $env:LOCALAPPDATA 'tuki-qwen-spike-20261119'
python -m venv "$root/venv"
& "$root/venv/Scripts/python.exe" -m pip install -r spikes/qwen-text/requirements.lock.txt
& "$root/venv/Scripts/python.exe" -B spikes/qwen-text/acquire.py --root "$root"
& "$root/venv/Scripts/python.exe" -B -m unittest discover -s spikes/qwen-text -p test_evaluator.py -v
& "$root/venv/Scripts/python.exe" -B spikes/qwen-text/run.py --server "$root/llama/llama-server.exe" --model "$root/qwen3.5-0.8b-q8_0.gguf" --output "$root/new-baseline"
& "$root/venv/Scripts/python.exe" -B spikes/qwen-text/run.py --server "$root/llama/llama-server.exe" --model "$root/qwen3.5-0.8b-q8_0.gguf" --output "$root/new-schema" --schema-in-prompt
```

Each inference run uses one attempt per case, two generation/batch threads, one slot, a 4096-token context and zero GPU layers. It starts a temporary loopback-only server and stops that process afterward. HTTP proxies and SDK retries are disabled. An exit code of 1 means at least one fixture failed; it is not a passing model result.

The two modes differ only by showing the output schema in the prompt. Expected answers are never supplied to the model. The evaluator checks full observations, associations, strict nulls and package attributes; category and generic-product semantics are not scored. Its twelve unit controls verify scoring/checkpoint behavior, not model accuracy. Strict pass/failure labels and numeric_equal semantics are unchanged. Additive format_failures report comma-containing fields; numeric_failures independently compare their Argentine decimal value, so a correctly valued comma response is distinguishable from a wrong amount.

Checkpoint writes use a unique sibling temporary file and replace results.json only after the complete write succeeds. A failed write retains the previous checkpoint; this is not a power-loss durability guarantee. Historical benchmark artifacts retain their original evaluator revision and are not silently rescored.

Use new output directories. Preserve failed outputs, and do not silently repair prices or descriptions to make a run pass. Package versions are pinned, but the lock is not a wheel-hash or hermetic environment lock. The acquisition helper is not a hardened general installer.

## Scope and rollback

This unit adds only the harness, artifact acquisition, dependency pins, evaluator controls and this guide. Application code, domain contracts and dependencies are unchanged. It can be removed as a research unit without changing production behavior. Results and later experiments are separate follow-up units; this guide makes no accuracy, VM-capacity or end-to-end latency claim.

**Risk: item 5 (isolated runtime/dependency acquisition and execution).**
