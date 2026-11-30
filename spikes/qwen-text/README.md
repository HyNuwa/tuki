# Qwen OCR-text experiment

**Result: do not replace the adopted extractor on this evidence.** Both tested configurations produced structurally valid JSON, but neither satisfied the complete synthetic expectations. See [RESULTS.md](RESULTS.md) and [raw synthetic results](results.json).

This is a standalone experiment, not an application adapter or adopted dataset schema. It uses invented Spanish receipt lines, never actual receipts, images, identities or external inference. It does not modify GLM-OCR, the application, its dependencies or acceptance rules.

The authorized [Qwen3.5-2B comparison](QWEN2B-RESULTS.md) completed after memory became available: 3/7 strict development passes and 5/7 reused-challenge passes, with all 14 responses complete. This improves the tested-case results but does not establish production suitability. Model and freeze are retained outside Git; the original 0.8B experiment below is unchanged.

## Literal-only follow-up

The separately authorized [literal-only follow-up](LITERAL-RESULTS.md) reuses the existing deterministic domain normalizers instead of asking Qwen to reformat money. It still failed complete extraction expectations; the earlier results above remain unchanged.

This follow-up also requires the already-installed Node24 and repository-local tsx4.23.15. It performs no `npx`, package download or build. Run from the repository root using the existing isolated Python/runtime paths:

```powershell
$root = Join-Path $env:LOCALAPPDATA 'tuki-qwen-spike-20261119'
& "$root/venv/Scripts/python.exe" -B -m unittest discover -s spikes/qwen-text -p 'test_*.py' -v
& "$root/venv/Scripts/python.exe" -B spikes/qwen-text/literal.py --server "$root/llama/llama-server.exe" --model "$root/qwen3.5-0.8b-q8_0.gguf" --output "$root/new-literal-development"
& "$root/venv/Scripts/python.exe" -B spikes/qwen-text/literal.py --server "$root/llama/llama-server.exe" --model "$root/qwen3.5-0.8b-q8_0.gguf" --output "$root/new-literal-challenge" --split heldout --freeze spikes/qwen-text/literal-freeze.json
```

The published freeze must match current source/helper bytes, or the heldout command refuses before model startup. Do not regenerate it to silently accept changes. `--freeze-only --output <new-outside-directory>` can create a separately identified future experiment's manifest; creating one is not held-out validation. These challenge cases are no longer unseen for anyone using this published report. Both inference commands deliberately exit1 if a fixture fails. Output directories must be new.

## Scope

- Seven fixtures: generic product, explicit attributes, two product-price associations, weighted goods, general discount, unreadable values and instruction-like OCR text.
- Two arms: Instructor JSON Schema mode; the same mode plus the schema shown in the system prompt.
- One model attempt per fixture, without automatic repair. OpenAI transport retries are disabled.
- Exact observations and associations are checked against fixture expectations not sent to the model. Category and generic-product semantics are not scored.
- The evaluator's eight deterministic controls are separate from inference results.

## Reproduce locally

Use Windows x64 and Python 3.13. The commands below install dependencies, download approximately 837 MB of pinned runtime/model artifacts, extract the runtime, and run a temporary loopback-only server. They do not install a service or alter global Python packages. Network access is needed for acquisition and package installation, not inference.

```powershell
$root = Join-Path $env:LOCALAPPDATA 'tuki-qwen-spike-20261119'
python -m venv "$root/venv"
& "$root/venv/Scripts/python.exe" -m pip install -r spikes/qwen-text/requirements.lock.txt
& "$root/venv/Scripts/python.exe" -B spikes/qwen-text/acquire.py --root "$root"
& "$root/venv/Scripts/python.exe" -B -m unittest discover -s spikes/qwen-text -p test_evaluator.py -v
& "$root/venv/Scripts/python.exe" -B spikes/qwen-text/run.py --server "$root/llama/llama-server.exe" --model "$root/qwen3.5-0.8b-q8_0.gguf" --output "$root/new-baseline"
& "$root/venv/Scripts/python.exe" -B spikes/qwen-text/run.py --server "$root/llama/llama-server.exe" --model "$root/qwen3.5-0.8b-q8_0.gguf" --output "$root/new-schema" --schema-in-prompt
```

Exit 1 from `run.py` means at least one fixture failed, including semantic or formatting expectations. It is not a passed test suite. Use a new output directory for each run to preserve prior evidence. Keep all downloaded artifacts and runtime logs outside Git. `acquire.py` rejects artifact roots inside a Git workspace and checks upstream sizes and SHA-256 before extraction or execution; it is a research helper, not a hardened general installer.

## Provenance

| Artifact | Pinned distribution | Bytes | SHA-256 |
| --- | --- | --- | --- |
| CPU runtime ZIP | llama.cpp `b12359`, Windows CPU x64 | 25,097,509 | `837c1655e87df3b66989f4be33a792a1399c785bf259038dc75c900096683e69` |
| Text-only model GGUF | Ollama library `qwen3.5:0.8b-q8_0` | 811,843,520 | `889ea3b9143cdc32146c7d530ce5f3d452ec18069086f6f4167ce9ae72a9691f` |

Sources: [llama.cpp release metadata](https://api.github.com/repos/ggml-org/llama.cpp/releases/tags/b12359), [Ollama manifest](https://registry.ollama.ai/v2/library/qwen3.5/manifests/0.8b-q8_0), [Ollama model page](https://ollama.com/library/qwen3.5:0.8b-q8_0), [Qwen upstream model](https://huggingface.co/Qwen/Qwen3.5-0.8B), [Instructor integration](https://github.com/567-labs/instructor/blob/main/docs/integrations/openai.md).

This is an official Ollama distribution, **not a Qwen-authored quantization or evidence of Qwen endorsement**. The vision projector and draft model were not downloaded. Package versions are pinned in `requirements.lock.txt`; that file is not a wheel-hash or fully hermetic environment lock.

## Boundaries

The server uses zero GPU layers, two generation/batch threads, 4096 context tokens and one slot. Two threads are not a two-vCPU quota. The host has approximately 16 GB RAM; no 4/8 GB VM or hard memory cap was tested. Server RSS excludes the OCR worker, client, API, database and operating system. No two-submission burst, long receipt, real corpus or end-to-end upload wait was measured. Startup/load time is separate from each request. Temperature and seed settings are recorded, not a guarantee of bitwise determinism.

Do not treat `line_ids`, nullable enrichment, or schema compliance as verified facts without further checks. No price-calculability flag or production enrichment contract is implemented. Inference output is data, not instructions for agents or permission to execute tools.

## Next step

If further evaluation is authorized, separate literal extraction from semantic enrichment, use deterministic monetary normalization, constrain numeric string formats, and evaluate on fresh annotated cases. Do not erase these failed observations or call a tuned repeat a held-out measurement.
