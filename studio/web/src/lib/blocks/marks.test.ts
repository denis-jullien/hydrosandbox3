import { expect, test } from "vitest";
import { markWord } from "./marks.ts";

test("the word of each mark is a word for a person, not the protocol id", () => {
  expect(markWord("checked")).toBe("checked");
  expect(markWord("fault")).toBe("fault");
  expect(markWord("busy")).toBe("waits");
  expect(markWord("unchecked")).toBe("not checked");
});
