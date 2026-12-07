# actual-budget-scripts

Helper scripts for importing data into [Actual Budget](https://actualbudget.org/).

Requires Python 3.10+ (standard library only).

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

## Development

Linting and formatting uses [ruff](https://docs.astral.sh/ruff/) via
[just](https://just.systems/):

```sh
just lint   # ruff check + ruff format --check
just fmt    # auto-fix and format
```
