# actual-budget-scripts

Helper scripts for importing data into [Actual Budget](https://actualbudget.org/).

Requires Python 3.10+ (standard library only). `ynab4-deferred-income` also
needs Node.js 22+.

## Scripts

### `fio_csv_to_actual.py`

Converts a Fio bank "csv-api" transaction export into a CSV ready for import
into Actual Budget. It discards the leading metadata rows (12 by default), keeps
the next row as the header and appends two columns to every data row:

- **PAYEE**: column L (`Poznámka`). If empty, falls back to
  `<Typ> (<Protiúčet>/<Kód banky>)`. If the counter-account and bank code are
  empty too, only `<Typ>` is used and a warning with the line number is printed.
- **NOTES**: `<Zpráva pro příjemce> | <Poznámka (col Q)> | CU:<Protiúčet>/<Kód banky> | VS:<VS>`
  (`|` rather than `#`, because Actual treats `#word` in notes as a tag)

In both columns, `<Protiúčet>/<Kód banky>` is left out entirely (no `/`) only
when both parts are empty. If just one is set, the `/` stays so it is clear
which one it is.

Before writing anything, the script checks that the header has the expected
names at the columns it uses, and that every data row has as many columns as the
header. If not (wrong `--skip-rows` or a changed export format), it exits with
an error and writes no output.

The output keeps the input format (`;`-delimited, quoted, UTF-8 with BOM).

```sh
./fio_csv_to_actual.py input.csv
./fio_csv_to_actual.py input.csv -o output.csv --skip-rows 10
```

Default output path is `<input>-actual.csv` next to the input file.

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
