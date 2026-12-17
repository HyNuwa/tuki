import { spawn, type ChildProcessWithoutNullStreams } from "node:child_process";
import { fileURLToPath } from "node:url";
import type { ImageGeometry, OcrLine, ProcessingErrorReason } from "@tuki/domain";

export type Homography3x3 = readonly [number, number, number, number, number, number, number, number, number];
export type RotationDegrees = 0 | 90 | 180 | 270;

export type PreparedImage = {
  image: Uint8Array;
  width: number;
  height: number;
  geometry: ImageGeometry;
  perceptualHash: string;
  qrPayloads: string[];
  flags: string[];
  durations: Record<string, number>;
  peakRamBytes: number | null;
};

export type OcrEvidence = {
  lines: OcrLine[];
  modelVersion: string;
  rotationAppliedDeg?: RotationDegrees;
  rotationToPrepared?: Homography3x3;
  peakRamBytes: number | null;
};

export type OcrExtractionResult = {
  lines: OcrLine[];
  extraction: unknown;
  rotationAppliedDeg: RotationDegrees;
  rotationToPrepared: Homography3x3;
  ocrRuntime: string;
  ocrModels: string;
  parserVersion: string;
  durations: { E4: number; E5: number };
  workingRamBytes: number | null;
  peakRamBytes: number | null;
};

export type OcrBridge = {
  prepare(bytes: Uint8Array, signal: AbortSignal): Promise<PreparedImage>;
  extract(bytes: Uint8Array, signal: AbortSignal): Promise<OcrEvidence>;
  extractAndParse(bytes: Uint8Array, country: string, signal: AbortSignal, minOcrConfidence?: number): Promise<OcrExtractionResult>;
  close(): Promise<void>;
};

export class ContentFailure extends Error {
  constructor(readonly reason: ProcessingErrorReason) { super(reason); }
}

const contentCodes = new Set(["archivo_invalido", "imagen_ilegible", "texto_ilegible"]);
export const bridgeCode = (error: unknown) => error instanceof ContentFailure ? error.reason : "error_interno";

export const IDENTITY_HOMOGRAPHY: Homography3x3 = [1, 0, 0, 0, 1, 0, 0, 0, 1];

/** Multiply two row-major 3x3 homographies: result = a * b. */
export function composeHomography3x3(a: Homography3x3, b: Homography3x3): Homography3x3 {
  const out: number[] = new Array(9).fill(0);
  for (let r = 0; r < 3; r++) {
    for (let c = 0; c < 3; c++) {
      out[r * 3 + c] = a[r * 3]! * b[c]! + a[r * 3 + 1]! * b[3 + c]! + a[r * 3 + 2]! * b[6 + c]!;
    }
  }
  return out as unknown as Homography3x3;
}

type WorkerMode = "prepare" | "extract" | "extract_and_parse";
type ExtraPayload = { country?: string; ocrMinScore?: number };
type Config = {
  python: string;
  modelsDir: string;
  cacheDir?: string;
  minSide?: number;
  minSharpness?: number;
  threads?: number;
  workerScript?: string;
};
type Runner = (mode: WorkerMode, bytes: Uint8Array, signal: AbortSignal, extra?: ExtraPayload) => Promise<unknown>;

function isHomography(value: unknown): value is Homography3x3 {
  return Array.isArray(value) && value.length === 9 && value.every(v => typeof v === "number" && Number.isFinite(v));
}

function isBox(box: unknown): boolean {
  return Array.isArray(box) && box.length === 4 && box.every(point =>
    Array.isArray(point) && point.length === 2 && point.every(n => typeof n === "number" && Number.isFinite(n)),
  );
}

function isValidOcrLines(lines: unknown): lines is OcrLine[] {
  if (!Array.isArray(lines) || lines.length > 1000) return false;
  return lines.every(line => {
    if (!line || typeof line !== "object") return false;
    const item = line as Record<string, unknown>;
    if (
      typeof item.line_id !== "string" ||
      typeof item.text !== "string" ||
      item.text.length > 4096 ||
      typeof item.score !== "number" ||
      !Number.isFinite(item.score) ||
      item.score < 0 ||
      item.score > 1 ||
      !isBox(item.box)
    ) return false;
    if (item.characters !== undefined) {
      if (!Array.isArray(item.characters)) return false;
      for (const ch of item.characters) {
        if (!ch || typeof ch !== "object") return false;
        const span = ch as Record<string, unknown>;
        if (
          typeof span.start !== "number" || !Number.isSafeInteger(span.start) || span.start < 0 ||
          typeof span.end !== "number" || !Number.isSafeInteger(span.end) || span.end < span.start ||
          !isBox(span.box)
        ) return false;
      }
    }
    return true;
  });
}

function isRotationDegrees(value: unknown): value is RotationDegrees {
  return value === 0 || value === 90 || value === 180 || value === 270;
}

function isNullableFinite(value: unknown): value is number | null {
  return value === null || (typeof value === "number" && Number.isFinite(value) && value >= 0);
}

function pythonEnvironment(config: Config): NodeJS.ProcessEnv {
  const env: NodeJS.ProcessEnv = {
    PYTHONUTF8: "1",
    PYTHONIOENCODING: "utf-8",
    PYTHONUNBUFFERED: "1",
    PYTHONDONTWRITEBYTECODE: "1",
    PYTHONNOUSERSITE: "1",
    OMP_NUM_THREADS: String(config.threads ?? 2),
    OPENBLAS_NUM_THREADS: "1",
    MKL_NUM_THREADS: "1",
    OCR_MODELS_DIR: config.modelsDir,
    OCR_MIN_SIDE: String(config.minSide ?? 600),
    OCR_MIN_SHARPNESS: String(config.minSharpness ?? 100),
    OCR_THREADS: String(config.threads ?? 2),
    ...(config.cacheDir ? { OCR_CACHE_DIR: config.cacheDir } : {}),
  };
  // Environment names are case-insensitive on Windows. Never forward ambient
  // application credentials, Python import overrides or unrelated service keys.
  for (const name of ["PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "TMPDIR"]) {
    const key = Object.keys(process.env).find(key => key.toUpperCase() === name);
    if (key && process.env[key] !== undefined) env[name] = process.env[key];
  }
  return env;
}

const DEFAULT_WORKER_SCRIPT = fileURLToPath(new URL("../../../ocr-worker/worker_cli.py", import.meta.url));

/** One persistent offline Python worker (RapidOCR ONNX + Tier 0), one JSON-line request. No scratch files. */
export function createPythonBridge(config: Config, injected?: Runner): OcrBridge {
  let child: ChildProcessWithoutNullStreams | undefined;
  let busy = false;
  const stop = async () => {
    const target = child; child = undefined;
    if (!target || target.exitCode !== null || target.signalCode !== null) return;
    const closed = new Promise<void>(resolve => target.once("close", () => resolve()));
    if (process.platform === "win32" && target.pid) {
      await new Promise<void>(resolve => {
        const killer = spawn("taskkill", ["/pid", String(target.pid), "/T", "/F"], { windowsHide: true, stdio: "ignore" });
        killer.once("error", () => { target.kill(); resolve(); });
        killer.once("close", code => { if (code) target.kill(); resolve(); });
      });
    } else { try { process.kill(-target.pid!, "SIGKILL"); } catch { target.kill("SIGKILL"); } }
    await closed;
  };
  const run: Runner = injected ?? (async (mode, bytes, signal, extra) => {
    signal.throwIfAborted();
    if (!child) {
      child = spawn(config.python, ["-B", config.workerScript ?? DEFAULT_WORKER_SCRIPT], {
        env: pythonEnvironment(config),
        windowsHide: true,
        detached: process.platform !== "win32",
        stdio: ["pipe", "pipe", "pipe"],
      });
      child.stdin.on("error", () => {});
      // Keep a listener between requests as spawn/exit can race idle periods.
      child.on("error", () => {});
      const started = child;
      started.once("close", () => { if (child === started) child = undefined; });
    }
    const active = child;
    try {
      return await new Promise<unknown>((resolve, reject) => {
        let output = Buffer.alloc(0), stderr = false;
        const cleanup = () => {
          active.stdout.off("data", data); active.stderr.off("data", noise); active.off("error", failed); active.off("close", failed); signal.removeEventListener("abort", aborted);
        };
        const failed = () => { cleanup(); reject(new Error("ocr_unavailable")); };
        const aborted = () => { cleanup(); reject(new Error("ocr_timeout")); };
        const noise = () => { stderr = true; };
        const data = (chunk: Buffer) => {
          output = Buffer.concat([output, chunk]);
          if (output.length > 32 * 1024 * 1024) return failed();
          if (!output.includes(10)) return;
          cleanup();
          try {
            if (stderr || output.indexOf(10) !== output.length - 1) throw new Error();
            const response = JSON.parse(output.toString("utf8"));
            if (!response.ok) {
              if (contentCodes.has(response.code)) return reject(new ContentFailure(response.code));
              throw new Error();
            }
            resolve(response.value);
          } catch { reject(new Error("ocr_unavailable")); }
        };
        active.stdout.on("data", data); active.stderr.on("data", noise); active.once("error", failed); active.once("close", failed);
        signal.addEventListener("abort", aborted, { once: true });
        if (signal.aborted) return aborted();
        active.stdin.write(`${JSON.stringify({ mode, image: Buffer.from(bytes).toString("base64"), ...(extra ?? {}) })}\n`);
      });
    } catch (error) { await stop(); throw error; }
  });
  async function call(mode: WorkerMode, bytes: Uint8Array, signal: AbortSignal, extra?: ExtraPayload) {
    if (busy) throw new Error("ocr_busy"); busy = true;
    try { return await run(mode, bytes, signal, extra); } finally { busy = false; }
  }
  return {
    async prepare(bytes, signal) {
      const value = await call("prepare", bytes, signal) as Omit<PreparedImage, "image"> & { image: string };
      if (!value || typeof value.image !== "string" || !Number.isInteger(value.width) || !Number.isInteger(value.height) || value.width <= 0 || value.height <= 0 || value.width * value.height > 4_000_000 ||
        !value.geometry || !Number.isInteger(value.geometry.width) || !Number.isInteger(value.geometry.height) || !isHomography(value.geometry.toOriginal) ||
        !/^[a-f0-9]{16}$/.test(value.perceptualHash) || !Array.isArray(value.qrPayloads) || !Array.isArray(value.flags)) throw new Error("invalid_ocr_result");
      return { ...value, image: Buffer.from(value.image, "base64") };
    },
    async extract(bytes, signal) {
      const value = await call("extract", bytes, signal) as OcrEvidence;
      if (!value || !isValidOcrLines(value.lines) || typeof value.modelVersion !== "string") throw new Error("invalid_ocr_result");
      if (value.rotationAppliedDeg !== undefined && !isRotationDegrees(value.rotationAppliedDeg)) throw new Error("invalid_ocr_result");
      if (value.rotationToPrepared !== undefined && !isHomography(value.rotationToPrepared)) throw new Error("invalid_ocr_result");
      return value;
    },
    async extractAndParse(bytes, country, signal, minOcrConfidence) {
      const extra: ExtraPayload = { country, ...(minOcrConfidence !== undefined ? { ocrMinScore: minOcrConfidence } : {}) };
      const value = await call("extract_and_parse", bytes, signal, extra) as OcrExtractionResult;
      if (
        !value ||
        !isValidOcrLines(value.lines) ||
        value.extraction === undefined ||
        !isRotationDegrees(value.rotationAppliedDeg) ||
        !isHomography(value.rotationToPrepared) ||
        typeof value.ocrRuntime !== "string" || !value.ocrRuntime.trim() ||
        typeof value.ocrModels !== "string" || !value.ocrModels.trim() ||
        typeof value.parserVersion !== "string" || !value.parserVersion.trim() ||
        !value.durations ||
        typeof value.durations.E4 !== "number" || !Number.isFinite(value.durations.E4) || value.durations.E4 < 0 ||
        typeof value.durations.E5 !== "number" || !Number.isFinite(value.durations.E5) || value.durations.E5 < 0 ||
        !isNullableFinite(value.workingRamBytes) ||
        !isNullableFinite(value.peakRamBytes)
      ) throw new Error("invalid_ocr_result");
      return value;
    },
    close: stop,
  };
}
