import { describe, expect, it } from "vitest";
import { anchorTicket } from "../src/anchor.js";
import { defaultPipelineConfig } from "../src/config.js";
import { argentina } from "../src/countries/ar.js";
import { createDatasetRecord } from "../src/dataset.js";
import { normalizeTicket } from "../src/normalize.js";
import { processTicket } from "../src/pipeline.js";
import { parseTier0Extraction } from "../src/schema.js";
import { scoreTicket } from "../src/score.js";
import type { Tier0Diagnostics } from "../src/types.js";
import { validateTicket } from "../src/validate.js";
import { geometry, line, lines, ticket } from "./synthetic.js";

function cleanTier0(overrides: Partial<Tier0Diagnostics> = {}): Tier0Diagnostics {
  return {
    version: "spatial-tier0.v1",
    estado: "accepted",
    es_solo_pago: false,
    motivos_abstencion: [],
    descuentos_detalle: [],
    min_confianza_numerica: 0.98,
    ...overrides,
  };
}

describe("ADR 0007 / ticket-pipeline rev. 2 domain gates", () => {
  it("AR 2.0.0 enforces zero-epsilon V4 by default and normalizes unambiguous dot-decimal POS amounts", () => {
    expect(argentina.version).toBe("2.0.0");
    expect(argentina.tolerancia_total).toBe("0.00");

    const dotInput = ticket();
    dotInput.items[0]!.precio_unitario = "833.98";
    dotInput.items[0]!.importe = "833.98";
    dotInput.totales.total = "833.98";
    const norm = normalizeTicket(dotInput, argentina);
    expect(norm.campos["items.0.importe"]?.valor).toBe("833.98");
    expect(norm.campos["totales.total"]?.valor).toBe("833.98");

    dotInput.totales.total = "1,234.56";
    expect(normalizeTicket(dotInput, argentina).campos["totales.total"]?.valor).toBe("1234.56");

    // Ambiguous 1-decimal or 3-decimal comma or broken grouping must still fail closed.
    for (const bad of ["1,234", "833.9", "1.23.456,00", "garbage"]) {
      dotInput.totales.total = bad;
      expect(normalizeTicket(dotInput, argentina).campos["totales.total"]?.valor).toBeNull();
    }

    // Even a 0.01 difference MUST fail V4 under default zero-epsilon AR 2.0.0.
    const mismatch = ticket();
    mismatch.totales.total = "100,01";
    const ev = lines().map(entry => entry.line_id === "L6" ? line("TOTAL $ 100,01", 6) : entry);
    const val = validateTicket(anchorTicket(normalizeTicket(mismatch, argentina), ev, argentina, geometry), argentina, { today: "2026-11-17" });
    expect(val.validaciones.find(v => v.id === "V4")?.resultado).toBe("falla");
  });

  it("closes the V4 acceptance loophole: V4 failure ALWAYS rejects even when weighted score >= threshold", async () => {
    const mismatch = ticket();
    mismatch.items[0]!.importe = "100,00";
    mismatch.totales.total = "101,00";
    const ev = lines().map(entry => entry.line_id === "L6" ? line("TOTAL $ 101,00", 6) : entry);
    // Even with custom weights putting 100% on legibility (score = 1.0 >= 0.85), V4 failure MUST block acceptance!
    const config = {
      ...defaultPipelineConfig,
      weights: { evidencia: 0, cobertura: 0, consistencia: 0, completitud: 0, legibilidad: 1 },
    };
    const val = validateTicket(anchorTicket(normalizeTicket(mismatch, argentina), ev, argentina, geometry, config.anchoring), argentina, { today: "2026-11-17" }, config);
    const scored = scoreTicket(val, ev, argentina, config);
    expect(scored.estado).toBe("Rechazado");
    expect(scored.motivo).toBe("total_no_concilia");
    expect(await createDatasetRecord("t-v4-block", val, scored, argentina, new Uint8Array([1, 2, 3]))).toBeNull();
  });

  it("keeps V3 strictly diagnostic so legitimate package-level rounding still accepts without mutating printed amounts", async () => {
    // 0.666 * 1001.00 = 666.666 (rounds to 666.67) vs printed 666,00 (two 0.333 kg packages rounded per package).
    const pkg = ticket();
    pkg.items = [{ descripcion: "SYNTHETIC CHEESE", cantidad: "0,666", precio_unitario: "1001,00", importe: "666,00" }];
    pkg.totales.total = "666,00";
    const ev = [
      line("SYNTHETIC MARKET SA", 0),
      line("10/11/26 18:42", 1),
      line("0004-00001234", 2),
      line("0,666 x 1001,00 SYNTHETIC CHEESE 666,00", 3),
      line("TOTAL $ 666,00", 4),
    ];
    const res = await processTicket({
      ticket_id: "t-pkg-round",
      pais: "AR",
      extraction: JSON.stringify({ ticket: pkg, tier0: cleanTier0() }),
      lines: ev,
      geometry,
      hmacKey: new Uint8Array([1, 2, 3]),
      today: "2026-11-17",
      versions: {
        pipeline: "2.0.0",
        ocr_runtime: "rapidocr==3.10.1;onnxruntime==1.32.0",
        ocr_modelos: "PP-OCRv6_det_small@090f04abcd9d;PP-OCRv6_rec_small@6f327246b503",
        parser: "spatial-tier0.v1",
        pesos: "sha256:test",
      },
    });
    expect(res.estado).toBe("Aceptado");
    if (res.estado === "Error de procesamiento") throw new Error("unexpected error");
    expect(res.validaciones.find(v => v.id === "V3")?.resultado).toBe("falla");
    expect(res.validaciones.find(v => v.id === "V4")?.resultado).toBe("ok");
    expect(res.subpuntajes.consistencia).toBe(1);
    expect(res.dataset?.items[0]?.importe).toBe("666.00");
    expect(res.dataset?.totales.total).toBe("666.00");
  });

  it("rejects negative item net or receipt net invariants in V4", () => {
    const input = ticket();
    input.totales.descuentos = "150,00";
    input.totales.total = "-50,00";
    const ev = [
      ...lines().map(entry => entry.line_id === "L6" ? line("TOTAL -50,00", 6) : entry),
      line("DESCUENTO 150,00", 8),
    ];
    const val = validateTicket(anchorTicket(normalizeTicket(input, argentina), ev, argentina, geometry), argentina, { today: "2026-11-17" });
    expect(val.validaciones.find(v => v.id === "V4")?.resultado).toBe("falla");
  });

  it.each([
    ["payment-only voucher", cleanTier0({ estado: "rejected_non_purchase", es_solo_pago: true, motivos_abstencion: ["no_es_compra"] }), "no_es_compra"],
    ["unknown discount accounting", cleanTier0({
      estado: "needs_review",
      motivos_abstencion: ["descuento_ambiguo"],
      descuentos_detalle: [{
        alcance: "item", item_index: 0, etiqueta: "PROMO CLUB", importe_raw: "10,00",
        importe_atomico: "1000", contabilidad: "unknown", line_ids: ["L5"],
      }],
    }), "descuento_ambiguo"],
    ["orphan monetary line", cleanTier0({ estado: "needs_review", motivos_abstencion: ["monto_huerfano"] }), "monto_huerfano"],
    ["ambiguous money format", cleanTier0({ estado: "needs_review", motivos_abstencion: ["formato_moneda_ambiguo"] }), "formato_moneda_ambiguo"],
    ["duplicate conflicting total", cleanTier0({ estado: "needs_review", motivos_abstencion: ["total_duplicado"] }), "total_duplicado"],
    ["low numeric OCR confidence", cleanTier0({ estado: "needs_review", motivos_abstencion: ["baja_confianza_numerica"], min_confianza_numerica: 0.41 }), "baja_confianza_numerica"],
  ])("blocks acceptance when Tier 0 flags %s even if ticket.v1 balances", async (_label, tier0, expectedReason) => {
    const res = await processTicket({
      ticket_id: "t-block",
      pais: "AR",
      extraction: JSON.stringify({ ticket: ticket(), tier0 }),
      lines: lines(),
      geometry,
      hmacKey: new Uint8Array([1, 2, 3]),
      today: "2026-11-17",
      rotacion_aplicada_deg: 270,
      versions: {
        pipeline: "2.0.0",
        ocr_runtime: "rapidocr==3.10.1;onnxruntime==1.32.0",
        ocr_modelos: "PP-OCRv6_det_small@090f04abcd9d;PP-OCRv6_rec_small@6f327246b503",
        parser: "spatial-tier0.v1",
        pesos: "sha256:test",
      },
    });
    expect(res.estado).toBe("Rechazado");
    if (res.estado === "Error de procesamiento") throw new Error("unexpected error");
    expect(res.motivo).toBe(expectedReason);
    expect(res.dataset).toBeNull();
    expect(res.metadatos.rotacion_aplicada_deg).toBe(270);
  });

  it("validates Tier 0 envelope strictly and rejects invalid discount accounting or bad item_index", () => {
    const valid = parseTier0Extraction(JSON.stringify({ ticket: ticket(), tier0: cleanTier0() }));
    expect(valid.success).toBe(true);

    const badAcc = parseTier0Extraction(JSON.stringify({
      ticket: ticket(),
      tier0: {
        ...cleanTier0(),
        descuentos_detalle: [{
          alcance: "receipt", etiqueta: "X", importe_raw: "10,00",
          importe_atomico: "1000", contabilidad: "guessed", line_ids: ["L1"],
        }],
      },
    }));
    expect(badAcc.success).toBe(false);

    const badIdx = parseTier0Extraction(JSON.stringify({
      ticket: ticket(),
      tier0: {
        ...cleanTier0(),
        descuentos_detalle: [{
          alcance: "item", item_index: 99, etiqueta: "X", importe_raw: "10,00",
          importe_atomico: "1000", contabilidad: "deduct_from_items", line_ids: ["L1"],
        }],
      },
    }));
    expect(badIdx.success).toBe(false);
  });

  it("normalizes 4-decimal Argentine fiscal unit prices while keeping line totals strictly 2-decimal", () => {
    const fiscal = ticket();
    fiscal.items[0]!.cantidad = "1";
    fiscal.items[0]!.precio_unitario = "833.9800";
    fiscal.items[0]!.importe = "833.98";
    fiscal.totales.total = "833.98";
    expect(normalizeTicket(fiscal, argentina).campos["items.0.precio_unitario"]?.valor).toBe("833.98");

    fiscal.items[0]!.precio_unitario = "4.492,1900";
    expect(normalizeTicket(fiscal, argentina).campos["items.0.precio_unitario"]?.valor).toBe("4492.19");

    fiscal.items[0]!.precio_unitario = "125,4550";
    expect(normalizeTicket(fiscal, argentina).campos["items.0.precio_unitario"]?.valor).toBe("125.455");

    // 1-decimal dot or 5-decimal unit price must still be rejected, and importe must stay strictly 2-decimal.
    fiscal.items[0]!.precio_unitario = "833.9";
    expect(normalizeTicket(fiscal, argentina).campos["items.0.precio_unitario"]?.valor).toBeNull();
    fiscal.items[0]!.precio_unitario = "4.492,19005";
    expect(normalizeTicket(fiscal, argentina).campos["items.0.precio_unitario"]?.valor).toBeNull();
    fiscal.items[0]!.importe = "833.9800";
    expect(normalizeTicket(fiscal, argentina).campos["items.0.importe"]?.valor).toBeNull();
  });

  it("does not misclassify Argentine inline VAT rate tags or percentages as monetary amounts in cobertura", () => {
    expect(argentina.contiene_importe("LECHE ENTERA 1L (21,00)")).toBe(false);
    expect(argentina.contiene_importe("(21.00)")).toBe(false);
    expect(argentina.contiene_importe("(10,50%)")).toBe(false);
    expect(argentina.contiene_importe("IVA 21,00%")).toBe(false);
    expect(argentina.contiene_importe("LECHE (21,00) 1.500,00")).toBe(true);
    expect(argentina.contiene_importe("IVA 21,00% 315,00")).toBe(true);
  });

  it("counts grounded tier0 discount line_ids toward monetary coverage without crediting ungrounded lines", () => {
    const input = ticket();
    input.items = [
      { descripcion: "ITEM A", cantidad: "", precio_unitario: "", importe: "60,00" },
      { descripcion: "ITEM B", cantidad: "", precio_unitario: "", importe: "50,00" },
    ];
    input.totales.descuentos = "10,00";
    input.totales.total = "100,00";
    const ev = [
      line("SYNTHETIC MARKET", 0),
      line("10/11/26 18:42", 1),
      line("ITEM A 60,00", 2),
      line("DESC ITEM A $-6,00", 3),
      line("ITEM B 50,00", 4),
      line("DESC ITEM B $-4,00", 5),
      line("TOTAL DESCUENTOS 10,00", 6),
      line("TOTAL 100,00", 7),
    ];
    const t0 = cleanTier0({
      descuentos_detalle: [
        { alcance: "item", item_index: 0, etiqueta: "DESC ITEM A", importe_raw: "6,00", importe_atomico: "600", contabilidad: "deduct_from_items", line_ids: ["L3"] },
        { alcance: "item", item_index: 1, etiqueta: "DESC ITEM B", importe_raw: "4,00", importe_atomico: "400", contabilidad: "deduct_from_items", line_ids: ["L5"] },
        { alcance: "receipt", etiqueta: "TOTAL DESCUENTOS", importe_raw: "10,00", importe_atomico: "1000", contabilidad: "informational", line_ids: ["L6"] },
      ],
    });
    const anchored = anchorTicket(normalizeTicket(input, argentina), ev, argentina, geometry);
    const val = validateTicket(anchored, argentina, { today: "2026-11-17", tier0: t0 });
    const scoredWithoutTier0 = scoreTicket(val, ev, argentina, defaultPipelineConfig);
    expect(scoredWithoutTier0.subpuntajes.cobertura).toBeLessThan(1);
    const scored = scoreTicket(val, ev, argentina, defaultPipelineConfig, t0);
    expect(scored.subpuntajes.cobertura).toBe(1);
    expect(scored.estado).toBe("Aceptado");
  });
});
