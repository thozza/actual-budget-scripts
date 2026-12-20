// Find "Income for next month" lost during a YNAB4 import into Actual
// (envelope budgeting) and write a hold plan for apply-holds.mjs.
//
// The YNAB4 importer books "Income for next month" as regular income on its
// real date, so each month keeps that income as leftover "To Budget" while
// the next month budgets it again. This script reports past months whose
// leftover "To Budget" equals the exact sum of some of that month's income
// transactions. It never changes the budget.
//
// Usage (connection settings: see common.mjs):
//   node detect-deferred-income.mjs [--until YYYY-MM] [--out holds.json]
//
// --until  last month to check (default: the month before today)
// --out    write the detected months as a plan for apply-holds.mjs

import fs from 'node:fs';
import { fileURLToPath } from 'node:url';
import { parseArgs } from 'node:util';

import * as api from '@actual-app/api';

import {
  checkBudgetSupported,
  closeBudget,
  formatAmount,
  isMonth,
  openBudget,
  writePlan,
} from './common.mjs';

// Subset search is exponential, so months with more income transactions
// than this are reported as unchecked instead of searched.
const MAX_INCOME_TRANSACTIONS_PER_MONTH = 22;

function previousMonth(date) {
  const firstOfMonth = new Date(date.getFullYear(), date.getMonth() - 1, 1);
  const month = String(firstOfMonth.getMonth() + 1).padStart(2, '0');
  return `${firstOfMonth.getFullYear()}-${month}`;
}

// Returns the transactions whose amounts sum exactly to target, or null.
export function findSubsetWithSum(transactions, target) {
  const chosen = [];
  function search(index, remaining) {
    if (remaining === 0 && chosen.length > 0) {
      return true;
    }
    if (index === transactions.length) {
      return false;
    }
    chosen.push(transactions[index]);
    if (search(index + 1, remaining - transactions[index].amount)) {
      return true;
    }
    chosen.pop();
    return search(index + 1, remaining);
  }
  return search(0, target) ? [...chosen] : null;
}

// Classifies one month from its leftover "To Budget" and income transactions.
export function assessMonth(toBudget, incomeTransactions) {
  if (toBudget === 0) {
    return { status: 'balanced', listed: [] };
  }
  if (toBudget < 0) {
    return { status: 'overbudgeted', listed: [] };
  }
  const nonZeroIncome = incomeTransactions.filter(t => t.amount !== 0);
  if (nonZeroIncome.length > MAX_INCOME_TRANSACTIONS_PER_MONTH) {
    return { status: 'unchecked', listed: nonZeroIncome };
  }
  const matched = findSubsetWithSum(nonZeroIncome, toBudget);
  if (!matched) {
    return { status: 'unexplained', listed: nonZeroIncome };
  }
  return { status: 'deferred-income', listed: matched };
}

async function getIncomeTransactionsByMonth(firstMonth, lastMonth) {
  const { data } = await api.aqlQuery(
    api
      .q('transactions')
      .filter({
        'category.is_income': true,
        'account.offbudget': false,
        date: { $gte: `${firstMonth}-01`, $lte: `${lastMonth}-31` },
      })
      .select(['date', 'amount', 'payee.name', 'notes']),
  );
  const incomeByMonth = new Map();
  for (const transaction of data) {
    const month = transaction.date.slice(0, 7);
    if (!incomeByMonth.has(month)) {
      incomeByMonth.set(month, []);
    }
    incomeByMonth.get(month).push(transaction);
  }
  return incomeByMonth;
}

function printMonth(month, toBudget, heldAlready, assessment) {
  console.log(
    `${month}  toBudget=${formatAmount(toBudget)}  held=${formatAmount(heldAlready)}  ${assessment.status}`,
  );
  // deferred-income lists the matching transactions, unexplained and
  // unchecked list all income of the month to help decide by hand.
  for (const transaction of assessment.listed) {
    const payee = transaction['payee.name'] ?? '';
    const notes = transaction.notes ?? '';
    console.log(
      `    ${transaction.date}  ${formatAmount(transaction.amount)}  ${payee}  ${notes}`,
    );
  }
}

async function main() {
  const { values: options } = parseArgs({
    options: {
      until: { type: 'string', default: previousMonth(new Date()) },
      out: { type: 'string' },
    },
  });
  if (!isMonth(options.until)) {
    throw new Error(`--until must be a YYYY-MM month, got "${options.until}"`);
  }

  try {
    await openBudget();
    const months = (await api.getBudgetMonths()).filter(
      month => month <= options.until,
    );
    if (months.length === 0) {
      console.log(`No budget months up to ${options.until}.`);
      return;
    }
    await checkBudgetSupported(months);
    const incomeByMonth = await getIncomeTransactionsByMonth(
      months[0],
      months[months.length - 1],
    );

    const countByStatus = new Map();
    // Absolute hold per month, as apply-holds.mjs expects: what is held
    // already plus the leftover that is detected as deferred income.
    const plan = {};
    for (const month of months) {
      const budgetMonth = await api.getBudgetMonth(month);
      const assessment = assessMonth(
        budgetMonth.toBudget,
        incomeByMonth.get(month) ?? [],
      );
      countByStatus.set(
        assessment.status,
        (countByStatus.get(assessment.status) ?? 0) + 1,
      );
      if (assessment.status === 'balanced') {
        continue;
      }
      printMonth(month, budgetMonth.toBudget, budgetMonth.forNextMonth, assessment);
      if (assessment.status === 'deferred-income') {
        plan[month] = budgetMonth.forNextMonth + budgetMonth.toBudget;
      }
    }

    console.log('');
    console.log(`Checked ${months[0]} .. ${months[months.length - 1]}`);
    for (const [status, count] of countByStatus) {
      console.log(`  ${status}: ${count} month(s)`);
    }
    console.log(
      `Holding for next month would balance ${Object.keys(plan).length} month(s).`,
    );
    if (options.out) {
      writePlan(options.out, plan);
      console.log(`Plan written to ${options.out}. Review it, then run apply-holds.mjs.`);
    }
  } finally {
    await closeBudget();
  }
}

// Run only when started as a script, not when imported by tests. realpath
// resolves symlinks, as import.meta.url does.
if (fs.realpathSync(process.argv[1]) === fileURLToPath(import.meta.url)) {
  await main();
}
