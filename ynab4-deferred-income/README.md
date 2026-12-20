# ynab4-deferred-income

Fixes YNAB4 "Income for next month" that Actual Budget loses when importing a
YNAB4 budget. Upstream issue:
[actualbudget/actual#10022](https://github.com/actualbudget/actual/issues/10022).

## The problem

In YNAB4, income categorized as "Income for next month" keeps its date but
becomes available to budget only in the following month. This lets you live off
last month's income: the salary arrives in month N and is budgeted in month
N+1.

Actual's YNAB4 importer books these transactions as regular income in the month
of their date. That month then shows the income as leftover "To Budget", and
the next month budgets the same money again. With a monthly salary, almost
every past month shows about one month of income as unbudgeted, while YNAB4
shows 0.

## The fix

The equivalent in Actual's envelope budgeting is "Hold for next month". The
scripts hold each affected month's deferred income for next month and leave
transactions unchanged.

A hold in one month does not change "To Budget" of any other month, so each
month is checked and fixed separately. This works for budgets with new
transactions added after the import, too.

Only envelope budgeting is supported; on a tracking budget the scripts stop
with an error. They also stop if an income category is set to hold
automatically in a checked month. Actual then holds that category's income
itself, but the API reports only manual holds, so the amounts would be wrong.
Turn automatic holding off for those categories first.

## Scripts

| Script | What it does |
| --- | --- |
| `detect-deferred-income.mjs` | Reports past months whose leftover "To Budget" equals the exact sum of some of that month's income transactions. With `--out` it writes them as a hold plan. Never changes the budget. |
| `ynab4-deferred-income.py` | Reads the zipped YNAB4 budget and writes the exact "Income for next month" amounts per month as a hold plan. Python standard library only. |
| `apply-holds.mjs` | Applies a hold plan. With `--dry-run` it only prints what would change. |
| `common.mjs` | Shared code: opens and closes the budget, reads, checks and writes plans. |

If you have the original YNAB4 budget, use the plan from
`ynab4-deferred-income.py`. It has the exact "Income for next month" amounts,
including months that detection cannot explain. Use detection to cross-check
it, or instead of it when the YNAB4 budget is not available.

### Hold plan

A JSON file with the amount to hold per month, in cents, sorted by month, one
month per line, so plans can be compared with `diff` and edited by hand:

```json
{
  "2024-01": 250000,
  "2024-02": 262550
}
```

The amount is what the month ends up holding, not an amount to add. `0` removes
the month's hold. Applying the same plan again changes nothing.

Actual never holds more than the month has available, which is its
"To Budget" plus its current hold. If the plan asks for more, the script holds
what is available, reports the month and exits with code 1, also with
`--dry-run`. This happens when the month was overbudgeted in YNAB4 (negative
Available to Budget). YNAB4 then shows the negative amount in that month and
Actual shows 0. Later months are the same in both.

`apply-holds.mjs` checks the whole plan (month format, whole non-negative
cents, months that exist in the budget) before it changes anything. If it
fails partway through anyway, the months changed so far stay changed and are
synced to the server. Fix the cause and run the same plan again.

Plans contain personal financial data. Keep them in this folder, where
`.gitignore` excludes `*.json` files other than the package files.

### Detection limits

- If a month's leftover is deferred income plus money left unbudgeted, it is
  reported as `unexplained` with its income transactions. Decide those months
  by hand or use the YNAB4 plan.
- Income not budgeted yet looks the same as deferred income: both stay as
  leftover "To Budget" in the month they arrived. If a month's whole leftover
  is such income, detection plans to hold it. This typically happens with
  income added in Actual after the import. Later months are not affected, but
  the month shows 0 instead of the unbudgeted amount. Set `--until` to the
  month before the first month with such income and handle the rest by hand
  or with the YNAB4 plan.
- Money left unbudgeted can equal a combination of the month's income by
  chance. With matching to the cent this is unlikely, but review the report
  before applying.

## Setup

Requires Node.js 22+ and Python 3.10+. Install the Node.js dependencies from the
repository root:

```sh
just setup   # npm ci --ignore-scripts in this folder
```

The only install script is `node-gyp rebuild` from `better-sqlite3`. It does
nothing when the package has a prebuilt binary for your platform (Linux, macOS
and Windows on x64 and arm64), so it is skipped. On other platforms, run
`npm ci` without `--ignore-scripts` to build it.

Connection settings are environment variables:

| Variable | Meaning |
| --- | --- |
| `ACTUAL_SERVER_URL` | Sync server URL |
| `ACTUAL_PASSWORD` | Server password |
| `ACTUAL_SYNC_ID` | Settings > Advanced > Sync ID |
| `ACTUAL_BUDGET_PASSWORD` | End-to-end encryption password, if used |

To work on a local budget folder instead (for example an unzipped Actual
export), set `ACTUAL_DATA_DIR` to the folder that contains the budget folder and
`ACTUAL_BUDGET_ID` to the budget folder name.

A budget downloaded from the server is kept in a temporary folder while a script
runs and deleted when it ends.

## Flow

1. Export a backup of the budget from Actual.
2. Detect the affected months and write a plan:

   ```sh
   node detect-deferred-income.mjs --out detected.json
   ```

   `--until YYYY-MM` sets the last month to check (default: the month before
   today). If you added income in Actual after the import, set it to the month
   before the first such month (see "Detection limits").
3. If you have the original YNAB4 budget, write the plan from it and compare.
   Use this plan instead of `detected.json`:

   ```sh
   ./ynab4-deferred-income.py "Budget~1234.ynab4.zip" --out ynab-holds.json
   diff detected.json ynab-holds.json
   ```

   A month missing from `detected.json` usually has deferred income plus money
   left unbudgeted. A higher amount in `detected.json` usually means income not
   budgeted yet (see "Detection limits"). The YNAB4 plan skips months whose
   "Income for next month" adds up to 0 or less, for example after a refund,
   and prints them.
4. Take the YNAB4 plan if you have one, otherwise `detected.json`. Edit it if
   needed, then preview and apply it:

   ```sh
   node apply-holds.mjs ynab-holds.json --dry-run
   node apply-holds.mjs ynab-holds.json
   ```

5. Run the detection again. Fixed months are no longer reported.

## Development

From the repository root:

```sh
just test   # Node.js tests (needs just setup first)
just lint   # ruff, also covers ynab4-deferred-income.py
```

The Python script reads the zip the same way as Actual's importer: it uses
`Budget.yfull` of the most recent device with full knowledge and ignores
`.ydiff` files. If that file is older than the device's changes, it prints a
warning.
