# Receipt normalization from OCR text: an evaluation concept

**Author:** MaxiFG  
**Date:** 2026-11-19  
**Status:** Reviewed brainstorm; awaiting owner decisions. Not an adopted architecture or implementation plan.

## Overview

The main risk is not invalid JSON. It is a plausible, well-formed record that attaches a real price to the wrong product, guesses a brand, or treats an unsupported package size as fact. Reusing OCR text also changes the evidence model: a text interpreter can repeat the OCR's mistakes and then pass an anchoring check against that same text.

Explore whether PP-OCRv6 text, interpreted by Qwen3.5-0.8B with Instructor, can provide useful structured receipt data on a small CPU-only host. Evaluate literal extraction and semantic product interpretation separately. The desired product normalization comprises **base product, brand, category and normalized package measure**, not mandatory exact SKU/EAN identification. Preserve literal descriptions and evidence while keeping inferred meanings distinguishable from supported observations.

The dataset would serve many AI agents. Price comparisons by area/time, promotion-adjusted unit prices, payment-method price differences and category/brand basket shares illustrate its intended utility. They are not four authorized analytics products, and the current record does not establish that all of these queries are answerable.

## Analysis

### Current baseline versus proposal

The baseline below describes the supplied documents, not verified implementation behavior.

| Topic | Documented baseline | This brainstorm |
| --- | --- | --- |
| Extraction | PP-OCRv6 and GLM-OCR read the same image independently. GLM-OCR does not receive OCR text. | Evaluate a text-to-Qwen path; no replacement is adopted. |
| Runtime | ADR 0005 specifies GLM-OCR Q4_K_M GGUF through local Ollama HTTP, without PyTorch. Its memory fit remains unproven. | Qwen3.5-0.8B, runtime, quantization and Instructor compatibility remain candidates to verify. |
| Data | Literal `ticket.v1`, deterministic normalization, OCR anchoring and quality scoring. | Additional semantic interpretation requires a distinct, undecided representation. |
| Acceptance | Three final states: `Aceptado`, `Rechazado`, `Error de procesamiento`. Initial score settings require calibration. | Preserve this baseline while evaluating whether its score detects the new error classes. No new final states or thresholds are adopted. |
| Resources | One worker, sequential stages and a Postgres queue; simultaneous uploads wait. | Candidate hosts: 4 or 8 GB RAM, 2 or 3 vCPU, no GPU. One or two overlapping submissions and 15–50 seconds are unmeasured targets. |
| Exposure | Internal evidence and privacy-filtered dataset records are separate. | Preserve this boundary; do not expose raw OCR merely to make enrichment explainable. |

Sources: [ticket specification](odd/specs/ticket-pipeline.md), §§2–9; [M3 opening amendment](odd/specs/m3-ingestion.md), line 3 only; [ADR 0005](docs/adr/0005-automatic-ticket-pipeline.md), lines 9–24. The superseded M3 body is not current authority for covered requirements.

### Blockers to adoption, not blockers to brainstorming

**1. Evidence presence is not association correctness.** The baseline matches values to OCR lines and uses ordering/proximity to resolve repeated values (§6, lines 177–213). A value may exist on the receipt but belong to another item. A balancing total can survive swapped product prices or wrong promotion links. The text-to-Qwen experiment would additionally share PP-OCR transcription errors; it must not count agreement with its own input as an independent witness.

**Proposed response:** Evaluate literal values, item/field relationships and semantic attributes separately. Retain line identifiers, ordering and relevant layout references in experimental inputs and internal results. Geometry can help association; it does not restore an independent image reading. Schema validation can check structure and declared constraints, not establish factual or semantic truth.

**2. Semantic interpretation needs its own trust meaning.** Expanding an abbreviation can be useful without being printed verbatim. Existing `verificado` means OCR support; the exported item boolean concerns anchored description and amount (§8, lines 281–288, 376). Neither certifies inferred brand, category, package measure or exact identity.

**Proposed response:** Keep an experimental, versioned interpretation beside the literal observation rather than replacing it. Distinguish observed text, deterministic conversions, semantic hypotheses and unknowns. Track support per attribute, not just per ticket. Exact field names remain a schema-design decision.

**Owner clarification, 2026-11-19:** An otherwise usable item remains in the dataset with its extracted monetary values unchanged when brand or package size is unknown. Represent unsupported brand and package-measure attributes explicitly as `null`; do not discard the item, guess defaults, or request a retake solely for those missing attributes. This does not bypass existing ticket acceptance or monetary-evidence checks. Extracted values are observations to validate, not automatically exact facts. Category and generic-product interpretation must also be allowed to remain unresolved when unsupported.

The owner's supplied example proposes a separate `enriquecimiento` block and a `comparable_unitario` boolean. These are candidate field names, not an adopted consumer-contract change. Any calculability flag should be computed by deterministic code from validated quantity/measure semantics and the chosen price basis, not asserted by the LLM. Calculating a price per kilogram or litre does not establish product equivalence; unknown discount allocation can still prevent a defensible net effective price. Weighted goods require their own explicit quantity basis rather than an assumed package size.

Illustrative examples only, not receipt observations or a proposed final schema:

| Literal description | Possible interpretation | Evidentiary limit |
| --- | --- | --- |
| `LECH ENT 1L` | Base product: milk; whole-milk interpretation; package content: 1 L. | Expansion is interpretation. No brand is established by this string. |
| `YOG MAR... 190G` | Yogurt and a candidate 190 g package interpretation. | `MAR...` cannot establish a brand. A retake may help if the photo cut off text, not if the printer abbreviated it. |

**3. Adoption needs measured usefulness and a feasible operating envelope.** No supplied measurement establishes Qwen/Instructor suitability, CPU latency, whole-host RAM fit or acceptance quality. A model name and parameter count do not answer these questions. Preserve the baseline contract until a separately authorized experiment provides comparative evidence and the owner decides what to change.

### Major unresolved risks

**Retakes must address recoverable problems.** The user wants significant ambiguity to request a better photo through the quality-score approach. Blur, glare and a missing ticket edge can be capture problems. An unprinted brand or package size may remain unknowable after any retake. The owner clarified that missing brand/package information alone must not discard an otherwise usable item or trigger a retake; it stays explicitly unknown. The remaining distinction to define is capture-remediable ambiguity versus missing source information/model uncertainty for other fields. A low aggregate score alone is not an actionable photography instruction, and the score is not a calibrated probability. Two-photo LLM comparison remains an isolated experiment, not an assumed recovery step.

**Waiting time includes more than inference.** Define whether 15–50 seconds means upload-to-result; the recommended evaluation boundary includes queueing, preprocessing and all retries, with each measured separately. Two simultaneous submissions do not require two inference workers, and one serial worker does not give both users the isolated service time. Queue admission behavior and the acceptable overload experience remain open. Instructor/schema-repair retries must not silently multiply queue/infrastructure retries; a later experiment should specify a total attempt/time budget.

**Product comparability needs explicit meaning.** Purchased quantity is the count/weight purchased; package content is the amount in one package; a normalized measure expresses compatible units; effective unit price is a derived accounting result. Two 500 g packages are not evidence of one 2 kg package. Never convert mass to volume without justified product-specific information. Category similarity does not establish SKU identity. Preserve printed quantity, price, amount and description independently of derived fields.

Ticket-level discounts and payment-form text do not determine item-level promotion allocation or payment eligibility (§5 and §8). Unknown allocation must not silently become proportional allocation. Geographic precision, brand tiers, category definitions and taxonomy versions remain unresolved. Convenience-sample receipts can describe their observations but do not establish population inflation or representative basket statistics.

**Privacy and provenance must coexist.** Preserve literal descriptions and evidence internally under consent, access and retention rules. Release only the approved privacy-filtered projection; do not introduce raw OCR, image crops, buyer identifiers or internal evidence access for agents. Derived labels and explanations also need privacy checks. Keep receipt content out of ordinary logs, traces and metric labels. The baseline's 30-day retention is provisional and legal assumptions remain unverified; this brief does not supply legal approval. After source deletion, model reprocessing cannot be assumed possible. Version lineage and retain baseline outputs rather than silently rewriting history.

**OCR is untrusted input, including for downstream agents.** Receipt text can contain instruction-like content. Proposed safeguards for a later experiment: isolate OCR as data, instruct the interpreter not to follow embedded commands, provide no tool/network authority to extraction, validate an allowlisted output shape and test hostile text explicitly. Delimiters and schema validation alone are not a guarantee against prompt injection. Agent consumers should treat receipt strings as quoted data, not executable instructions or authority to call tools. Test whether unsupported text can influence unrelated fields, leak internal content, or contaminate downstream prompts.

### Contradictions and proposed resolutions

| Tension | Proposed transform | Cost or limitation |
| --- | --- | --- |
| Useful expansion versus literal proof | Separate observation from interpretation; permit attribute-level unresolved results. | More provenance and consumer filtering; unknown-field policy still needed. |
| Reusing OCR versus independent corroboration | Split evaluation into values, associations and semantics; compare against the documented independent-image baseline. | Dependent OCR errors remain possible. |
| Retake for ambiguity versus absent source information | Classify capture defects separately from source underspecification. | Misclassification can waste user effort; no new gate is adopted. |

**Ideal result:** Agents obtain comparable, traceable observations without confusing printed evidence with inference, and users retake photos only when capture improvement can plausibly help. This is an evaluation direction, not a promise of zero hallucinations or zero false acceptance.

### Seven-lens review status and read evidence

All seven reviewers completed in fresh conversation contexts using `fork_turns="none"`. They received the same FeatureConcept and reading list, not one another's findings. Host instruction-file exclusion was not independently tested; fresh turns do not prove filesystem or instruction isolation. No reviewer was counted as clean merely for returning no blockers.

All reported reading the full ticket specification (lines 1–544, §§1–12), the M3 opening amendment (lines 1–3; only its amendment used as authority), ADR 0005 (lines 1–24), their supplied persona and the Codex integration guide. Some read commands exposed superseded M3 body text; reviewers explicitly excluded it from conclusions. No source implementation was inspected. Persona files were verified to exist before dispatch.

Persona root: `C:/Users/Usuario/.codex/plugins/cache/egm/egm/0.1.1/agents/`. Integration: `C:/Users/Usuario/.codex/plugins/cache/egm/egm/0.1.1/docs/codex.md`.

| Lens | Persona under that root | Status / batch | Reported evidence emphasis |
| --- | --- | --- | --- |
| `egm-design` | `design_critic.md` | Completed / 1 | §§2, 5–10: dependent evidence, trust separation, resource envelope. |
| `egm-codebase-details` | `codebase_details.md` | Completed / 1 | §§6, 8–11: association diagnostics, retry ownership, whole-system measurement. |
| `egm-zoom-out` | `zoom_out.md` | Completed / 2 | §§2–6, 8–10: isolate experimental questions; avoid premature infrastructure/analytics. |
| `egm-comprehension` | `comprehension.md` | Completed / 2 | §§6, 8–11: verification vocabulary, unknowns, retake actions and waiting interval. |
| `egm-implementation-readiness` | `implementation_readiness.md` | Completed / 3 | §§2, 5–6, 8–11 and ADR: compatibility, rollback and evaluation prerequisites. |
| `egm-structural` | `structural.md` | Completed / 3 | §§2, 5–6, 8–12: evidence semantics, taxonomy evolution and state-machine scope. |
| `egm-inventive-catalyst` | `inventive_catalyst.md` | Completed / 4 | §§2, 5–11: separate interpretation, segment evaluation and classify recoverable ambiguity. |

Reviews ran **2 + 2 + 2 + 1**, not seven simultaneously. The configured four-thread cap left two reviewer slots alongside the root and synthesizer. Each independent pair was launched before waiting, and every batch completed before the next. No retries were needed. All reported `skill_resolution: paths-injected`. These are concept critiques, not passed implementation tests or adoption approvals.

## Goals vs. Non-Goals

### In-scope goals and user constraints

- Explore reuse of PP-OCRv6 text with Qwen3.5-0.8B and Instructor for schema-validated JSON.
- Evaluate accurate values **and their associations**, not JSON validity alone.
- Explore the four requested product attributes while preserving literal evidence and identifying unsupported interpretations.
- Use the existing quality-score approach as the starting point for significant-ambiguity/retake evaluation.
- Examine CPU-only feasibility against the stated hardware, load and tentative waiting targets without claiming measured capacity.

### Non-goals for this authorization

- Implementation, replacement of current contracts, model downloads, installations, server launches, real receipt processing, remote execution, paid APIs or external data transfers.
- A mandatory exact SKU/EAN catalog, automatic brand-tier invention or assumed geographic precision.
- Four analytics products, representative inflation statistics, fiscal authenticity verification or guarantees about purchase identity.
- Adopting two-photo comparison, changing final ticket states, inventing calibration thresholds, or treating schema validity as semantic correctness.

## Alternatives Weighed

No experimental architecture below was rejected or approved by the owner during this review. The existing baseline remains authoritative until explicitly changed.

| Alternative | Reason to evaluate | Counterargument / status |
| --- | --- | --- |
| Keep PP-OCRv6 + independent GLM-OCR as documented | Preserves adopted contract and an independent image-reading path. | Viability/resource fit still needs evidence; retention does not mean it has been measured. Current baseline, not a new approval. |
| OCR text to Qwen with Instructor | Tests reuse of existing text and structured interpretation. | Shared transcription failures; layout/association and local-runtime fit unproven. Undecided experiment. |
| Keep extraction unchanged; evaluate separate item enrichment | Isolates product interpretation errors from extraction replacement. | Additional inference, provenance and versioning cost. Provisional first experiment recommendation, not adopted. |
| Deterministic normalization or a curated alias list for supported cases | Offers inspectable conversions and a comparison point for abbreviation handling. | Limited coverage and maintenance; not a proposal to replace extraction with receipt-format rules. Undecided. |
| Compare first and retaken photos with an LLM | Could test whether a second capture resolves specific errors. | Added compute, photo linkage and correlated mistakes; cannot recover unprinted facts. Separate undecided experiment. |
| Add an exact SKU/EAN catalog | Could support stronger identity when evidence exists. | Beyond the requested normalization level; no mandatory catalog is authorized. Not rejected as a future possibility. |

## Key Decisions & Staging for Next Steps

### Established boundaries

The owner authorized this brainstorm and Goldfish review, not implementation. Level-two normalization means the four named attributes, not exact SKU identity or legacy fiscal verification levels. Literal evidence must remain available internally; unsupported facts must not silently become verified. On 2026-11-19 the owner clarified that otherwise usable items must be retained with unchanged monetary observations and explicit `null` brand/package attributes when unknown, without guesses or a retake solely for missing detail. Existing acceptance checks still apply. Hardware/load/wait values remain targets. The enrichment block and calculability flag are schema proposals; recommendations below remain proposals.

### Decisions still needed

The brand/package unknown-field policy is now resolved as stated above. The next consequential decision is the **experiment boundary**: whether Qwen structures the OCR text as a candidate replacement for the adopted GLM-OCR extraction, or enriches items already associated by the current pipeline. This changes the evidence model, comparison design and compatibility requirements; neither architecture has been adopted.

Other open decisions: experiment boundary (replacement extraction versus separate enrichment), benchmark consent/composition, geography, category and brand-tier taxonomy, discount allocation/payment conditions, waiting-time boundary and overload behavior, thresholds, runtime/model compatibility and resource budget. Resolve these before a formal adoption design, without treating every decision as a requirement for this brief.

### Proposed evaluation sequence — requires separate authorization

1. **Define evidence semantics around the clarified unknown policy.** Retain otherwise usable items with unknown brand/package attributes as explicit `null`, preserving monetary observations. Specify attribute-level support, semantic hypotheses, association ground truth, other abstention reasons and deterministic calculability rules before freezing a candidate schema. Keep current consumer contracts unchanged for the comparison.
2. **Prepare a consented, privacy-controlled corpus.** Start from the documented 15-photo regression concept only if available and authorized; expand beyond a convenience sample for meaningful calibration. Annotate full item relationships and observed versus genuinely unknowable attributes. Include repeated amounts, multiline and cut-off descriptions, absent brands/measures, weighted goods, promotions, payment conditions, noisy and long receipts, and instruction-like OCR text. Split development/calibration data from untouched evaluation data; avoid near-duplicate leakage. Report sample sizes and uncertainty rather than inventing a universal corpus minimum.
3. **Separate experimental arms.** Compare the documented baseline, OCR-to-Qwen literal structuring, and enrichment of already-associated items. A deterministic supported-case normalizer can be a comparison point. Add two-photo comparison only as a separate question. Pin model/runtime/quantization, OCR, prompt, schema and taxonomy versions; verify official model and Instructor/runtime support before selecting an executable setup.
4. **Report precision, coverage and abstention together.** Measure value correctness; complete product–quantity–price–amount associations; promotion/payment relationships where annotated; each normalization attribute; unsupported assertions; schema-valid output at first/final attempt; and false-accepted tickets/items. Define precision as correct assertions among emitted assertions, coverage/recall against annotated recoverable facts or relationships, and abstention as intentionally unresolved outputs, with explicit denominators. Distinguish absent source facts from missed recoverable facts. Report rejection/retake rates and recovery after retake. Compare quality versus coverage across candidate score settings, not one attractive average. Choose acceptable tradeoffs and thresholds with the owner after measurements; no numerical quality threshold is accepted here.
5. **Measure realistic CPU behavior.** Test the 4/8 GB and 2/3 vCPU candidates without a GPU, recording exact host/configuration. Run cold and warm cases, short and long receipts, one submission and a two-submission burst through the serial queue first. Measure upload-to-result, queue wait, every stage, retries, input/output token counts, timeouts, truncation, schema-repair failures and whole-host peak memory, including model server, OCR worker, Postgres and system headroom. Bound total attempts, input/output length and elapsed time in the proposed experiment. Report actual observations and enough repetitions for any percentile claim; a small run supports median/max observations, not a capacity guarantee.
6. **Decide whether further design is justified.** Review association quality, unsupported inference, privacy/injection failures, coverage/abstention and end-to-end resource results together. A structurally valid result or a fast isolated inference is insufficient. Only an explicit later decision may amend the normative specification, schema meanings, rollout/backfill policy or runtime. Evidence expiry limits future reprocessing; preserve baseline records and version experimental results rather than assuming historical backfills are possible.

**Next step:** Owner review of the clarified null policy, the proposed enrichment/price-calculability distinction and the experiment boundary. No experiment or implementation has been launched. The clarification was incorporated after the seven-lens review and has not been independently re-reviewed.

### Authorized synthetic experiment — 2026-11-19

The owner subsequently authorized initial Qwen tests, isolated local setup, official-source downloads and synthetic data only, without adopting a production replacement. The unavailable configured explorer model was replaced by `gpt-6.1-sol` with high reasoning after explicit owner authorization. The original concept review above remains a historical snapshot; this later experiment does not imply Goldfish re-review or adoption.

The standalone [Qwen experiment](spikes/qwen-text/README.md) produced 7/7 structurally valid JSON responses but 0/7 complete fixture passes in each of two diagnostic configurations. Some exact-check failures concern decimal formatting; material failures include fabricated zeros for unreadable amounts, product/quantity mistakes and OCR-instruction contamination of enrichment. See [results and limitations](spikes/qwen-text/RESULTS.md). No GLM-OCR replacement, real receipt processing or VM/end-to-end latency claim was made. The next decision is whether to authorize a narrower follow-up experiment; current extraction remains unchanged.

### Authorized literal-only follow-up — 2026-11-19

The owner then authorized the proposed narrower test: literal extraction without enrichment, existing deterministic monetary normalization, known cases for development, and new synthetic cases after freezing the prompt. [The follow-up](spikes/qwen-text/LITERAL-RESULTS.md) reused unchanged domain helpers through an offline bridge. All 16 deterministic controls pass, but full fixture passes remain 0/7 for development and 0/7 for the fresh challenge set; 9/14 requests reached the output limit. The normalization architecture is testable, but this Qwen configuration still does not justify production replacement. No new model/dependency downloads, real receipts or application changes occurred. No further model/prompt iteration is authorized by these completed tests.

### Authorized model comparison — 2026-11-20

The owner subsequently authorized Qwen3.5-2B from official sources with the same local synthetic literal task, rather than another prompt revision. The official Ollama Q8_0 model was downloaded outside Git and hash-verified. [Comparison preparation](spikes/qwen-text/QWEN2B-RESULTS.md) preserves the existing prompt/schema/evaluator and records a new model-specific freeze; all 21 controls pass. No 2B inference occurred: host preflight found approximately 1.75 GiB available RAM and refused startup below a conservative 4 GiB safety margin. This is a local-headroom blocker, not evidence of model requirements or failure. The next step is to free host memory and resume the already-authorized comparison; current extraction remains unchanged.

After the owner requested a retry, the headroom guard passed and the same-config 2B comparison completed. It produced 7/7 complete responses in both splits, with 3/7 strict development passes and 5/7 reused-challenge passes, versus 0/7 in both historical 0.8B splits. The current challenge median was 22.990 seconds, excluding OCR/queue; sampled server RSS was about 2.13 GiB, not peak/whole-pipeline RAM. Material numeric-role errors remain, alongside omitted package text and unreadable-marker/null-contract violations. Existing normalization turns nonnumeric markers into null but cannot detect every incorrect numeric role. These are known synthetic comparisons, not representative accuracy or adoption approval. No prompt tuning, production replacement or new data experiment was performed.
