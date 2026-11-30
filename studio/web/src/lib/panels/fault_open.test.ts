import { expect, test } from "vitest";
import type { CraftMessage } from "#lib/link/protocol.ts";
import { recordedCraft } from "#lib/testing/crafts.ts";
import { errorsKey, FaultOpen } from "./fault_open.ts";

const minipoc = recordedCraft("minipoc").craft;
const mistake = recordedCraft("mistake_key").craft;

test("take gives true one time for each new key; the same key gives false; null forgets the last key", () => {
  const rule = new FaultOpen();
  expect(rule.take("a")).toBe(true);
  expect(rule.take("a")).toBe(false);
  expect(rule.take("b")).toBe(true);
  expect(rule.take(null)).toBe(false);
  expect(rule.take("b")).toBe(true);
  expect(rule.take("b")).toBe(false);
});

test("errorsKey: null with no craft and with no error", () => {
  expect(errorsKey(null)).toBeNull();
  expect(minipoc.errors).toEqual([]);
  expect(errorsKey(minipoc)).toBeNull();
});

test("errorsKey of the mistake_key record is not null; the same errors in the next generation give the same key", () => {
  const key = errorsKey(mistake);
  expect(key).not.toBeNull();
  // a copy of the errors (not the same objects) in the next generation
  const next: CraftMessage = {
    ...mistake,
    generation: mistake.generation + 1,
    errors: structuredClone(mistake.errors),
  };
  expect(errorsKey(next)).toBe(key);
});

test("errorsKey changes with the file, the line or the message of an error, and with their order", () => {
  const first = mistake.errors[0];
  const key = errorsKey(mistake);
  const other = { ...first, message: "another message" };
  const withErrors = (errors: CraftMessage["errors"]) =>
    errorsKey({ ...mistake, errors });
  expect(withErrors([{ ...first, line: 9 }])).not.toBe(key);
  expect(withErrors([{ ...first, file: "cat.yaml" }])).not.toBe(key);
  expect(withErrors([other])).not.toBe(key);
  expect(withErrors([first, other])).not.toBe(withErrors([other, first]));
  // the column and the group are not in the key
  expect(withErrors([{ ...first, column: 1, group: null }])).toBe(key);
});
