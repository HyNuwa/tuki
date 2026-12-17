import type { PipelineConfig, Subscores } from "./config.js";
import { defaultPipelineConfig } from "./config.js";
import { isScoredNumericPath } from "./normalize.js";
import type { CountryModule, OcrLine, Tier0BlockingReason, Tier0Diagnostics } from "./types.js";
import type { ValidationResult } from "./validate.js";
export type RejectionReason = keyof Subscores | "incompleto" | "total_no_concilia" | Tier0BlockingReason;
export type ScoreResult = { puntaje: number; subpuntajes: Subscores; umbral: number } & (
  | { estado: "Aceptado"; motivo: null }
  | { estado: "Rechazado"; motivo: RejectionReason }
);
const subscoreOrder = ["evidencia", "cobertura", "consistencia", "completitud", "legibilidad"] as const;
const proportion = (count: number, total: number) => total ? count / total : 0;

function tier0BlockingReason(tier0?: Tier0Diagnostics): Tier0BlockingReason | null {
  if (!tier0) return null;
  if (tier0.es_solo_pago || tier0.estado === "rejected_non_purchase") return "no_es_compra";
  if (tier0.descuentos_detalle.some(d => d.contabilidad === "unknown")) return "descuento_ambiguo";
  if (tier0.motivos_abstencion.length > 0) return tier0.motivos_abstencion[0]!;
  if (tier0.estado !== "accepted") return "secuencia_invalida";
  return null;
}

export function scoreTicket(
  validation: ValidationResult,
  lines: readonly OcrLine[],
  country: CountryModule,
  config: PipelineConfig = defaultPipelineConfig,
  tier0?: Tier0Diagnostics,
): ScoreResult {
  const weights = subscoreOrder.map(key => config.weights[key]);
  if (weights.some(weight => !Number.isFinite(weight) || weight < 0) || Math.abs(weights.reduce((a, b) => a + b, 0) - 1) > 1e-9 || ![config.acceptanceThreshold, config.unverifiedTotalCap].every(value => Number.isFinite(value) && value >= 0 && value <= 1)) throw new TypeError("invalid_score_config");
  const { ticket, validaciones } = validation;
  const fields = Object.entries(ticket.campos);
  const numeric = fields.filter(([path, field]) => isScoredNumericPath(path) && field.raw.trim());
  // Fiscal identifiers are informational even if an OCR line resembles an amount.
  const lineIds = new Set(lines.map(line => line.line_id));
  const associated = new Set(fields.filter(([path]) => path !== "comercio.id_fiscal").flatMap(([, field]) => field.line_ids));
  if (tier0) {
    for (const disc of tier0.descuentos_detalle) {
      for (const id of disc.line_ids) {
        if (lineIds.has(id)) associated.add(id);
      }
    }
  }
  const monetaryLines = lines.filter(line => country.contiene_importe(line.text));
  const totalConsistent = validaciones.some(check => check.id === "V4" && check.resultado === "ok") ? 1 : 0;
  const completenessPaths = ["comprobante.fecha", "totales.total", "comercio.razon_social"];
  for (let index = 0; index < ticket.cantidad_items; index++) completenessPaths.push(`items.${index}.descripcion`, `items.${index}.importe`);
  const subpuntajes: Subscores = {
    evidencia: proportion(numeric.filter(([, field]) => field.estado === "verificado").length, numeric.length),
    cobertura: proportion(monetaryLines.filter(line => associated.has(line.line_id)).length, monetaryLines.length),
    // ADR 0007: V3 is strictly diagnostic (legitimate package-level rounding never penalizes score); V4 drives consistency.
    consistencia: totalConsistent,
    completitud: proportion(completenessPaths.filter(path => ticket.campos[path]?.valor !== null && ticket.campos[path]?.valor !== undefined).length, completenessPaths.length),
    legibilidad: proportion(lines.reduce((sum, line) => sum + (Number.isFinite(line.score) ? Math.max(0, Math.min(1, line.score)) : 0), 0), lines.length),
  };
  const weighted = subscoreOrder.reduce((sum, key) => sum + subpuntajes[key] * config.weights[key], 0);
  const verifiedTotal = validaciones.some(check => check.id === "V6" && check.resultado === "ok");
  const puntaje = Math.min(Math.round((weighted + Number.EPSILON) * 100) / 100, verifiedTotal ? 1 : config.unverifiedTotalCap);
  const complete = validaciones.some(check => check.id === "V5" && check.resultado === "ok");
  const tier0Blocker = tier0BlockingReason(tier0);
  const lowest = subscoreOrder.reduce((current, key) => subpuntajes[key] < subpuntajes[current] ? key : current);
  const summary = { puntaje, subpuntajes, umbral: config.acceptanceThreshold };
  if (tier0Blocker !== null) return { ...summary, estado: "Rechazado", motivo: tier0Blocker };
  if (!complete) return { ...summary, estado: "Rechazado", motivo: "incompleto" };
  if (!verifiedTotal) return { ...summary, estado: "Rechazado", motivo: lowest };
  if (totalConsistent !== 1) return { ...summary, estado: "Rechazado", motivo: "total_no_concilia" };
  if (puntaje < config.acceptanceThreshold) return { ...summary, estado: "Rechazado", motivo: lowest };
  return { ...summary, estado: "Aceptado", motivo: null };
}
