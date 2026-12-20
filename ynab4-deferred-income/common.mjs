// Shared code: opening an Actual budget, hold plan files and formatting.
//
// Connection settings are environment variables.
//
//   Sync server:
//     ACTUAL_SERVER_URL, ACTUAL_PASSWORD,
//     ACTUAL_SYNC_ID (Settings > Advanced > Sync ID),
//     ACTUAL_BUDGET_PASSWORD (only with end-to-end encryption)
//
//   Local budget folder (e.g. an unzipped export):
//     ACTUAL_DATA_DIR (folder containing the budget folder),
//     ACTUAL_BUDGET_ID (budget folder name)

import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';

import * as api from '@actual-app/api';

const MONTH_PATTERN = /^\d{4}-\d{2}$/;

// Temporary folder holding a budget downloaded from the server.
let downloadDir = null;

function requireEnv(names) {
  const missing = names.filter(name => !process.env[name]);
  if (missing.length > 0) {
    throw new Error(
      `Missing environment variables: ${missing.join(', ')}. ` +
        'Set ACTUAL_DATA_DIR and ACTUAL_BUDGET_ID for a local budget, or ' +
        'ACTUAL_SERVER_URL, ACTUAL_PASSWORD and ACTUAL_SYNC_ID for a server.',
    );
  }
}

// Returns true when the budget is synced with a server.
export async function openBudget() {
  if (process.env.ACTUAL_DATA_DIR) {
    requireEnv(['ACTUAL_BUDGET_ID']);
    await api.init({ dataDir: process.env.ACTUAL_DATA_DIR });
    await api.loadBudget(process.env.ACTUAL_BUDGET_ID);
    return false;
  }

  requireEnv(['ACTUAL_SERVER_URL', 'ACTUAL_PASSWORD', 'ACTUAL_SYNC_ID']);
  downloadDir = fs.mkdtempSync(path.join(os.tmpdir(), 'actual-holds-'));
  await api.init({
    dataDir: downloadDir,
    serverURL: process.env.ACTUAL_SERVER_URL,
    password: process.env.ACTUAL_PASSWORD,
  });
  await api.downloadBudget(
    process.env.ACTUAL_SYNC_ID,
    process.env.ACTUAL_BUDGET_PASSWORD
      ? { password: process.env.ACTUAL_BUDGET_PASSWORD }
      : undefined,
  );
  return true;
}

// Fails unless the scripts can compute holds correctly for these months:
// - Tracking budgets have no "To Budget" and no holds.
// - An income category set to hold automatically makes Actual hold its
//   income when no manual hold is set. The API only reports the manual hold,
//   so detection and applying would use wrong amounts.
export async function checkBudgetSupported(months) {
  const preferences = await api.getPreferences();
  if (preferences.budgetType === 'tracking') {
    throw new Error('This budget uses tracking budgeting; only envelope budgeting is supported.');
  }

  const { data } = await api.aqlQuery(
    api
      .q('zero_budgets')
      .filter({ carryover: 1, 'category.is_income': true })
      .select(['month', 'category.name']),
  );
  const checkedMonths = new Set(months);
  const autoHolds = [];
  for (const row of data) {
    const month = `${String(row.month).slice(0, 4)}-${String(row.month).slice(4, 6)}`;
    if (checkedMonths.has(month)) {
      autoHolds.push(`${month} (${row['category.name']})`);
    }
  }
  if (autoHolds.length > 0) {
    throw new Error(
      'Income categories set to hold automatically are not supported. ' +
        `Turn it off for: ${autoHolds.sort().join(', ')}`,
    );
  }
}

// Closes the budget and deletes the downloaded copy, which holds personal
// financial data. Safe to call when opening the budget failed.
// Shutdown errors are logged instead of thrown, so they do not hide the
// error that made the script stop.
export async function closeBudget() {
  try {
    await api.shutdown();
  } catch (error) {
    console.error('Closing the budget failed:', error);
    process.exitCode = 1;
  } finally {
    if (downloadDir) {
      fs.rmSync(downloadDir, { recursive: true, force: true });
      downloadDir = null;
    }
  }
}

export function isMonth(value) {
  return MONTH_PATTERN.test(value);
}

export function formatAmount(cents) {
  return (cents / 100).toFixed(2);
}

// Plan file format shared by all scripts: { "YYYY-MM": cents, ... },
// sorted by month, one month per line, so plans can be diffed and edited.
export function writePlan(file, holdCentsByMonth) {
  const sorted = Object.fromEntries(
    Object.entries(holdCentsByMonth).sort(([a], [b]) => a.localeCompare(b)),
  );
  fs.writeFileSync(file, JSON.stringify(sorted, null, 2) + '\n');
}

// Reads a plan and checks every entry, so a mistake in a hand-edited plan
// fails before anything is changed.
export function readPlan(file) {
  const plan = JSON.parse(fs.readFileSync(file, 'utf8'));
  if (plan === null || typeof plan !== 'object' || Array.isArray(plan)) {
    throw new Error(`${file}: expected an object of "YYYY-MM": cents`);
  }
  const problems = [];
  for (const [month, cents] of Object.entries(plan)) {
    if (!isMonth(month)) {
      problems.push(`"${month}" is not a YYYY-MM month`);
    }
    if (!Number.isInteger(cents) || cents < 0) {
      problems.push(`"${month}": ${cents} is not a non-negative whole number of cents`);
    }
  }
  if (problems.length > 0) {
    throw new Error(`${file}:\n  ${problems.join('\n  ')}`);
  }
  return plan;
}
