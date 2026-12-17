import { readFile } from "node:fs/promises";
import { expect, it } from "vitest";
import { bridgeCode, composeHomography3x3, createPythonBridge, IDENTITY_HOMOGRAPHY } from "../src/ingestion/bridge.js";
import { executeTicket } from "../src/ingestion/pipeline.js";
import { syntheticExtractionResult } from "./synthetic.js";

it("allows one resident OCR request and releases the slot after an infrastructure failure", async () => {
  let release!: () => void;
  const gate = new Promise<void>(resolve => { release = resolve; });
  const bridge = createPythonBridge({ python: "unused", modelsDir: "unused" }, async () => { await gate; throw new Error("ocr_timeout"); });
  const signal = AbortSignal.timeout(2000);
  const first = bridge.extractAndParse(new Uint8Array(), "AR", signal);
  await expect(bridge.extractAndParse(new Uint8Array(), "AR", signal)).rejects.toThrow("ocr_busy");
  release(); await expect(first).rejects.toThrow("ocr_timeout");
  await expect(bridge.extractAndParse(new Uint8Array(), "AR", signal)).rejects.toThrow("ocr_timeout");
  expect(bridgeCode(new Error("synthetic exception and local path"))).toBe("error_interno");
});

it("fails closed when Python is unavailable, without paths or receipt data", async () => {
  const bridge = createPythonBridge({ python: "tuki-nonexistent-python", modelsDir: "unused" });
  await expect(bridge.prepare(new Uint8Array([1]), AbortSignal.timeout(1000))).rejects.toThrow(/^ocr_unavailable$/);
  await bridge.close();
});

it("composes 3x3 homographies accurately for scaling and 90/180/270 auto-rotation", () => {
  expect(composeHomography3x3(IDENTITY_HOMOGRAPHY, IDENTITY_HOMOGRAPHY)).toEqual(IDENTITY_HOMOGRAPHY);
  // 2x scaling to original composed with 270 deg CW inverse (prepared 600x400):
  // x_prep = 599 - y_rot, y_prep = x_rot -> x_orig = 2 * (599 - y_rot), y_orig = 2 * x_rot.
  const scale2 = [2, 0, 0, 0, 2, 0, 0, 0, 1] as const;
  const rot270Inv = [0, -1, 599, 1, 0, 0, 0, 0, 1] as const;
  const h = composeHomography3x3(scale2, rot270Inv);
  const rx = 100, ry = 50;
  const w = h[6] * rx + h[7] * ry + h[8];
  const ox = (h[0] * rx + h[1] * ry + h[2]) / w;
  const oy = (h[3] * rx + h[4] * ry + h[5]) / w;
  expect(ox).toBe(2 * (599 - 50));
  expect(oy).toBe(2 * 100);
});

it("validates extractAndParse responses strictly including rotation degrees and character sub-boxes", async () => {
  const valid = syntheticExtractionResult({
    lines: [{
      line_id: "L1",
      text: "TOTAL 100,00",
      score: 0.99,
      box: [[0, 0], [200, 0], [200, 20], [0, 20]],
      characters: [
        { start: 0, end: 5, box: [[0, 0], [80, 0], [80, 20], [0, 20]] },
        { start: 6, end: 12, box: [[120, 0], [200, 0], [200, 20], [120, 20]] },
      ],
    }],
  });
  const okBridge = createPythonBridge({ python: "unused", modelsDir: "unused" }, async () => valid);
  const parsed = await okBridge.extractAndParse(new Uint8Array([1]), "AR", AbortSignal.timeout(1000));
  expect(parsed.lines[0]?.characters).toHaveLength(2);

  const badRot = createPythonBridge({ python: "unused", modelsDir: "unused" }, async () => ({ ...valid, rotationAppliedDeg: 45 }));
  await expect(badRot.extractAndParse(new Uint8Array([1]), "AR", AbortSignal.timeout(1000))).rejects.toThrow("invalid_ocr_result");

  const badChars = createPythonBridge({ python: "unused", modelsDir: "unused" }, async () => ({
    ...valid,
    lines: [{ ...valid.lines[0]!, characters: [{ start: 10, end: 5, box: [[0, 0], [1, 0], [1, 1], [0, 1]] }] }],
  }));
  await expect(badChars.extractAndParse(new Uint8Array([1]), "AR", AbortSignal.timeout(1000))).rejects.toThrow("invalid_ocr_result");
});

const livePython = process.env.OCR_LIVE_PYTHON;
const liveModels = process.env.OCR_LIVE_MODELS_DIR;
it.skipIf(!livePython || !liveModels)("executes real offline worker_cli.py + pinned ONNX models end-to-end through executeTicket", async () => {
  const png = await readFile(new URL("../../contributor-web/public/samples/legible.png", import.meta.url));
  const bridge = createPythonBridge({ python: livePython!, modelsDir: liveModels!, minSide: 400, minSharpness: 50, threads: 2 });
  const stages: string[] = [];
  try {
    const result = await executeTicket({
      ticketId: "live-smoke-legible",
      country: "AR",
      image: new Uint8Array(png),
      today: "2026-12-16",
      hmacKey: new TextEncoder().encode("synthetic-live-smoke-key-32-bytes-minimum"),
      bridge,
      signal: AbortSignal.timeout(30_000),
      async persist(artifact) { stages.push(artifact.stage); },
    });
    expect(stages).toEqual(["E2", "E4", "E5", "E6_E9"]);
    expect(result.estado).toBe("Aceptado");
    if (!("versiones" in result)) throw new Error("expected accepted pipeline result");
    expect(result.versiones.pipeline).toBe("2.0.0");
    expect("ocr_runtime" in result.versiones && result.versiones.ocr_runtime).toContain("rapidocr==");
    expect(result.validaciones.find(v => v.id === "V4")?.resultado).toBe("ok");
    expect(result.dataset).not.toBeNull();
  } finally {
    await bridge.close();
  }
}, 40_000);
