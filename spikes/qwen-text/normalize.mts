/** Experiment-only bridge to unchanged deterministic domain normalization. */
import { readFileSync } from "node:fs";
import { normalizeAmount } from "../../packages/domain/src/normalize.ts";
import { canonicalDecimal } from "../../packages/domain/src/decimal.ts";
import { argentina } from "../../packages/domain/src/countries/ar.ts";

const input: unknown = JSON.parse(readFileSync(0, "utf8"));
if (!Array.isArray(input) || input.length > 1000) throw new Error("invalid_batch");
const output = input.map((entry: unknown): string | null => {
  if (!entry || typeof entry !== "object" || !("kind" in entry) || !("raw" in entry))
    throw new Error("invalid_field");
  if (entry.kind !== "money" && entry.kind !== "quantity") throw new Error("invalid_kind");
  if (entry.raw === null) return null;
  if (typeof entry.raw !== "string" || entry.raw.length > 100) throw new Error("invalid_literal");
  return entry.kind === "money"
    ? normalizeAmount(entry.raw, argentina)
    : canonicalDecimal(entry.raw.trim().replace(",", "."));
});
process.stdout.write(JSON.stringify(output));
