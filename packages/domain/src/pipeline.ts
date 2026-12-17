import { createDatasetRecord, type DatasetRecord } from "./dataset.js";
import type { PipelineConfig } from "./config.js";
import { defaultPipelineConfig } from "./config.js";
import { scoreTicket, type ScoreResult } from "./score.js";
import { argentina } from "./countries/ar.js";
import { anchorTicket } from "./anchor.js";
import { normalizeTicket } from "./normalize.js";
import { parseTicketJson, parseTier0Extraction, validateTicketV1, validateTier0Envelope, type TicketV1 } from "./schema.js";
import type { AnchoredTicket, CountryModule, ImageGeometry, OcrLine, Tier0Diagnostics, Tier0Discount } from "./types.js";
import { validateTicket, type ValidationContext, type ValidationResult } from "./validate.js";
export const stateLabels = { accepted: "Aceptado", rejected: "Rechazado", processing_error: "Error de procesamiento" } as const;
export type ContributionState = keyof typeof stateLabels;
export type TicketState = typeof stateLabels[ContributionState];
export const isState = (value: string): value is ContributionState => Object.hasOwn(stateLabels, value);
export type ProcessingErrorReason = "archivo_invalido" | "pais_no_soportado" | "imagen_ilegible" | "texto_ilegible" | "extraccion_invalida" | "error_interno";
export type ProcessingError = { ticket_id: string; pais: string; estado: "Error de procesamiento"; motivo: ProcessingErrorReason; puntaje: null; dataset: null };
export type LegacyPipelineVersions = { pipeline: string; pp_ocr: string; glm_ocr: string; prompt: string; pesos: string };
export type Tier0PipelineVersions = { pipeline: string; ocr_runtime: string; ocr_modelos: string; parser: string; pesos: string };
export type PipelineVersions = LegacyPipelineVersions | Tier0PipelineVersions;
export type PipelineInput = ValidationContext & {
  ticket_id: string; pais: string; extraction: unknown; lines: readonly OcrLine[]; geometry: ImageGeometry; hmacKey: Uint8Array;
  versions: PipelineVersions; rotacion_aplicada_deg?: number;
};
export type PipelineResult = ScoreResult & {
  ticket_id: string; pais: string; moneda: string;
  versiones: PipelineVersions & { esquema: "ticket.v1"; modulo_pais: string };
  campos: AnchoredTicket["campos"];
  items: Record<string, AnchoredTicket["campos"][string]>[];
  descuentos_detalle?: readonly Tier0Discount[];
  validaciones: ValidationResult["validaciones"];
  metadatos: { id_fiscal: AnchoredTicket["id_fiscal"]; id_fiscal_valido: boolean | null; qr: ValidationContext["qr"]; qr_coincide: boolean | null; rotacion_aplicada_deg?: number };
  marcas: string[]; texto_no_interpretado: OcrLine[]; dataset: DatasetRecord | null;
};
export function processingError(ticketId: string, country: string, reason: ProcessingErrorReason): ProcessingError { return { ticket_id: ticketId, pais: country, estado: "Error de procesamiento", motivo: reason, puntaje: null, dataset: null }; }
export const countryModules: Readonly<Record<string, CountryModule>> = Object.freeze({ [argentina.codigo]: argentina });
export type PipelineInstrumentation = {
  now(): number;
  observe(event: { stage: "E6" | "E7" | "E8" | "E9"; phase: "start" | "end"; at: number }): void;
};

function unpackExtraction(raw: unknown): { ticket: TicketV1; tier0?: Tier0Diagnostics } | null {
  if (typeof raw === "string") {
    const env = parseTier0Extraction(raw);
    if (env.success) return { ticket: env.data.ticket, tier0: env.data.tier0 };
    const plain = parseTicketJson(raw);
    return plain.success ? { ticket: plain.data } : null;
  }
  const env = validateTier0Envelope(raw);
  if (env.success) return { ticket: env.data.ticket, tier0: env.data.tier0 };
  const plain = validateTicketV1(raw);
  return plain.success ? { ticket: plain.data } : null;
}

/** Pure assembly boundary. The caller owns E0-E5, artifact persistence and retries. */
export async function processTicket(input: PipelineInput, countries: Readonly<Record<string, CountryModule>> = countryModules, config: PipelineConfig = defaultPipelineConfig, instrumentation?: PipelineInstrumentation): Promise<PipelineResult | ProcessingError> {
  if (!Object.hasOwn(countries, input.pais)) return processingError(input.ticket_id, input.pais, "pais_no_soportado");
  const country = countries[input.pais]!;
  const unpacked = unpackExtraction(input.extraction);
  if (!unpacked) return processingError(input.ticket_id, input.pais, "extraccion_invalida");
  const tier0 = input.tier0 ?? unpacked.tier0;
  const mark = (stage: "E6" | "E7" | "E8" | "E9", phase: "start" | "end") => {
    if (instrumentation) instrumentation.observe({ stage, phase, at: instrumentation.now() });
  };
  mark("E6", "start");
  const normalized = normalizeTicket(unpacked.ticket, country);
  mark("E6", "end"); mark("E7", "start");
  const anchored = anchorTicket(normalized, input.lines, country, input.geometry, config.anchoring);
  mark("E7", "end"); mark("E8", "start");
  const validation = validateTicket(anchored, country, { ...input, ...(tier0 ? { tier0 } : {}) }, config);
  mark("E8", "end"); mark("E9", "start");
  const score = scoreTicket(validation, input.lines, country, config, tier0);
  const dataset = await createDatasetRecord(input.ticket_id, validation, score, country, input.hmacKey);
  const { ticket } = validation;
  const result: PipelineResult = {
    ...score, ticket_id: input.ticket_id, pais: ticket.pais, moneda: ticket.moneda,
    versiones: { ...input.versions, esquema: "ticket.v1", modulo_pais: `${country.codigo} ${country.version}` },
    campos: ticket.campos,
    items: Array.from({ length: ticket.cantidad_items }, (_, index) => Object.fromEntries(["descripcion", "cantidad", "precio_unitario", "importe"].map(name => [name, ticket.campos[`items.${index}.${name}`]!]))),
    ...(tier0 ? { descuentos_detalle: tier0.descuentos_detalle } : {}),
    validaciones: validation.validaciones,
    metadatos: {
      id_fiscal: ticket.id_fiscal, id_fiscal_valido: validation.id_fiscal_valido, qr: input.qr ?? null, qr_coincide: validation.qr_coincide,
      ...(input.rotacion_aplicada_deg !== undefined ? { rotacion_aplicada_deg: input.rotacion_aplicada_deg } : {}),
    },
    marcas: dataset?.marcas ?? validation.marcas, texto_no_interpretado: ticket.texto_no_interpretado, dataset,
  };
  mark("E9", "end");
  return result;
}
