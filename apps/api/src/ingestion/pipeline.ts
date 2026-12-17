import { createHash } from "node:crypto";
import {
  countryModules,
  defaultPipelineConfig,
  parseTier0Extraction,
  processTicket,
  processingError,
  type ImageGeometry,
  type LogicalTicket,
  type OcrLine,
  type PipelineConfig,
  type PipelineResult,
  type ProcessingError,
} from "@tuki/domain";
import {
  composeHomography3x3,
  ContentFailure,
  IDENTITY_HOMOGRAPHY,
  type OcrBridge,
  type PreparedImage,
  type RotationDegrees,
} from "./bridge.js";
import { DEFAULT_OCR_TIMEOUT_MS } from "./timeouts.js";

export type E4ArtifactEvidence = {
  lines: OcrLine[];
  geometry: ImageGeometry;
  rotationAppliedDeg: RotationDegrees;
  ocrRuntime: string;
  ocrModels: string;
  workingRamBytes: number | null;
  peakRamBytes: number | null;
};

export type PipelineArtifacts =
  | { stage: "E2"; prepared: PreparedImage }
  | { stage: "E4"; evidence: E4ArtifactEvidence; durationMs: number }
  | { stage: "E5"; raw: string; attempt: number; complete: boolean; reason: string | null; model: string; durationMs: number; versions: Record<string, unknown> }
  | { stage: "E6_E9"; durationMs: number; durations: Record<string, number> };

export type ExecuteInput = {
  ticketId: string;
  country: string;
  image: Uint8Array;
  today: string;
  hmacKey: Uint8Array;
  bridge: OcrBridge;
  signal: AbortSignal;
  config?: PipelineConfig;
  minOcrConfidence?: number;
  existingTickets?: readonly LogicalTicket[];
  preparationTimeoutMs?: number;
  persist(artifact: PipelineArtifacts): Promise<void>;
};

/** E1-E5 offline worker orchestration (ADR 0007). E6-E9 and dataset privacy stay exclusively in domain. */
export async function executeTicket(input: ExecuteInput): Promise<PipelineResult | ProcessingError> {
  const { signal, bridge } = input;
  const country = Object.hasOwn(countryModules, input.country) ? countryModules[input.country] : undefined;
  if (!country) return processingError(input.ticketId, input.country, "pais_no_soportado");
  try {
    signal.throwIfAborted();
    const minConfidence = input.minOcrConfidence ?? 0.6;
    const workerSignal = AbortSignal.any([signal, AbortSignal.timeout(input.preparationTimeoutMs ?? DEFAULT_OCR_TIMEOUT_MS)]);
    const prepared = await bridge.prepare(input.image, workerSignal);
    workerSignal.throwIfAborted();
    signal.throwIfAborted();
    await input.persist({ stage: "E2", prepared });

    const extracted = await bridge.extractAndParse(prepared.image, input.country, workerSignal, minConfidence);
    workerSignal.throwIfAborted();
    signal.throwIfAborted();

    const baseToOriginal = prepared.geometry.toOriginal ?? IDENTITY_HOMOGRAPHY;
    const composedGeometry: ImageGeometry = {
      width: prepared.geometry.width,
      height: prepared.geometry.height,
      toOriginal: composeHomography3x3(baseToOriginal, extracted.rotationToPrepared),
    };

    await input.persist({
      stage: "E4",
      evidence: {
        lines: extracted.lines,
        geometry: composedGeometry,
        rotationAppliedDeg: extracted.rotationAppliedDeg,
        ocrRuntime: extracted.ocrRuntime,
        ocrModels: extracted.ocrModels,
        workingRamBytes: extracted.workingRamBytes,
        peakRamBytes: extracted.peakRamBytes,
      },
      durationMs: extracted.durations.E4,
    });

    if (!extracted.lines.length || extracted.lines.reduce((sum, line) => sum + line.score, 0) / extracted.lines.length < minConfidence) {
      return processingError(input.ticketId, input.country, "texto_ilegible");
    }

    const raw = typeof extracted.extraction === "string"
      ? extracted.extraction
      : JSON.stringify(extracted.extraction);
    const parsedEnvelope = parseTier0Extraction(raw);
    const e5Versions = {
      ocr_runtime: extracted.ocrRuntime,
      ocr_modelos: extracted.ocrModels,
      parser: extracted.parserVersion,
    };

    // Always persist the untouched E5 JSON envelope (covered by the 30-day retention purge).
    await input.persist({
      stage: "E5",
      raw,
      attempt: 1,
      complete: parsedEnvelope.success,
      reason: parsedEnvelope.success ? null : "invalid_envelope",
      model: extracted.parserVersion,
      durationMs: extracted.durations.E5,
      versions: e5Versions,
    });

    if (!parsedEnvelope.success) {
      return processingError(input.ticketId, input.country, "extraccion_invalida");
    }

    const config = input.config ?? defaultPipelineConfig;
    const beginDomain = performance.now();
    const starts: Record<string, number> = {};
    const durations: Record<string, number> = {};
    const result = await processTicket({
      ticket_id: input.ticketId,
      pais: input.country,
      extraction: raw,
      lines: extracted.lines,
      geometry: composedGeometry,
      today: input.today,
      hmacKey: input.hmacKey,
      qr: prepared.qrPayloads.map(payload => country.leer_qr(payload)).find(qr => qr !== null) ?? null,
      existingTickets: input.existingTickets ?? [],
      rotacion_aplicada_deg: extracted.rotationAppliedDeg,
      versions: {
        pipeline: "2.0.0",
        ocr_runtime: extracted.ocrRuntime,
        ocr_modelos: extracted.ocrModels,
        parser: extracted.parserVersion,
        pesos: `sha256:${createHash("sha256").update(JSON.stringify(config)).digest("hex")}`,
      },
    }, countryModules, config, {
      now: () => performance.now(),
      observe(event) {
        if (event.phase === "start") starts[event.stage] = event.at;
        else durations[event.stage] = event.at - starts[event.stage]!;
      },
    });
    signal.throwIfAborted();
    await input.persist({ stage: "E6_E9", durationMs: performance.now() - beginDomain, durations });
    return result;
  } catch (error) {
    if (error instanceof ContentFailure) return processingError(input.ticketId, input.country, error.reason);
    throw error;
  }
}
