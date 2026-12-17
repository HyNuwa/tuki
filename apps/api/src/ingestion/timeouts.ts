export const DEFAULT_OCR_TIMEOUT_MS = 120_000;
const JOB_OVERHEAD_MS = 30_000; // Persistence, domain execution and IPC margin.

export function resolveJobTimeoutMs(ocrTimeoutMs = DEFAULT_OCR_TIMEOUT_MS, explicit?: number): number {
  const minimum = ocrTimeoutMs + JOB_OVERHEAD_MS;
  const job = explicit ?? minimum;
  if (![ocrTimeoutMs, job].every(value => Number.isSafeInteger(value) && value > 0 && value <= 0xffff_ffff) || job < minimum)
    throw new Error("configuration_invalid");
  return job;
}
export const DEFAULT_JOB_TIMEOUT_MS = resolveJobTimeoutMs();
