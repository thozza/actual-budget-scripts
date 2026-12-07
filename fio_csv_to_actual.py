#!/usr/bin/env python3
"""Add PAYEE and NOTES columns to a Fio bank "csv-api" export for Actual Budget."""

import argparse
import csv
import sys
from pathlib import Path

DEFAULT_SKIP_ROWS = 12
NOTES_SEPARATOR = " | "

# Column indexes (spreadsheet letters). Accessed by position because the
# header contains "Poznámka" twice (columns L and Q).
COL_E_ACCOUNT = 4  # Protiúčet
COL_G_BANK_CODE = 6  # Kód banky
COL_J_VS = 9  # VS
COL_L_NOTE = 11  # Poznámka
COL_M_MESSAGE = 12  # Zpráva pro příjemce
COL_N_TYPE = 13  # Typ
COL_Q_NOTE = 16  # Poznámka

# Header names expected at the positions above. Checked before processing so
# a change in the export format fails loudly instead of mixing up columns.
EXPECTED_HEADER = {
    COL_E_ACCOUNT: "Protiúčet",
    COL_G_BANK_CODE: "Kód banky",
    COL_J_VS: "VS",
    COL_L_NOTE: "Poznámka",
    COL_M_MESSAGE: "Zpráva pro příjemce",
    COL_N_TYPE: "Typ",
    COL_Q_NOTE: "Poznámka",
}


def header_errors(header: list[str]) -> list[str]:
    errors = []
    for idx, expected in EXPECTED_HEADER.items():
        actual = header[idx].strip() if idx < len(header) else None
        if actual != expected:
            errors.append(f"column {idx + 1}: expected {expected!r}, got {actual!r}")
    return errors


def counter_account(row: list[str]) -> str:
    """Return "account/bank_code", or "" if both parts are empty.

    The "/" is kept when only one part is set, so it is clear which one it is.
    """
    account = row[COL_E_ACCOUNT].strip()
    bank_code = row[COL_G_BANK_CODE].strip()
    if not account and not bank_code:
        return ""
    return f"{account}/{bank_code}"


def make_payee(row: list[str], line_num: int) -> str:
    payee = row[COL_L_NOTE].strip()
    if payee:
        return payee

    tx_type = row[COL_N_TYPE].strip()
    account = counter_account(row)
    if not account:
        print(
            f"warning: line {line_num}: empty payee and counter-account, "
            f"using type only: {tx_type!r}",
            file=sys.stderr,
        )
        return tx_type
    return f"{tx_type} ({account})"


def make_notes(row: list[str]) -> str:
    # Not "#": Actual Budget treats "#word" in notes as a tag.
    return NOTES_SEPARATOR.join(
        [
            row[COL_M_MESSAGE],
            row[COL_Q_NOTE],
            f"CU:{counter_account(row)}",
            f"VS:{row[COL_J_VS]}",
        ]
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="input CSV file")
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        help="output CSV file (default: <input>-actual.csv)",
    )
    parser.add_argument(
        "-s",
        "--skip-rows",
        type=int,
        default=DEFAULT_SKIP_ROWS,
        help=f"number of leading rows to discard before the header "
        f"(default: {DEFAULT_SKIP_ROWS})",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    output = args.output or args.input.with_name(f"{args.input.stem}-actual.csv")

    # Build all output rows in memory first so that a validation error never
    # leaves a partial output file behind.
    with args.input.open(newline="", encoding="utf-8-sig") as fin:
        reader = csv.reader(fin, delimiter=";")

        for _ in range(args.skip_rows):
            next(reader, None)

        header = next(reader, None)
        if header is None:
            print(f"error: no header found in {args.input}", file=sys.stderr)
            return 1
        errors = header_errors(header)
        if errors:
            print(
                f"error: unexpected header on line {reader.line_num} "
                f"(wrong --skip-rows or changed export format?):",
                file=sys.stderr,
            )
            for err in errors:
                print(f"  {err}", file=sys.stderr)
            return 1
        out_rows = [[*header, "PAYEE", "NOTES"]]
        for row in reader:
            if not any(cell.strip() for cell in row):
                continue
            if len(row) != len(header):
                print(
                    f"error: line {reader.line_num}: expected {len(header)} "
                    f"columns (as in header), got {len(row)}",
                    file=sys.stderr,
                )
                return 1
            out_rows.append([*row, make_payee(row, reader.line_num), make_notes(row)])

    with output.open("w", newline="", encoding="utf-8-sig") as fout:
        csv.writer(fout, delimiter=";", quoting=csv.QUOTE_ALL).writerows(out_rows)

    print(f"wrote {len(out_rows) - 1} rows to {output}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
