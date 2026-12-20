import assert from 'node:assert/strict';
import { test } from 'node:test';

import { assessMonth } from './detect-deferred-income.mjs';

function income(...amounts) {
  return amounts.map(amount => ({ date: '2020-01-15', amount }));
}

const cases = [
  { name: 'balanced month', toBudget: 0, transactions: income(100), status: 'balanced', listed: [] },
  { name: 'overbudgeted month', toBudget: -5, transactions: income(100), status: 'overbudgeted', listed: [] },
  { name: 'leftover equals one income', toBudget: 2500, transactions: income(100, 2500), status: 'deferred-income', listed: [2500] },
  { name: 'leftover equals salary plus interest', toBudget: 2650, transactions: income(2500, 70, 150), status: 'deferred-income', listed: [2500, 150] },
  { name: 'zero-amount income is not matched', toBudget: 2500, transactions: income(0, 2500), status: 'deferred-income', listed: [2500] },
  { name: 'leftover not explained by income', toBudget: 3000, transactions: income(2500, 100), status: 'unexplained', listed: [2500, 100] },
  { name: 'leftover without income', toBudget: 3000, transactions: [], status: 'unexplained', listed: [] },
  { name: 'refund counted as negative income', toBudget: 2400, transactions: income(2500, -100), status: 'deferred-income', listed: [2500, -100] },
  { name: 'too many income transactions', toBudget: 1, transactions: income(...Array(23).fill(2)), status: 'unchecked', listed: Array(23).fill(2) },
];

for (const testCase of cases) {
  test(testCase.name, () => {
    const assessment = assessMonth(testCase.toBudget, testCase.transactions);
    assert.equal(assessment.status, testCase.status);
    assert.deepEqual(assessment.listed.map(t => t.amount), testCase.listed);
  });
}
