import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { test } from 'node:test';

import { readPlan, writePlan } from './common.mjs';

const tempDir = fs.mkdtempSync(path.join(os.tmpdir(), 'plan-test-'));
test.after(() => fs.rmSync(tempDir, { recursive: true, force: true }));

function planFile(name, content) {
  const file = path.join(tempDir, name);
  fs.writeFileSync(file, content);
  return file;
}

const readCases = [
  { name: 'valid plan', content: '{"2020-01": 100, "2020-02": 0}', expected: { '2020-01': 100, '2020-02': 0 } },
  { name: 'empty plan', content: '{}', expected: {} },
  { name: 'month without leading zero', content: '{"2020-1": 100}', error: /"2020-1" is not a YYYY-MM month/ },
  { name: 'fractional cents', content: '{"2020-01": 12.5}', error: /12.5 is not a non-negative whole number/ },
  { name: 'negative amount', content: '{"2020-01": -1}', error: /-1 is not a non-negative whole number/ },
  { name: 'amount as string', content: '{"2020-01": "100"}', error: /100 is not a non-negative whole number/ },
  { name: 'array instead of object', content: '[]', error: /expected an object/ },
];

for (const testCase of readCases) {
  test(`readPlan: ${testCase.name}`, () => {
    const file = planFile(`${testCase.name}.json`, testCase.content);
    if (testCase.error) {
      assert.throws(() => readPlan(file), testCase.error);
    } else {
      assert.deepEqual(readPlan(file), testCase.expected);
    }
  });
}

test('writePlan sorts months and writes one month per line', () => {
  const file = path.join(tempDir, 'written.json');
  writePlan(file, { '2020-02': 5, '2019-12': 7 });
  assert.equal(fs.readFileSync(file, 'utf8'), '{\n  "2019-12": 7,\n  "2020-02": 5\n}\n');
});
