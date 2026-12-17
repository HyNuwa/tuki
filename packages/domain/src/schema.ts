import { TIER0_BLOCKING_REASONS, type DiscountAccounting, type Tier0BlockingReason, type Tier0Diagnostics } from "./types.js";

export const TICKET_SCHEMA_VERSION = "ticket.v1" as const;
export type TicketV1 = {
  comercio: { razon_social: string; id_fiscal: string; domicilio: string };
  comprobante: { tipo: string; letra: string; punto_venta: string; numero: string; fecha: string; hora: string; codigo_autorizacion: string };
  items: { descripcion: string; cantidad: string; precio_unitario: string; importe: string }[];
  totales: { subtotal: string; descuentos: string; impuestos: { nombre: string; importe: string }[]; total: string };
  pago: { forma: string };
};
export type Tier0Envelope = { ticket: TicketV1; tier0: Tier0Diagnostics };
export type SchemaResult = { success: true; data: TicketV1 } | { success: false; errors: string[] };
export type Tier0EnvelopeResult = { success: true; data: Tier0Envelope } | { success: false; errors: string[] };
const VALID_DISCOUNT_ACCOUNTING: ReadonlySet<string> = new Set<DiscountAccounting>(["deduct_from_items", "already_in_items", "informational", "unknown"]);
const VALID_TIER0_REASONS: ReadonlySet<string> = new Set<Tier0BlockingReason>(TIER0_BLOCKING_REASONS);
const VALID_TIER0_STATES: ReadonlySet<string> = new Set(["accepted", "needs_review", "rejected_non_purchase"]);
const ATOMIC_INT_RE = /^(?:0|[1-9]\d*)$/;
const shape = {
  comercio: { razon_social: "", id_fiscal: "", domicilio: "" },
  comprobante: { tipo: "", letra: "", punto_venta: "", numero: "", fecha: "", hora: "", codigo_autorizacion: "" },
  items: [{ descripcion: "", cantidad: "", precio_unitario: "", importe: "" }],
  totales: { subtotal: "", descuentos: "", impuestos: [{ nombre: "", importe: "" }], total: "" },
  pago: { forma: "" },
};

/** Strict, recursive validation; errors contain paths, never input contents. */
export function validateTicketV1(input: unknown): SchemaResult {
  const errors: string[] = [];
  function check(value: unknown, template: unknown, path: string): void {
    if (typeof template === "string") {
      if (typeof value !== "string") errors.push(path);
    } else if (Array.isArray(template)) {
      if (!Array.isArray(value)) errors.push(path);
      else for (let index = 0; index < value.length; index++) check(value[index], template[0], `${path}.${index}`);
    } else {
      if (typeof value !== "object" || value === null || Array.isArray(value)) { errors.push(path); return; }
      const expected = template as Record<string, unknown>;
      const object = value as Record<string, unknown>;
      if (Object.keys(object).length !== Object.keys(expected).length || Object.keys(object).some(key => !Object.hasOwn(expected, key))) errors.push(path);
      for (const key of Object.keys(expected)) {
        if (!Object.hasOwn(object, key)) errors.push(`${path}.${key}`);
        else check(object[key], expected[key], `${path}.${key}`);
      }
    }
  }
  check(input, shape, "ticket");
  return errors.length ? { success: false, errors } : { success: true, data: input as TicketV1 };
}

export function parseTicketJson(raw: string): SchemaResult {
  try { return validateTicketV1(JSON.parse(raw)); }
  catch { return { success: false, errors: ["json"] }; }
}

export function validateTier0Envelope(input: unknown): Tier0EnvelopeResult {
  if (!input || typeof input !== "object" || Array.isArray(input)) return { success: false, errors: ["envelope"] };
  const obj = input as Record<string, unknown>;
  const keys = Object.keys(obj);
  if (keys.length !== 2 || !Object.hasOwn(obj, "ticket") || !Object.hasOwn(obj, "tier0")) {
    return { success: false, errors: ["envelope"] };
  }
  const ticketRes = validateTicketV1(obj.ticket);
  if (!ticketRes.success) return { success: false, errors: ticketRes.errors };
  const t0 = obj.tier0;
  if (!t0 || typeof t0 !== "object" || Array.isArray(t0)) return { success: false, errors: ["tier0"] };
  const d = t0 as Record<string, unknown>;
  const errors: string[] = [];
  const expectedKeys = ["version", "estado", "es_solo_pago", "motivos_abstencion", "descuentos_detalle", "min_confianza_numerica"];
  if (Object.keys(d).length !== expectedKeys.length || expectedKeys.some(k => !Object.hasOwn(d, k))) errors.push("tier0");
  if (typeof d.version !== "string" || !d.version.trim()) errors.push("tier0.version");
  if (typeof d.estado !== "string" || !VALID_TIER0_STATES.has(d.estado)) errors.push("tier0.estado");
  if (typeof d.es_solo_pago !== "boolean") errors.push("tier0.es_solo_pago");
  if (d.min_confianza_numerica !== null && (typeof d.min_confianza_numerica !== "number" || !Number.isFinite(d.min_confianza_numerica) || d.min_confianza_numerica < 0 || d.min_confianza_numerica > 1)) {
    errors.push("tier0.min_confianza_numerica");
  }
  if (!Array.isArray(d.motivos_abstencion) || d.motivos_abstencion.some(r => typeof r !== "string" || !VALID_TIER0_REASONS.has(r))) {
    errors.push("tier0.motivos_abstencion");
  }
  if (!Array.isArray(d.descuentos_detalle)) {
    errors.push("tier0.descuentos_detalle");
  } else {
    for (let i = 0; i < d.descuentos_detalle.length; i++) {
      const entry = d.descuentos_detalle[i];
      if (!entry || typeof entry !== "object" || Array.isArray(entry)) { errors.push(`tier0.descuentos_detalle.${i}`); continue; }
      const rec = entry as Record<string, unknown>;
      if (rec.alcance !== "item" && rec.alcance !== "receipt") errors.push(`tier0.descuentos_detalle.${i}.alcance`);
      if (rec.alcance === "item") {
        if (typeof rec.item_index !== "number" || !Number.isInteger(rec.item_index) || rec.item_index < 0 || rec.item_index >= ticketRes.data.items.length) {
          errors.push(`tier0.descuentos_detalle.${i}.item_index`);
        }
      } else if (rec.item_index !== undefined) {
        errors.push(`tier0.descuentos_detalle.${i}.item_index`);
      }
      if (typeof rec.etiqueta !== "string") errors.push(`tier0.descuentos_detalle.${i}.etiqueta`);
      if (typeof rec.importe_raw !== "string") errors.push(`tier0.descuentos_detalle.${i}.importe_raw`);
      if (typeof rec.importe_atomico !== "string" || !ATOMIC_INT_RE.test(rec.importe_atomico)) errors.push(`tier0.descuentos_detalle.${i}.importe_atomico`);
      if (typeof rec.contabilidad !== "string" || !VALID_DISCOUNT_ACCOUNTING.has(rec.contabilidad)) errors.push(`tier0.descuentos_detalle.${i}.contabilidad`);
      if (!Array.isArray(rec.line_ids) || rec.line_ids.some(id => typeof id !== "string" || !id)) errors.push(`tier0.descuentos_detalle.${i}.line_ids`);
    }
  }
  return errors.length ? { success: false, errors } : { success: true, data: { ticket: ticketRes.data, tier0: d as Tier0Diagnostics } };
}

export function parseTier0Extraction(raw: string): Tier0EnvelopeResult {
  try { return validateTier0Envelope(JSON.parse(raw)); }
  catch { return { success: false, errors: ["json"] }; }
}
