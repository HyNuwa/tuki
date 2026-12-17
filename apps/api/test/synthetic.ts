import type { Tier0Envelope } from "@tuki/domain";
import { IDENTITY_HOMOGRAPHY, type OcrBridge, type OcrExtractionResult } from "../src/ingestion/bridge.js";

export const syntheticTicket = () => ({
  comercio: { razon_social: "SYNTHETIC MARKET", id_fiscal: "", domicilio: "INVENTED STREET" },
  comprobante: { tipo: "TICKET", letra: "B", punto_venta: "0004", numero: "00001234", fecha: "10/11/26", hora: "18:42", codigo_autorizacion: "" },
  items: [{ descripcion: "SYNTHETIC BREAD", cantidad: "2", precio_unitario: "50,00", importe: "100,00" }],
  totales: { subtotal: "", descuentos: "", impuestos: [{ nombre: "IVA", importe: "" }], total: "100,00" },
  pago: { forma: "EFECTIVO" },
});

export const syntheticEnvelope = (): Tier0Envelope => ({
  ticket: syntheticTicket(),
  tier0: {
    version: "spatial-tier0.v1",
    estado: "accepted",
    es_solo_pago: false,
    motivos_abstencion: [],
    descuentos_detalle: [],
    min_confianza_numerica: 1,
  },
});

export function syntheticOcrLines() {
  const texts = [
    "SYNTHETIC MARKET",
    "INVENTED STREET",
    "TICKET B 0004 00001234",
    "10/11/26 18:42",
    "SYNTHETIC BREAD 2 50,00 100,00",
    "IVA",
    "TOTAL $ 100,00",
    "EFECTIVO",
  ];
  return texts.map((text, i) => ({
    line_id: `L${i}`,
    text,
    score: 1,
    box: [[0, i * 20], [400, i * 20], [400, i * 20 + 15], [0, i * 20 + 15]] as const,
  }));
}

export function syntheticExtractionResult(overrides: Partial<OcrExtractionResult> = {}): OcrExtractionResult {
  return {
    lines: syntheticOcrLines(),
    extraction: syntheticEnvelope(),
    rotationAppliedDeg: 0,
    rotationToPrepared: IDENTITY_HOMOGRAPHY,
    ocrRuntime: "rapidocr==3.10.1;onnxruntime==1.32.0",
    ocrModels: "PP-OCRv6_det_small@090f04abcd9d;PP-OCRv6_rec_small@6f327246b503",
    parserVersion: "spatial-tier0.v1",
    durations: { E4: 12.5, E5: 1.8 },
    workingRamBytes: 150_000_000,
    peakRamBytes: 250_000_000,
    ...overrides,
  };
}

export function syntheticEvidence(): OcrBridge {
  return {
    async prepare(bytes) {
      return {
        image: bytes,
        geometry: { width: 600, height: 1200, toOriginal: IDENTITY_HOMOGRAPHY },
        width: 600,
        height: 1200,
        perceptualHash: "0000000000000000",
        qrPayloads: [],
        flags: ["exif_fallback"],
        durations: { E1: 1, E2: 1, E3: 1 },
        peakRamBytes: 50_000_000,
      };
    },
    async extract() {
      return {
        lines: syntheticOcrLines(),
        modelVersion: "rapidocr==3.10.1;onnxruntime==1.32.0",
        rotationAppliedDeg: 0,
        rotationToPrepared: IDENTITY_HOMOGRAPHY,
        peakRamBytes: 250_000_000,
      };
    },
    async extractAndParse() {
      return syntheticExtractionResult();
    },
    async close() {},
  };
}
