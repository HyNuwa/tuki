import { expect, it } from "vitest";
import { resolveJobTimeoutMs } from "../src/ingestion/timeouts.js";

it("reserves offline worker E1-E5 execution plus persistence and IPC overhead", () => {
  expect(resolveJobTimeoutMs()).toBe(150_000);
  expect(resolveJobTimeoutMs(200_000)).toBe(230_000);
  expect(resolveJobTimeoutMs(200_000, 230_000)).toBe(230_000);
  expect(() => resolveJobTimeoutMs(200_000, 200_000)).toThrow("configuration_invalid");
});
