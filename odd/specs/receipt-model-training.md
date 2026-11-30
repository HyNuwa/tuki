# Receipt learning lab: Qwen adapter training and evaluation

Owner: Maximiliano. Author: MaxiFG. Date: 2026-11-30.
Status: execution specification, not an installed stack, completed training run or production model approval.
Depends on [corpus C1-C10](receipt-corpus.md); preserves [production ticket-pipeline boundaries](ticket-pipeline.md).
Track work in the [lab logbook](../tasks/receipt-learning-lab.md). Semantic retrieval is specified [separately](receipt-semantic-retrieval.md).

## Outcome and non-goals

Fine-tune the post-trained Qwen3.5-0.8B text model to copy supported OCR observations into the existing literal JSON schema. Compare it against its unchanged base checkpoint on the same frozen examples. A smaller loss, valid JSON or a successful optimizer step alone is not an extraction-quality result.

No vision training, production extractor replacement, real-purchase attestation, reward decision, external teacher, paid GPU, private upload or automatic checkpoint publication. The tiny 5/1/1 private preparation remains diagnostic; do not confuse its existence with the substantive corpus or train on all seven partitions together.

## M1. Checkpoint, environment and provenance

- Candidate identity is `Qwen/Qwen3.5-0.8B`, post-trained, in its original Hugging Face training-compatible format. Record an immutable revision, tokenizer/config/chat-template/weight hashes and declared license. `Qwen3.5-0.8B-Base` is another experiment, not an alias.
- Existing Ollama GGUF files are serving artifacts, not the default training checkpoint. Do not attempt to train their quantized bytes or silently substitute a different model size/quantization.
- Initial stack candidate: released Transformers + PEFT + TRL + CPU-compatible PyTorch. Resolve exact compatible releases through a capability probe, then create `requirements-training.lock.txt` with artifact hashes and a recorded Python/platform version. Do not pin development `main` documentation as though it were an installed release.
- Use a new isolated training environment outside Git. Never mutate the existing OCR environment, the original Qwen experiment environment, root dependency manifests or another user's global packages.
- Use a documented text-only loader. Confirm that intended language weights loaded and explicitly identify any intentionally omitted vision components; unexplained missing/unexpected language weights block training. Do not silently load a full vision stack to bypass failure.
- Default `trust_remote_code` is false. Additional remote code, gated acceptance, credentials or a private upload requires explicit authorization; no ambient token/session discovery.
- Unsloth/GPU instructions are references, not proof that their kernels, bf16 configuration or 4-bit QLoRA work on this host. Do not add bitsandbytes or quantized training as a silent fallback.

The model audit records checkpoint suitability, runtime support, download plan, required disk/RAM and unresolved access. New model/package downloads require the explicit model-acquisition command, a declared public source and size bounds; a corpus download flag does not authorize them. Initial combined model payload cap is 4 GiB; require at least 12 GiB free disk. An oversized artifact blocks acquisition rather than being partly downloaded without limit.

## M2. Known host and bounded initial policy

The supplied machine has 16 GB RAM, Ryzen 5 4600G and no GPU. It is not the proposed 4/8 GB serving VM. Neither prior GGUF inference nor library support establishes training feasibility.

| Setting | Initial candidate/policy, subject to a successful measured preflight |
| --- | --- |
| Device | CPU; do not select cloud, Android or another machine automatically |
| Base precision | float32 candidate; no mandatory bf16 or float16 on this CPU |
| Adapter | LoRA, initial rank 8 / alpha 16 / dropout 0; supported language linear projections only |
| Target selection | PEFT's supported all-linear policy only after enumerating actual adapted language modules; no vision or base-weight training |
| Batch | one example; gradient accumulation 4; no packing initially |
| Sequence limit | initial 1,024 tokens; length audit before selecting eligible training rows |
| CPU use | two training threads, one model job; no parallel OCR/embedding job |
| Resource guard | 12 GiB child-process RSS ceiling and 3 GiB host-available-memory floor; sample at most every second |
| Preflight | at most 30 minutes, including load and one observed optimization step |
| First substantive run | at most one epoch, 200 optimizer updates or four elapsed hours, whichever comes first |
| Hyperparameter search | no unbounded sweep; at most two declared candidate configurations within the combined four-hour budget |
| Evaluation | freeze at most 100 stratified dev and 100 test examples per initial recipe before candidate selection; at most 60 minutes per declared arm |

These are operating limits and initial hypotheses, not a performance or minimum-memory claim. Validate adapter configuration against the selected release before use. A dtype/module policy not supported by that model is an explicit failed preflight, not permission to choose an undocumented configuration.

Do not terminate other user processes, alter swap/power settings or allocate beyond the resource guard to force a run through. Resource exhaustion stops only that model stage and leaves the corpus and lexical tasks available. A run stopped before one epoch is labeled `budget_limited`; actual updates/examples/tokens are reported, not described as full-corpus completion.

Freeze evaluation subset membership, source slices and seed before inspecting model responses; report subset and full-pool counts separately. The 100-example caps are compute limits, not statistical sufficiency. A timed-out evaluation reports partial coverage rather than an accuracy claim over the whole pool. No automatic new run may bypass a declared time/step limit.

## M3. Dataset conversion and supervised-token masks

Only a C8/C9-validated export and its frozen manifest can be loaded. Training consumes `train.jsonl`; dev is for declared selection/early stopping and test is not used for selection. Reject partition overlap, changed source/recipe/schema hashes, ineligible rows, unknown annotations presented as gold, or extra hidden fields.

Keep the existing literal instruction/schema visible in the prompt. The assistant target is only its exact JSON response. Disable reasoning through the selected model's documented template mechanism; do not train on private chain-of-thought or invent an unsupported toggle.

Verify tokenization using at least two explicit fixtures with an abbreviation, comma-decimal string and JSON null. Inspect token IDs/masks without printing private text. Every intended assistant JSON token and the correct termination token must receive supervision; system/user text and padding must not. Require a nonempty supervised span and reject accidental all-ignored labels.

Use a template-supported assistant mask or verified prompt/completion conversion. Option names such as `assistant_only_loss` are not sufficient proof. Do not estimate token boundaries from character length or independently tokenized prefixes unless equivalence to the complete sequence is demonstrated. Record the exact rendered template and mask policy hash using synthetic fixtures.

No silent truncation of items, totals or the response ending. Report every over-limit example and its source/length bucket. Exclude it from this bounded recipe, or create a separately declared evidence-complete fragment task before training; never crop labels merely to make a batch fit. Packing, augmentation after the freeze, or a larger context is a new configuration identity.

## M4. Capability gate: real computation, not a mocked PASS

Preflight must observe all of the following in the isolated child process:

1. Exact checkpoint/tokenizer/template load and model/device/adapter parameter report.
2. Correct masks from M3; raw JSON values remain strings/null with the original schema.
3. One forward pass, finite loss, backward pass and optimizer step on an eligible synthetic training fixture.
4. At least one trainable adapter tensor actually changes; frozen base parameters remain unchanged. Save before/after hashes or equivalent deterministic tensor evidence without duplicating the base model in RAM.
5. Adapter save/reload produces a valid local artifact; a bounded generation returns complete JSON or a recorded model failure, never a manufactured passing response.
6. Wall time, RSS, host available memory, examples/tokens, threads, package versions and all failure details are recorded safely.

Mocked unit tests verify guards, not this integration. An unsupported CPU operation, inaccessible model, invalid mask, unchanged adapter or exceeded limit is `preflight_failed`/`blocked`, with a precise reason. Do not continue to training, weaken the gate, add remote execution or repeatedly retry the same failure. Independent corpus/semantic work can continue.

## M5. Bounded adapter run and checkpoints

Use the frozen M2 candidate and the complete eligible train partition, with deterministic seed and recorded ordering. Save adapter-only checkpoints plus optimizer/scheduler/RNG progress and full provenance outside Git. The original model, existing datasets and prior checkpoints are immutable.

Write each checkpoint into a new owned directory; mark completion only after all files and hashes are present. Keep the last complete checkpoint when a later save fails. Never truncate/replace a previous successful model artifact or resume against changed source/tokenizer/schema/split/template bytes. Reject symlink/reparse output targets and incompatible resume options before model initialization.

A resource/time guard produces a resumable partial outcome when safe, not `training_complete`. Record train/dev losses, actual update counts, consumed examples and failed/over-limit rows. Do not hide unsuccessful runs, edit test answers, silently discard difficult receipts or call repeated generations one attempt.

Training once on five examples is not the acceptance target. The run must identify the substantive C9 corpus recipe and exactly how much of it was consumed. A mechanically successful but ineffective adapter is a valid negative result; it is not promoted by renaming its output directory.

## M6. Planned CLI and artifacts

All commands use the lab CLI from C9 and an outside-Git `--workspace`:

| Command | Observable boundary |
| --- | --- |
| `model audit --model <id> --revision <sha>` | suitability/access/size report, no inference or automatic download |
| `model acquire --plan <file> --network` | bounded explicit public acquisition; no arbitrary replacement model |
| `training preflight --config <file> --corpus <manifest>` | M3/M4 measurements and a success/failure decision |
| `train --config <file> --preflight <manifest> --output <new-dir>` | bounded actual adapter updates; rejects stale/failed preflight |
| `train --resume <checkpoint> --config <file>` | exact-lineage resumption or refusal before mutation |
| `evaluate --candidate <manifest> --split dev\|test` | one declared candidate/partition, immutable predictions and metrics |
| `compare --baseline <manifest> --candidate <manifest>` | paired field/receipt results, resource and failure comparison |

Corpus C9 exit codes apply. Never ignore an explicit option because another mode was selected. Models and arbitrary external URLs are not executable instructions or shell fragments. Network is disabled during local training/evaluation after approved acquisition.

Artifacts include `environment.json`, `preflight.json`, `training-config.json`, `run.json`, complete checkpoint directories, `predictions.jsonl`, `metrics.json` and an aggregate Markdown report. Each binds code, environment, checkpoint, tokenizer, prompt, schema, corpus partitions, seed and retrieval configuration. Preserve typed `not_run`, `blocked`, `failed`, `budget_limited` and `complete` outcomes separately.

## M7. Evaluation and non-promotion gates

Compare base and adapter under the same tokenizer/precision/runtime, inputs, prompt, one-attempt decoding policy, output-token cap and timeout. Do not compare an HF adapter against historical GGUF timings as an isolated fine-tuning effect. A later GGUF export/requantization requires its own identity and compatibility check; it is not assumed working here.

Score, with explicit numerators/denominators:

- JSON syntax and unchanged schema validity; incomplete outputs/timeouts are failures.
- Ordered item count/association and exact literal descriptions.
- Quantity, unit-price and line-amount role correctness, raw-string fidelity and separately normalized numeric equality.
- Missing/unreadable-field abstention, invented non-null values and inappropriate zero/default substitution.
- General versus item discount handling, full versus fragment scope, and unsupported retrieved/catalog attributes.
- Whole-receipt strict pass, by-source/locale/template/length/degradation slices, latency and measured process memory.

Evaluate no-retrieval extraction first. The semantic companion defines separately identified candidate-context arms; never attribute their effect to fine-tuning alone. Frozen deterministic controls must still pass with no new fabricated-number/control failures. An adapter must not be selected when its observed numeric precision or abstention behavior regresses against the paired base; publish comparisons and uncertainty rather than only aggregate accuracy or loss.

Select with dev, then freeze the candidate and evaluate its held-out partition. Replaying the same frozen test evaluation for integrity is allowed but recorded; it is not another selection opportunity. Report small/seen/local or foreign-only cohorts honestly. No corpus count, synthetic score or single-run timing establishes production precision, a 15-50-second end-to-end SLA, 4/8 GB serving capacity or representative market statistics.

Production promotion is outside this experiment. A usable training/evaluation implementation can be complete while the model-quality verdict is `not_qualified` or real-world transfer remains unmeasured. Do not change production thresholds or GLM-OCR to manufacture success.

## M8. Implementation surfaces and tests

New paths under `spikes/receipt-corpus/`: `training-configs/*.json`, `requirements-training.lock.txt`, `receipt_lab/{models,tokenization,preflight,training,evaluate}.py`, `tests/{test_tokenization,test_training,test_evaluate}.py`, and `tests/fixtures/training-*.json`. The existing lab CLI, record/workspace helpers and README are shared sequential edit surfaces, not independently rewritten implementations.

Unit tests use synthetic fixtures and mocked model/network boundaries: rejected corpus/config/resume leaves hashes unchanged; invalid CLI does not initialize a model; prompt/padding masks versus assistant tokens; no empty target/no answer truncation; adapter/base freeze guards; checkpoint interruption; resource timeout; mismatched tokenizer/schema/retrieval lineage; incomplete JSON; numeric-role collisions; negative discounts already reflected in line totals; and prior CLI behavior. One opt-in M4 integration is separately recorded with the actual model.

Use the C10 runner and existing Qwen controls. Observe RED -> GREEN for each new rule and differential checks for previously existing commands sharing changed CLI/helpers. Do not write regression tests that depend on Git history. No private rows in fixtures, test output or CI. Each task reports covered M# requirements and actual commands/results.

## Alternatives and primary sources

Full-parameter training was not selected for the first bounded CPU experiment. Quantized QLoRA/Unsloth GPU recipes are not a verified fallback for this machine. Immediate cloud training is not selected without an authorized destination, budget, session and data-transfer scope. Training only the tiny private pilot would test mechanics, not the corpus-first objective.

- [Qwen post-trained checkpoint](https://huggingface.co/Qwen/Qwen3.5-0.8B).
- [Transformers Qwen3.5 text/multimodal classes](https://huggingface.co/docs/transformers/main/en/model_doc/qwen3_5).
- [PEFT adapters](https://github.com/huggingface/peft/blob/main/README.md).
- [TRL supervised fine-tuning and loss masks](https://github.com/huggingface/trl/blob/main/docs/source/sft_trainer.md).
- [Model-specific Unsloth guide and cautions](https://unsloth.ai/docs/models/qwen3.5/fine-tune).

Documentation availability is not a successful compatibility test. Pin released artifacts only after their exact configuration is observed working.
