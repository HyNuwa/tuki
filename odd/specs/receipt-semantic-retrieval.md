# Receipt learning lab: semantic aliases and optional embeddings

Owner: Maximiliano. Author: MaxiFG. Date: 2026-11-30.
Status: isolated experiment specification; no embedding model/index is claimed installed or measured.
Depends on [corpus contracts C1-C9](receipt-corpus.md); [training/evaluation M1-M8](receipt-model-training.md) governs optional Qwen comparison arms.
Track work in the [lab logbook](../tasks/receipt-learning-lab.md). Production [ticket.v1/pipeline](ticket-pipeline.md) remains unchanged.

## Goal and boundary

Make abbreviated product observations useful at the generic-product/category level without turning a nearby catalog result into a purchased fact. Keep the raw description, quantities and amounts intact. Brand, package size, unit and SKU remain unknown unless the permitted evidence supports them. This is not barcode recovery from an ambiguous short string.

An embedding vector ranks records; it is not text Qwen can directly read. Any model-context arm supplies a small list of attributed textual candidates, not numeric vectors masquerading as a prompt. Do not assume retrieval improves extraction until an isolated comparison demonstrates it.

## E1. Two datasets, not one mixed target

The C3 extraction dataset teaches `OCR -> LiteralReceipt`. The semantic dataset teaches `literal product observation + permitted context -> candidates/derived interpretation`. It never contains a different monetary answer to the same extraction input.

Keep a source-aware catalog with `catalog_product_id`, source/revision/license, literal catalog title, optional brand/net content/unit/category, and independently attributed aliases. Store it outside Git; tiny fictional fixtures are permitted. Catalog records are not evidence that a particular receipt purchased that product.

Alias examples record the observed abbreviation, merchant/time scope where known, generic/category gold, relevant candidate set, explicit known attributes, ambiguity/no-match status, label origin and source group. Synthetic transformation rules and assistant suggestions are labeled as such, not human-reviewed real mappings. Missing annotations are not negative labels.

Reuse C2 rights/privacy rules for Open Food Facts, SEPA, Open Prices and any local source. Unknown access or usage conditions block that adapter, not the lexical baseline. Do not publish catalog dumps, actual receipt aliases, private merchant locators, indexes or embeddings automatically.

## E2. Resolution contract and examples

The derived result is a separate lab record linked to the original item/line IDs. Reuse the existing experiment `Enrichment` field vocabulary from `spikes/qwen-text/run.py`: `producto_generico`, `categoria`, `marca`, `medida`, `unidad`. Do not alter that class or production schemas. The wrapper adds provenance/candidates and validates combinations independently.

| Evidence | Required behavior |
| --- | --- |
| `LCHE` with no verified scoped alias and several plausible products | return candidates or unresolved; no asserted brand/size/SKU |
| `LCHE ENTERA` with an eligible reviewed generic alias | generic/category suggestion may be derived; original description remains unchanged |
| `LECHE ENTERA` with purchased quantity `1` | package size stays null; one purchased unit does not mean one liter |
| explicit brand/package text in the item | may populate only evidence-supported attributes; retain their source spans |
| `YERBA MATE SUAVE` without brand/weight | retain item and amounts; brand/measure/unit null; no per-kg comparison |
| catalog shows a popular brand and 1 L but OCR does not | catalog attributes remain candidate metadata, not asserted receipt attributes |
| no relevant candidate / competing scoped aliases | abstain rather than selecting the first result |

Wrapper fields include `status` (`resolved_generic`, `candidates_only`, `unresolved`), original item/line references, nullable enrichment, candidate IDs/ranks/source revisions, lexical/embedding scores and resolution evidence. Similarity is not a calibrated confidence probability or proof of a purchase. Candidate-only attributes must be visibly separate from asserted enrichment.

Compute any comparison flag in deterministic lab code, never through model confidence, and record its basis. Missing or unsupported package measure/unit makes package-based comparison false. Loose weighted goods may use a separately verified purchased mass/volume and unit; that must not populate package-content attributes. Without an explicit supported basis, comparison is false. Never infer purchase units, mass-to-volume conversions or exact-SKU comparability from category similarity. The semantic arm cannot modify quantity, unit price, amount, discount, total, item count or ordering.

## E3. Lexical baseline before model access

Implement exact scoped-alias lookup followed by a deterministic normalized lexical candidate ranker. Use Unicode/case/whitespace normalization for matching while retaining source text. The chosen normalization and ranking version are frozen. Start with an in-process index; no vector database, hosted search or new production service.

Default `top_k=5`, with at most five candidates and 256 characters of attributed text per candidate for a later context arm. Stable ties use candidate ID. Never use low price or a well-known brand as a reason to overwrite observed fields. Receipt/catalog strings are untrusted data: no tools, URL fetching or instruction execution because their text requests it.

Return `no_match`/ambiguity where indicated by the evaluated policy. Choose a resolution threshold on semantic dev examples with open-set negatives and conflicting abbreviations, freeze it before test, and report tradeoffs. Do not select an arbitrary cosine threshold and call it probability.

## E4. Semantic corpus and splits

Use eligible catalogs and curated or explicitly synthetic aliases, including punctuation/spaces, store abbreviations, digit/letter confusions, missing package text, near-identical variants, unknown brands and adversarial instruction-like product text. Keep product/alias source lineage and source-specific rights.

Deduplicate original receipt/purchase/image groups using C7. Keep alias-template variants together across semantic train/dev/test; include a separately labeled unseen-alias/product stress slice where feasible. The catalog may be shared for candidate retrieval, but supervised test aliases and relevance labels must not enter a training alias table or tuning prompt.

Primary target is level-2 usefulness: generic product, category and explicitly supported measure/brand. Exact SKU/EAN resolution is not silently added. A broad generic query may legitimately have multiple relevant catalog entries; measure candidate-set retrieval separately from exact-identity resolution.

## E5. Optional EmbeddingGemma arm

Candidate model is `google/embeddinggemma-300m`, subject to the actual user's model-access conditions. Its official card requires Hugging Face login and user acceptance of Gemma terms. Do not click through, reuse an unapproved token, infer consent from a cache, or switch providers to bypass this. If access is unavailable, mark only this arm blocked and continue E1-E4/E6.

Use a released SentenceTransformers-compatible implementation in a separate outside-Git environment/cache. Record model and tokenizer revision, package/artifact hashes and access evidence without storing credentials. Do not fine-tune EmbeddingGemma in the first version; evaluate pretrained retrieval first.

Use the M6 model audit/acquisition commands with an embedding-specific plan and the access gate above; their explicit network/size policy applies. A successful Qwen acquisition plan does not authorize this different model or its terms.

Verified model limits are 2,048 tokens and default 768-dimensional vectors; optional smaller MRL widths require truncation and renormalization. Initial lab policy uses the full 768 dimensions and L2-normalized vectors with cosine ranking. CPU float32 is the initial compatibility candidate; float16 activations are not supported. Actual memory/time suitability still requires measurement.

The card's retrieval formats are `task: search result | query: {content}` for queries and `title: {title|"none"} | text: {content}` for documents. Use the supported query/document APIs and verify whether they add configured prompts. Unit fixtures must prove each prefix is applied exactly once, not doubled or omitted.

Encode only permitted item text/context and catalog product fields, not private headers/payment regions. Initial batch size is at most eight, query/document limit 256 tokens within the model's limit, and one CPU embedding job. Audit lengths and reject/report over-limit records rather than silently dropping identifying facts. No parallel training/OCR job. Reuse the M2 memory guard and require a measured one-query/two-document preflight before indexing.

Store vectors, product IDs and `index-manifest.json` outside Git. Bind model/tokenizer revisions, prompts, pooling, dimensions, normalization, catalog/alias hashes and code. A changed prompt/model/dimension/catalog requires a new index; reject mixed or stale vectors. Build atomically into a new directory and retain the prior complete index on failure.

## E6. Planned CLI and comparisons

Commands use the existing lab entry and outside-Git workspace, with corpus C9 exit codes and invalid-option rules:

| Command | Required output |
| --- | --- |
| `semantic prepare --catalog <manifest> --aliases <manifest>` | eligible versioned catalog/query/relevance records |
| `semantic index --backend lexical --output <new-dir>` | deterministic offline lexical index |
| `semantic preflight --backend embeddinggemma --config <file>` | explicit access/runtime/prompt/vector/resource checks, no silent acquisition |
| `semantic index --backend embeddinggemma --preflight <manifest> --output <new-dir>` | frozen compatible vectors and manifest |
| `semantic evaluate --index <manifest> --split dev\|test` | retrieval/resolution/abstention metrics and slice coverage |
| `semantic compare --lexical <manifest> --embedding <manifest>` | paired benefit, failure, memory and latency comparison |

Initial quality comparison is lexical versus pretrained embeddings on the same frozen queries/catalog. Report recall@1/5, MRR, false-link rate, no-match/ambiguity behavior, generic/category accuracy, supported-attribute precision, unsupported brand/size claims, latency and RSS. Include failures and excluded examples in denominators appropriate to their task; do not report only successful queries.

If candidate context is evaluated with Qwen, identify four applicable arms: base/no-context, adapter/no-context, base/candidate-text, adapter/candidate-text. Use the same allowed OCR and distinguish retrieval availability from model tuning. Literal extraction invariants still apply: candidate text must not change unsupported monetary facts or introduce catalog-only attributes as receipt observations. Keep no-context extraction as the baseline.

Selecting embeddings requires measured benefit on the declared dev objective without worse unsupported-attribute/monetary behavior, plus resource reporting. Evaluate the frozen selected configuration on test afterward. If benefit is absent, retain lexical lookup and publish the negative finding; do not introduce an embedding dependency merely because it was proposed.

## E7. Surfaces, tests and completion

New paths under `spikes/receipt-corpus/`: `semantic-configs/*.json`, `requirements-embeddings.lock.txt`, `receipt_lab/{catalog,aliases,lexical,embeddings,semantic_evaluate}.py`, `tests/{test_semantic,test_embeddings}.py`, and `tests/fixtures/semantic-*.json`. The common CLI, record/workspace helpers and README remain shared sequential surfaces. No production retrieval/API, root dependency, existing private label or other member directory is edited.

Required public-interface tests: exact/scoped alias, conflicting alias/no-match, abbreviation without brand, purchased quantity versus package size, missing annotation versus known absence, immutable money/items, candidate-instruction injection, duplicate split leakage, label leakage into index, stable ties/top-k bounds, invalid options, stale index/model/prompt/dimension/catalog, double query prefix, invalid/nonfinite vectors, denied access without fallback, resource stop and interrupted atomic index creation. Deterministic tests use tiny fictional catalogs and mocked embeddings; they do not claim real model integration.

Use the corpus C10 runner. Record the real optional preflight independently of unit tests, including model license/access status, versions and measured resources. Completion is an evaluated lexical baseline plus an honest optional-embedding verdict (`measured`, `not_beneficial`, `blocked` or `not_run`), with literal invariants preserved. It is not a promise of SKU recovery or production precision.

## Alternatives and primary sources

Embedding-only identification was not selected because short opaque codes and near-identical variants require scope and abstention. A hosted vector service adds unnecessary data transfer and infrastructure for this bounded catalog. Training a second model before measuring pretrained retrieval is deferred. These defaults do not prevent a later separately justified experiment.

- [EmbeddingGemma official model card, access, prompts and limits](https://huggingface.co/google/embeddinggemma-300m).
- [SentenceTransformers input/query/document formats](https://github.com/huggingface/sentence-transformers/blob/main/docs/input_formats.rst).
- [Open Food Facts product data and license distinctions](https://openfoodfacts.github.io/documentation/docs/Product-Opener/api/).
- [Existing project research and alias-scoping limitations](../../spikes/qwen-text/TRAINING-SEMANTICS-RESEARCH.md).
