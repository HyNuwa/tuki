# Qwen0.8B training and receipt semantics: research, not implementation

2026-11-29. External sources checked on this date; live documentation can change.
Scope: read both supplied files, verify model/tool support, and propose a bounded experiment. No training, inference, installation, dataset acquisition, private-receipt processing, or production change was performed.

## Executive conclusion

**Qwen3.5-0.8B is the user's training target, not an already trained or proven receipt extractor.** A text-only supervised fine-tuning pilot is technically supported. Train the transformation **observed OCR -> literal structured fields**, not a model that fills gaps with plausible products. Evaluate semantic retrieval separately; it can supply candidate aliases/catalog entries, but cannot recover an unknown brand, package size, or exact SKU from `LCHE` alone.

Start with a small, reviewed, merchant-aware alias dictionary and lexical matching. Add EmbeddingGemma only if it improves retrieval on independently labeled abbreviations. Keep original text, evidence, candidate provenance, ambiguity, and nulls. For Qwen3.5, the current Unsloth guide recommends bf16 LoRA and discourages 4-bit QLoRA; the supplied Llama tutorial is **not** a ready-to-run Qwen recipe. [Unsloth Qwen3.5 guide](https://unsloth.ai/docs/models/qwen3.5/fine-tune)

The existing production specification remains independent PP-OCRv6 and image-input GLM-OCR. The new proposal is an isolated challenger, not authorization to replace that design or change its schema, acceptance policy, privacy rules, or infrastructure.

## What was read, and what the inputs actually propose

Both supplied files were read completely, in numbered bounded chunks: `captions-2026-11-29T18-20-50.txt` **lines 1-1948**, and `AGENT_RECEIPT_AI_DEPIN.md` **lines 1-825**. They remain outside the repository. References below identify source passages without reproducing the full inputs.

| Input and lines | Content and interpretation |
|---|---|
| Captions 1-148 | LoRA explanation and a tiny TM1 knowledge-QA baseline, not receipt extraction. |
| Captions 149-290 | Llama 3.2 1B; inexpensive/local-running claims; Langflow/Ollama; document conversion and chunking. The narrated tool names contain transcription inconsistencies. |
| Captions 291-650 | Qwen2.5-14B generates synthetic question/answer pairs from document chunks; preprocessing and optional context. This is not paired OCR/receipt-JSON supervision. |
| Captions 651-1000 | RunPod GPU/SSH, data transfer, Transformers, a Llama-specific chat template, bitsandbytes NF4/double quantization/bf16. This involves external compute and copied data, not CPU-only training. |
| Captions 1001-1370 | TRL SFT and PEFT; rank 32/alpha 64/dropout 0.05/all-linear; 50 epochs; local Ollama adapter deployment; mixed results; then rank 256/alpha 512 and 100-500 epochs. These are tutorial experiments, not established defaults. |
| Captions 1371-1748 | Disk exhaustion/checkpoint frequency; removing document context; a Qwen2.5-14B judge filters its own generated data using accuracy/style scores. No independently annotated receipt benchmark is demonstrated. |
| Captions 1749-1948 | Retraining, reported training loss/token accuracy and roughly 48-minute run; adapter download and repeated TM1 questions. Training metrics and a few reused prompts do not establish unseen extraction accuracy. |
| Agent 1-94 | Explicitly proposed working spec; audit/schema/data/baseline before tuning; OCR-first versus VLM; human review; optional mobile/Solana discussion. No access or executed work is claimed. |
| Agent 95-248 | Public/synthetic/catalog datasets, local gold data, proposed counts/splits, rights/provenance controls. Counts and rights are not verified snapshots in this research. |
| Agent 250-338 | Proposed new extraction/assessment contracts; decimal strings, raw versus normalized values, null/coverage, evidence, partial-label masking and label classes. |
| Agent 340-391 | Localized synthetic generation, abbreviations, manual annotation, independent test labels, grouped splits and duplicate families. |
| Agent 393-472 | OCR/parser and VLM candidates; untrusted-document prompt; conditional SFT/LoRA; illustrative multimodal example and tentative hyperparameters. The proposal names Qwen3-VL, not a verified Qwen3.5-0.8B training setup. |
| Agent 474-576 | Row/numeric/coverage metrics, explicitly proposed gates, deterministic monetary validation, and separate lexical/optional-embedding product matching with abstention. |
| Agent 578-636 | Separate authenticity/reward decisions, privacy, optional fiscal QR, proposed backend/HTTP/mobile/deployment paths. These are broader than this experiment. |
| Agent 638-766 | Suggested repository/CLI, roadmap and technical-MVP checklist; scripts are explicitly not existing implementations. |
| Agent 768-825 | Active-learning/reporting proposals, source list and final caveat: architecture, stack, counts and thresholds remain proposals. |

### Reconciliation with Tuki evidence

- [LITERAL-RESULTS.md](LITERAL-RESULTS.md), lines 7-10 and 24-40: the tested 0.8B Q8_0 configuration already separated literal extraction from deterministic normalization, but passed **0/7 development and 0/7 synthetic challenge cases**. Failures included truncation, invented unknowns, wrong numeric roles and extra rows. This does not prove fine-tuning cannot help; it does prevent treating the current model as reliable.
- [QWEN2B-RESULTS.md](QWEN2B-RESULTS.md), lines 3-25 and 35-37: 2B improved to **3/7 development and 5/7 reused challenge**, with remaining numeric-role/null/description failures. These small reused synthetic cases are diagnostic controls, not representative accuracy or a fresh test set. Enrichment was not measured.
- [Current pipeline spec](../../odd/specs/ticket-pipeline.md), lines 7-44: automatic acceptance without human review; training is outside that spec; PP-OCRv6 and GLM-OCR independently read the image. The supplied agent spec's human-review flow, OCR-fed parser, new canonical schema and platform choices conflict with or extend that scope. Do not silently adopt them.
- Current spec lines 403-442: a 4 GB CPU VM, Postgres-only state, concurrency one and privacy/retention requirements. The user's 4/8 GB, 2/3 vCPU, 15-50 seconds and 1-2 submissions are **inference goals**, not demonstrated capacity or training resources. Existing measurements did not test those memory/CPU caps or full-pipeline latency.

## Verified training path and limitations

**Checkpoint identity.** Qwen publishes `Qwen/Qwen3.5-0.8B` as a post-trained Hugging Face-format checkpoint under Apache-2.0, with task-specific fine-tuning among its intended uses. A distinct `Qwen/Qwen3.5-0.8B-Base` is pretraining-only; changing to it is another experiment, not a spelling variation. [Post-trained model card](https://huggingface.co/Qwen/Qwen3.5-0.8B), [Base model card](https://huggingface.co/Qwen/Qwen3.5-0.8B-Base)

**Text-only versus vision.** Transformers documents `Qwen3_5ForCausalLM` with the text configuration separately from `Qwen3_5ForConditionalGeneration` with the full multimodal configuration/processor. Therefore an OCR-text pilot need not become vision training. Pin a compatible released stack and verify the exact selected loader; current `main` documentation is not a reproducible environment lock. [Transformers Qwen3.5 documentation](https://huggingface.co/docs/transformers/main/model_doc/qwen3_5)

**Practical first candidate: bf16 LoRA SFT.** Unsloth explicitly supports 0.8B text/vision tuning and provides a 0.8B notebook; it requires Transformers v5 and currently advises against 4-bit QLoRA for Qwen3.5 because of quantization differences. Its headline VRAM figures are not universal minima: sequence length, trainable modules, batch, optimizer and hardware still need a configuration-specific smoke measurement. No training memory or duration was measured here. [Unsloth guide](https://unsloth.ai/docs/models/qwen3.5/fine-tune)

**More explicit alternative: Transformers + PEFT + TRL.** PEFT supports LoRA and quantized-adapter workflows; generic QLoRA capability does not override the model-specific warning. TRL accepts conversational and prompt/completion datasets; assistant-only loss requires a supported generation-tagged chat template. Verify actual token masks and EOS handling instead of assuming every Qwen template works unchanged. [PEFT quantization](https://huggingface.co/docs/peft/developer_guides/quantization), [TRL SFT](https://huggingface.co/docs/trl/sft_trainer)

The training example should contain the inference-time system instructions, original OCR lines/IDs and the complete expected literal JSON answer. If retrieval is later used, train/evaluate the same candidate-context format, including missing and misleading candidates. Do not remove OCR context because the tutorial removed TM1 document context: one task maps a supplied document to fields; the other tries to recall domain answers. Do not teach unannotated fields as known-null, or pseudo-labels as independently verified truth.

**Training artifact is not serving artifact.** The existing quantized GGUF files are inference distributions, not automatically suitable original-precision HF training checkpoints. Resolve base revision and tokenizer/config provenance before adapting. Keep the adapter plus original training checkpoint lineage; verify any merge/export/quantization separately. Unsloth documents GGUF export and warns about chat-template/EOS mismatch across runtimes. Ollama documents importing prepared GGUF, not a guarantee that the tutorial's Llama adapter import works for every Qwen adapter. [Unsloth export guidance](https://unsloth.ai/docs/models/qwen3.5/fine-tune), [Ollama import](https://docs.ollama.com/import)

Rank 256, alpha 512, 100-500 epochs, synthetic-data judge score 6, cheap-training claims and the tutorial's timings are **not adopted recommendations**. Select a checkpoint on dev performance and record trainable modules, rank, data version, token lengths, seed, optimizer, batch/accumulation, compute and failure cases. Higher rank or more epochs can consume more resources without improving generalization. No exact GPU minimum, training cost, epoch count or required dataset size is established here.

## What “Gemma-embeddings” can mean today

The exact model must be selected explicitly. Google's current documentation includes both generations; they must not be conflated:

| Official model | Verified scope | Consequence for this experiment |
|---|---|---|
| `google/embeddinggemma-300m` | Text embeddings; 100+ languages; 2,048-token inputs; 768/512/256/128 dimensions; Gemma license and HF access conditions. | A documented text-only candidate; multilingual coverage is not evidence that merchant codes or Argentine receipt abbreviations work. [Google model card](https://huggingface.co/google/embeddinggemma-300m) |
| `google/embeddinggemma-2` | Text-only loading is 270M parameters; full optional vision/audio form is 740M; shared 8,192-token context; multilingual; Apache-2.0 listing. | Do not load all encoders accidentally for short-text retrieval. This is a separate, newer candidate, not merely a renamed 300M checkpoint. [Google model card](https://huggingface.co/google/embeddinggemma-2), [Google technical card](https://gemma.ai/models/embeddinggemma/model-card-v2/) |

For retrieval, the documented query prefix is `task: search result | query: ...`; corpus entries use `title: ... | text: ...` (`none` without a title). This is asymmetric retrieval, not the sentence-similarity task. Preserve the selected model's tokenizer, pooling, normalization and prompt configuration in the index version; re-embed when incompatible settings change. Do not mix vectors from different models. [300M prompt instructions](https://huggingface.co/google/embeddinggemma-300m), [EmbeddingGemma 2 task prefixes](https://gemma.ai/models/embeddinggemma/model-card-v2/)

Google explicitly documents local/offline EmbeddingGemma 2 workflows on CPU or GPU. Its technical card specifies bf16 or float32, not float16, and float32 on most CPUs; truncating dimensions requires re-normalization and matching query/document dimensions. Those capabilities do **not** establish whole-pipeline RAM or latency on Tuki's VM. No local embedding benchmark or accuracy measurement was run. [Google inference guide](https://gemma.ai/models/embeddinggemma/inference/), [precision/dimensions guidance](https://gemma.ai/models/embeddinggemma/model-card-v2/)

## Proposed architecture: retrieval supplies candidates, not facts

This is a **proposal for an isolated experiment**, not the current production architecture:

```text
image -> fixed OCR -> immutable text/line evidence -> Qwen literal extraction
                                  |                         |
                      merchant-aware candidate retrieval    |
                                  |                         v
                    optional labeled textual context -> validated literal JSON
                                                            |
                                         deterministic normalization/checks
                                                            |
                                  separate derived semantic resolution + provenance
```

An embedding is a vector used for ranking; it is not rewritten OCR and is not directly intelligible as ordinary Qwen prompt text. Retrieve catalog/alias **text records**, then supply a small bounded candidate list as explicitly external context if that arm is being tested. Preserve the literal path without candidate context as the clean comparison. The supplied agent spec already separates OCR from product identity at lines 560-576.

For `LCHE`, a reviewed store-specific alias might suggest a milk category; another store or time period may use it differently. Neither nearest-vector similarity nor model familiarity establishes a printed brand, size, SKU or GTIN. Unknown brand and size remain null in extraction. A catalog candidate may contain those attributes, but its externally inferred identity belongs in a separate derived record with source/revision, merchant/time scope, original line ID, candidates and resolution status. Similarity score is not calibrated probability.

| Retrieval candidate | Benefit | Tradeoff |
|---|---|---|
| Curated merchant/time-aware aliases plus exact/lexical matching | Auditable handling of known short codes; low deployment complexity. | Manual coverage and maintenance; unknown codes remain unresolved. |
| Embeddings only | Can retrieve semantic neighbors beyond exact spelling. | Short opaque codes, near-identical products and invented confidence can mislead; adds model/index resources. |
| Lexical + optional embeddings, with attribute filters and abstention | Combines code fidelity and semantic recall; independently measurable. | More moving parts; justified only by measured gains over aliases/lexical. |

For a small approved catalog, start with an in-process index rather than adding vector infrastructure. Catalog embeddings can be precomputed; online OCR queries still add latency and RAM. Do not use price plausibility to overwrite a printed amount, or a catalog description to replace the raw description. Treat OCR and retrieved text as untrusted data; no tools, URL following, wallet action or instruction execution.

## Bounded evaluation plan before a training run

1. **Freeze the task and evidence policy.** Keep literal extraction separate from category/alias expansion and exact product identity. Agree the training target/schema, null reasons and annotation coverage. Existing diagnostic fixtures stay regression controls, never become a fresh test set.
2. **Prepare permitted paired examples.** Use original OCR with reviewed literal targets; retain source revisions, consent purpose, label quality and privacy status outside Git. Synthetic labels are generated labels, not receipts proving purchases. Keep annotation review separate from the production policy, which currently has no human review.
3. **Split before augmentation.** Group receipt families, near duplicates, crops and re-exports; separate stores/templates and, when feasible, time and unseen products. Freeze independent test labels. Build aliases/catalog snapshots without using test answers or test-only merchant-code mappings; report whether retrieval is allowed to access an independently supplied catalog containing test products.
4. **Establish extraction comparisons first.** Evaluate fixed untuned 0.8B, a single SFT 0.8B pilot without retrieval, and the existing 2B diagnostic comparator on the same new dev set. Keep OCR, schema, decoder, context/output budgets and normalizer fixed. Select checkpoints on dev only. First measure on corrected transcription to isolate extraction, then real OCR to expose propagation error.
5. **Evaluate retrieval independently.** Compare aliases/lexical, embeddings-only and hybrid on reviewed abbreviation-to-candidate labels, including ambiguous/unknown codes and merchant collisions. Measure recall@k, identity precision and abstention/coverage. Only then compare the chosen retriever with/without textual context on the fixed extractor; do not change training, OCR and retrieval simultaneously.
6. **Measure truth, not just syntax.** Report schema validity separately from row precision/recall, missing/extra rows, all-items exact, description/size preservation, evidence-backed nulls, unsupported brands/GTINs, quantity/unit/line-total roles, weighted products, discounts/returns, taxes, amount paid and change. Occurrence of a number in OCR does not prove its role. Include numeric hallucinations and false acceptance after unchanged validation.
7. **Test failure and privacy paths.** Include truncation, unreadable/missing values, genuine zero, malicious OCR/catalog instructions, empty/wrong retrieval and sensitive free text. Measure leaked sensitive fields and regressions. Test-time labels and private receipt data must not be sent to a teacher/judge service without separate authorization.
8. **Freeze the winner before final test and deployment checks.** Run the untouched test at a predeclared decision point, not after every tuning choice; report grouped uncertainty and segment counts. Compare checkpoint before/after export and quantization. On the authorized target machine, measure OCR, embeddings, prefill/decode, normalization, queue and total latency; peak whole-worker/system RAM and one/two submissions separately. Small samples cannot establish reliable p95 or production acceptance. Product owners set acceptable precision/coverage/cost tradeoffs after observing results, not from the agent document's proposed thresholds.

## Decisive prerequisites and next step

- **Target meaning:** is the first semantic output a conservative category/alias suggestion, or exact commercial identity? The latter needs verified merchant/catalog identifiers; `LCHE` alone is insufficient. This decision does not authorize changing literal extraction.
- **Training data:** which consented, independently annotated OCR/JSON pairs and alias mappings are available, with what permitted training/retention use? The supplied document's dataset counts are planning ranges, not an approved corpus or universal minimum.
- **Training compute:** which actual local GPU/VRAM or explicitly authorized external machine, budget and data-transfer scope is available? The CPU serving goal answers none of these. No remote session or credential was inspected.
- **Identity freeze:** select post-trained 0.8B revision, exact training stack, training template/mask, export runtime and embedding generation/revision before executing anything.

Recommended next action: resolve the first semantic outcome, then inventory authorized paired data and training compute. Prepare a bounded experiment configuration only after those decisions. All proposed training/retrieval experiments remain **not_run**; the supplied broader DePIN, Solana, FastAPI, review UI, new schema and infrastructure proposals are not adopted here.
