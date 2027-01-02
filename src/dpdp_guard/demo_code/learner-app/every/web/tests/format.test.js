import assert from "node:assert/strict";
import { test } from "node:test";

import { fee, weeks } from "../src/format.js";

test("a course without a fee is free", () => {
  assert.equal(fee(0), "Free");
});

test("a fee is shown in rupees", () => {
  assert.match(fee(150000), /1,500/);
});

test("one week is not plural", () => {
  assert.equal(weeks(1), "1 week");
  assert.equal(weeks(6), "6 weeks");
});
