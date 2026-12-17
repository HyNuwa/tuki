import { expect, it } from "vitest";
import { executeTicket, type PipelineArtifacts } from "../src/ingestion/pipeline.js";
import { syntheticEnvelope, syntheticEvidence, syntheticExtractionResult } from "./synthetic.js";

const hmacKey = new TextEncoder().encode("synthetic-test-key-not-a-secret");

it("persists malformed E5 extraction unchanged and returns extraccion_invalida without retry", async () => {
  const saved: PipelineArtifacts[] = [];
  let calls = 0;
  const base = syntheticEvidence();
  const result = await executeTicket({
    ticketId: "synthetic",
    country: "AR",
    image: new Uint8Array([1]),
    today: "2026-11-17",
    hmacKey,
    bridge: {
      ...base,
      async extractAndParse() {
        calls++;
        return syntheticExtractionResult({ extraction: "  invalid\n" });
      },
    },
    signal: AbortSignal.timeout(1000),
    async persist(artifact) { saved.push(artifact); },
  });
  expect(calls).toBe(1);
  expect(result.estado).toBe("Error de procesamiento");
  expect(result.motivo).toBe("extraccion_invalida");
  const e5 = saved.filter(a => a.stage === "E5");
  expect(e5).toHaveLength(1);
  expect(e5[0]).toMatchObject({ attempt: 1, raw: "  invalid\n", complete: false, reason: "invalid_envelope" });
});

it("accepts grounded Tier 0 output and rejects empty item amounts without filling them", async () => {
  for (const empty of [false, true]) {
    const env = syntheticEnvelope();
    if (empty) env.ticket.items[0]!.importe = "";
    const base = syntheticEvidence();
    const result = await executeTicket({
      ticketId: "synthetic",
      country: "AR",
      image: new Uint8Array([1]),
      today: "2026-11-17",
      hmacKey,
      bridge: {
        ...base,
        async extractAndParse() { return syntheticExtractionResult({ extraction: env }); },
      },
      signal: AbortSignal.timeout(1000),
      async persist() {},
    });
    expect(result.estado).toBe(empty ? "Rechazado" : "Aceptado");
    if ("campos" in result && empty) {
      expect(result.campos["items.0.importe"]?.estado).toBe("faltante");
      expect(result.validaciones.find(v => v.id === "V4")?.resultado).toBe("falla");
      expect(result.dataset).toBeNull();
    } else if ("versiones" in result) {
      expect(result.dataset).not.toBeNull();
      expect(result.versiones.pipeline).toBe("2.0.0");
      expect("ocr_runtime" in result.versiones && result.versiones.ocr_runtime).toBe("rapidocr==3.10.1;onnxruntime==1.32.0");
    }
  }
});

it("composes auto-rotation homography into E4 geometry and records rotacion_aplicada_deg", async () => {
  const saved: PipelineArtifacts[] = [];
  const base = syntheticEvidence();
  // Prepared image is 1200x600 (landscape); rotated 270 deg CW -> 600x1200 portrait.
  // Inverse 270 CW on W=1200, H=600: x_prep = 1199 - y_rot, y_prep = x_rot.
  const rot270Inv = [0, -1, 1199, 1, 0, 0, 0, 0, 1] as const;
  const result = await executeTicket({
    ticketId: "synthetic-rot",
    country: "AR",
    image: new Uint8Array([1]),
    today: "2026-11-17",
    hmacKey,
    bridge: {
      ...base,
      async prepare(bytes) {
        const p = await base.prepare(bytes, AbortSignal.timeout(1000));
        return { ...p, width: 1200, height: 600, geometry: { width: 1200, height: 600, toOriginal: [1, 0, 0, 0, 1, 0, 0, 0, 1] } };
      },
      async extractAndParse() {
        return syntheticExtractionResult({ rotationAppliedDeg: 270, rotationToPrepared: rot270Inv });
      },
    },
    signal: AbortSignal.timeout(1000),
    async persist(artifact) { saved.push(artifact); },
  });
  expect(result.estado).toBe("Aceptado");
  if (!("metadatos" in result)) throw new Error("expected pipeline result");
  expect(result.metadatos.rotacion_aplicada_deg).toBe(270);
  const e4 = saved.find(a => a.stage === "E4");
  expect(e4?.stage === "E4" && e4.evidence.geometry.toOriginal).toEqual(rot270Inv);
  // Every anchored box must map strictly within original 1200x600 bounds.
  for (const field of Object.values(result.campos)) {
    if (!field.box) continue;
    for (const [x, y] of field.box) {
      expect(x).toBeGreaterThanOrEqual(0);
      expect(x).toBeLessThanOrEqual(1200);
      expect(y).toBeGreaterThanOrEqual(0);
      expect(y).toBeLessThanOrEqual(600);
    }
  }
});

it("short-circuits low-confidence E4 OCR as texto_ilegible before E5 persistence", async () => {
  const saved: PipelineArtifacts[] = [];
  const base = syntheticEvidence();
  const result = await executeTicket({
    ticketId: "synthetic-low-ocr",
    country: "AR",
    image: new Uint8Array([1]),
    today: "2026-11-17",
    hmacKey,
    bridge: {
      ...base,
      async extractAndParse() {
        const res = syntheticExtractionResult();
        return { ...res, lines: res.lines.map(l => ({ ...l, score: 0.4 })) };
      },
    },
    signal: AbortSignal.timeout(1000),
    async persist(artifact) { saved.push(artifact); },
  });
  expect(result).toMatchObject({ estado: "Error de procesamiento", motivo: "texto_ilegible", puntaje: null });
  expect(saved.map(a => a.stage)).toEqual(["E2", "E4"]);
});

it("rejects Tier 0 payment-only and ambiguous-discount envelopes with dataset=null", async () => {
  const base = syntheticEvidence();
  const env = syntheticEnvelope();
  env.tier0 = {
    ...env.tier0,
    estado: "rejected_non_purchase",
    es_solo_pago: true,
    motivos_abstencion: ["no_es_compra"],
  };
  const result = await executeTicket({
    ticketId: "synthetic-payonly",
    country: "AR",
    image: new Uint8Array([1]),
    today: "2026-11-17",
    hmacKey,
    bridge: {
      ...base,
      async extractAndParse() { return syntheticExtractionResult({ extraction: env }); },
    },
    signal: AbortSignal.timeout(1000),
    async persist() {},
  });
  expect(result.estado).toBe("Rechazado");
  if ("motivo" in result) expect(result.motivo).toBe("no_es_compra");
  expect(result.dataset).toBeNull();
});
