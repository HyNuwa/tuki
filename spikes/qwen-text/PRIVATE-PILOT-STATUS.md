# Private receipt pilot: public progress summary

2026-11-30. This report publishes aggregate engineering progress only. Receipt images, raw OCR, human approvals, preparation scripts with per-document mappings, training examples and private filesystem locators are intentionally outside this public repository.

## Completed locally

- Seventeen consent-attested image snapshots were processed by the existing pinned PP-OCRv6 worker; all seventeen corrected-run invocations completed, producing 707 OCR regions.
- Human confirmations cover displayed item fields and totals on seven images, grouped into six purchase groups. They are not seven independent purchases.
- A private technical pilot contains seven conversational OCR-to-JSON examples and nine product rows. Grouped diagnostic partitions contain five training candidates, one development candidate and one test candidate. No partition is claimed representative or blind.
- Targets reuse the existing literal extraction schema. Field roles were aligned against source regions; subtotal/total values are not substituted for item amounts.
- Three unreliable numeric fields are explicit nulls in derived OCR targets, with original OCR and human-confirmed image values retained separately. Descriptions remain literal OCR, including recognition mistakes; product normalization/enrichment is not implemented by this pilot.
- Model inputs use audited, corpus-specific product/accounting span allowlists. This is bounded privacy minimization, not general-purpose PII detection or legal anonymization. Original private images, labels and approvals remain unchanged.
- Thirteen public-interface tests passed. Independent verification checked source lineage, retained spans, field-role bindings and seven negative mutation probes; the parent repeated a valid-bundle probe.

## Not accomplished or claimed

No Qwen fine-tuning, embedding-model inference, external training service, dataset publication, production replacement, full-context accuracy evaluation, deployment-capacity proof or concurrency benchmark was performed. The other ten images remain pending. Training compute, checkpoint/template setup and a larger independently labeled corpus are separate decisions.

The production design remains the existing PP-OCRv6 plus GLM-OCR pipeline. This private pilot is an isolated literal-text experiment; its tiny inspected cohort does not establish that Qwen3.5-0.8B is reliable for production receipt extraction.
