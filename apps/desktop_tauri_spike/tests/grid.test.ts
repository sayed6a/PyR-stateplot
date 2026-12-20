// Run with: npm test (Node's own test runner; no packages needed)
import assert from "node:assert/strict";
import { test } from "node:test";

import {
  BLOCK_SIZE,
  BlockCache,
  MAX_BLOCKS,
  MAX_HEIGHT,
  ROW_HEIGHT,
  contentHeight,
  visibleWindow,
  type Row,
} from "../src/grid.ts";

const VIEW = 600;

test("only the visible rows are drawn, whatever the size", () => {
  for (const rows of [100_000, 1_000_000, 5_000_000]) {
    const middle = visibleWindow(contentHeight(rows) / 2, VIEW, rows);
    assert.equal(middle.count, VIEW / ROW_HEIGHT + 1);
  }
});

test("the first and last rows can be reached, also when scaled", () => {
  for (const rows of [1, 10, 1_000_000, 5_000_000]) {
    const start = visibleWindow(0, VIEW, rows);
    assert.deepEqual([start.first, start.top], [0, 0]);
    const end = visibleWindow(Math.max(0, contentHeight(rows) - VIEW), VIEW, rows);
    assert.equal(end.first + end.count, rows);
    assert.ok(end.top + end.count * ROW_HEIGHT <= contentHeight(rows) + ROW_HEIGHT);
  }
});

test("rows are where the scroll bar says", () => {
  const window = visibleWindow(1000 * ROW_HEIGHT + 5, VIEW, 100_000);
  assert.deepEqual([window.first, window.top], [1000, 1000 * ROW_HEIGHT]);
  assert.equal(contentHeight(5_000_000), MAX_HEIGHT);
});

test("no rows and bouncing past the edge are harmless", () => {
  assert.equal(visibleWindow(0, VIEW, 0).count, 0);
  assert.equal(visibleWindow(-50, VIEW, 100).first, 0);
  assert.equal(visibleWindow(1e9, VIEW, 100).first, 75);
});

const rowsFrom = (start: number, count: number): Row[] =>
  Array.from({ length: count }, (_, i) => [String(start + i)]);
const settle = () => new Promise((resolve) => setTimeout(resolve, 0));

test("a block is loaded once and its rows are the right ones", async () => {
  const asked: number[] = [];
  let changes = 0;
  const cache = new BlockCache(
    async (start, count) => (asked.push(start), rowsFrom(start, count)),
    () => changes++,
    () => assert.fail(),
  );
  cache.need(BLOCK_SIZE - 1, 2);
  cache.need(BLOCK_SIZE - 1, 2);
  assert.equal(cache.row(0), undefined);
  await settle();
  assert.deepEqual(asked, [0, BLOCK_SIZE]);
  assert.equal(changes, 2);
  assert.deepEqual(cache.row(BLOCK_SIZE + 7), [String(BLOCK_SIZE + 7)]);
});

test("the rows kept in memory are limited, oldest first", async () => {
  const cache = new BlockCache(async (s, c) => rowsFrom(s, c), () => {}, () => assert.fail());
  for (let block = 0; block < MAX_BLOCKS; block++) cache.need(block * BLOCK_SIZE, 1);
  await settle();
  cache.need(0, 1); // used again
  cache.need(MAX_BLOCKS * BLOCK_SIZE, 1);
  await settle();
  assert.equal(cache.size, MAX_BLOCKS);
  assert.ok(cache.row(0));
  assert.equal(cache.row(BLOCK_SIZE), undefined);
});

test("a failed load is reported and can be tried again", async () => {
  let fail = true;
  let failures = 0;
  const cache = new BlockCache(
    async (start, count) => {
      if (fail) throw new Error("no");
      return rowsFrom(start, count);
    },
    () => {},
    () => failures++,
  );
  cache.need(0, 1);
  await settle();
  assert.equal(failures, 1);
  fail = false;
  cache.need(0, 1);
  await settle();
  assert.deepEqual(cache.row(0), ["0"]);
});
