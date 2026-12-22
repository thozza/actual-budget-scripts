# actual-budget-scripts

Helper scripts for importing data into [Actual Budget](https://actualbudget.org/).

Requires Python 3.10+ (standard library only). `ynab4-deferred-income` also
needs Node.js 22+.

## Scripts

### `fio_csv_to_actual.py`

Converts a Fio bank "csv-api" transaction export for import into Actual Budget,
either as an OFX file (`--format ofx`, the default) or as a CSV
(`--format csv`). The header is the first row starting with `ID operace`; the
`"key";"value"` metadata rows before it are not part of the CSV output.

#### OFX output

Actual's CSV import cannot map a column to the transaction ID, so it finds
duplicates by amount and date only, and wrongly skips repeated payments of the
same amount. The OFX output gives every transaction an ID, so Actual matches by
ID first. Fio's own OFX export has IDs too, but leaves out the counter-account.

The script writes an OFX 2.2 (XML, UTF-8) bank statement. Account number, bank
code, currency, date range and closing balance come from the metadata rows.
Each transaction has:

- **FITID**: `ID operace`
- **DTPOSTED**, **TRNAMT**, **TRNTYPE**: date, amount (dot as decimal
  separator) and `DEBIT`/`CREDIT` by sign
- **NAME**: the same value as PAYEE in the CSV output (below). Actual uses it
  as both the payee and the imported payee.
- **MEMO**: the same value as NOTES in the CSV output (below). Actual imports
  it into Notes only when "Import notes" is ticked in the import dialog.

It fails with an error if an `ID operace` is empty or repeated, or a row has a
different currency than the account. It prints the number of rows, the date
range and the inflow and outflow totals, to check against the bank statement.

Rules can match the counter-account in Notes, for example
`Notes contains CU:111111111/0800`, or the payee as it came from the bank,
for example `Imported payee is Pekárna Novák`.

How Actual matches imported transactions (as of
[`matchTransactions`](https://github.com/actualbudget/actual/blob/master/packages/loot-core/src/server/accounts/sync.ts)):

- A transaction with an ID first looks for an existing transaction with the
  same ID in the same account only.
- If none is found, it fuzzy-matches (same amount, date within 7 days) only
  existing transactions that have no ID. Transactions with a different ID are
  never matched.

Note on starting with OFX in an account that has transactions imported without
IDs (for example from CSV): these are matched only by the fuzzy match above.
Let the first OFX file overlap the existing transactions and check the import
preview for wrong matches or duplicates. The same applies to the other half of
a transfer created by a rule: it has no ID, so it merges with the imported
transaction of the other account in the same way.

#### CSV output

Appends two columns to every data row:

- **PAYEE**: column L (`Poznámka`). If empty, falls back to
  `<Typ> (<Protiúčet>/<Kód banky>)`. If the counter-account and bank code are
  empty too, only `<Typ>` is used and a warning with the line number is printed.
- **NOTES**: `<Zpráva pro příjemce> | <Poznámka (col Q)> | CU:<Protiúčet>/<Kód banky> | VS:<VS>`
  (`|` rather than `#`, because Actual treats `#word` in notes as a tag)

In both columns, `<Protiúčet>/<Kód banky>` is left out entirely (no `/`) only
when both parts are empty. If just one is set, the `/` stays so it is clear
which one it is.

The output keeps the input format (`;`-delimited, quoted, UTF-8 with BOM).

#### Usage

Before writing anything, the script checks that the header has the expected
names at the columns it uses, and that every data row has as many columns as the
header. If not (a changed export format), it exits with an error and writes no
output.

```sh
./fio_csv_to_actual.py input.csv
./fio_csv_to_actual.py input.csv -o output.ofx
./fio_csv_to_actual.py input.csv --format csv
```

Default output path is `<input>-actual.ofx` or `<input>-actual.csv` next to the
input file.

### [`ynab4-deferred-income/`](ynab4-deferred-income/README.md)

Fixes YNAB4 "Income for next month" that Actual's YNAB4 importer books as income
of the month it arrived in, which leaves past months with money "To Budget"
([actualbudget/actual#10022](https://github.com/actualbudget/actual/issues/10022)).
Takes the amounts from the original YNAB4 budget or, without it, detects the
affected months in the imported budget, and holds that income for next month.

## Development

Tasks run via [just](https://just.systems/). Python linting and formatting uses
[ruff](https://docs.astral.sh/ruff/), Python tests use
[pytest](https://docs.pytest.org/):

```sh
just lint          # ruff check + ruff format --check
just fmt           # auto-fix and format
just setup         # install Node.js dependencies (npm ci --ignore-scripts)
just test          # run Python and Node.js tests
just test-py       # run Python tests
just test-js       # run Node.js tests
just update-locks  # update package-lock.json within package.json ranges
```
