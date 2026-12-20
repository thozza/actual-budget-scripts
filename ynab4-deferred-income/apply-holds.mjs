// Apply a hold plan ({ "YYYY-MM": cents }) to an Actual budget: each listed
// month ends up holding exactly the planned amount for next month. A plan
// amount of 0 removes the month's hold. Running the same plan again changes
// nothing.
//
// Holding money in a month does not change "To Budget" of any other month.
// Actual never holds more than the month's "To Budget", so such months are
// held as much as possible and reported, and the script exits with code 1.
//
// Usage (connection settings: see common.mjs):
//   node apply-holds.mjs holds.json [--dry-run]

import { parseArgs } from 'node:util';

import * as api from '@actual-app/api';

import {
  checkBudgetSupported,
  closeBudget,
  formatAmount,
  openBudget,
  readPlan,
} from './common.mjs';

const { values: options, positionals } = parseArgs({
  allowPositionals: true,
  options: { 'dry-run': { type: 'boolean', default: false } },
});
if (positionals.length !== 1) {
  throw new Error('Usage: node apply-holds.mjs holds.json [--dry-run]');
}
const plan = readPlan(positionals[0]);
const months = Object.keys(plan).sort();
const dryRun = options['dry-run'];

try {
  const synced = await openBudget();
  const budgetMonths = new Set(await api.getBudgetMonths());
  const unknownMonths = months.filter(month => !budgetMonths.has(month));
  if (unknownMonths.length > 0) {
    throw new Error(`Months not in the budget: ${unknownMonths.join(', ')}`);
  }
  await checkBudgetSupported(months);

  let changedCount = 0;
  const shortMonths = [];
  for (const month of months) {
    const plannedCents = plan[month];
    const before = await api.getBudgetMonth(month);
    // Without its current hold the month has toBudget + held available, and
    // Actual holds at most that.
    const holdable = Math.max(before.toBudget + before.forNextMonth, 0);
    const targetCents = Math.min(plannedCents, holdable);
    if (targetCents < plannedCents) {
      shortMonths.push(month);
    }
    if (before.forNextMonth === targetCents) {
      continue;
    }

    const note = targetCents < plannedCents ? `  (can hold only ${formatAmount(targetCents)})` : '';
    const summary = `${month}  toBudget=${formatAmount(before.toBudget)}  held=${formatAmount(before.forNextMonth)}  plan=${formatAmount(plannedCents)}${note}`;
    changedCount += 1;
    if (dryRun) {
      console.log(summary);
      continue;
    }

    if (before.forNextMonth !== 0) {
      await api.resetBudgetHold(month);
    }
    if (targetCents > 0) {
      await api.holdBudgetForNextMonth(month, targetCents);
    }
    const after = await api.getBudgetMonth(month);
    console.log(`${summary}  ->  toBudget=${formatAmount(after.toBudget)}  held=${formatAmount(after.forNextMonth)}`);
    if (after.forNextMonth !== targetCents) {
      throw new Error(
        `${month}: holds ${formatAmount(after.forNextMonth)} instead of ${formatAmount(targetCents)}. ` +
          'Months changed so far are kept; fix the cause and run the plan again.',
      );
    }
  }

  if (!dryRun && synced) {
    await api.sync();
  }
  console.log('');
  console.log(
    `${dryRun ? 'Would change' : 'Changed'} ${changedCount} of ${months.length} month(s) in the plan.`,
  );
  if (shortMonths.length > 0) {
    console.log(
      `Held less than planned (not enough "To Budget"): ${shortMonths.join(', ')}`,
    );
    process.exitCode = 1;
  }
} finally {
  await closeBudget();
}
