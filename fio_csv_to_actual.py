#!/usr/bin/env python3
"""Convert a Fio bank "csv-api" export for import into Actual Budget.

ofx (default): write an OFX file with the Fio operation ID as FITID, so Actual
can match transactions by ID. csv: add PAYEE and NOTES columns to the CSV.
"""

import argparse
import csv
import re
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

DEFAULT_SKIP_ROWS = 12
NOTES_SEPARATOR = " | "

# Characters not allowed in XML 1.0. ElementTree writes them as they are,
# which makes the OFX file unparsable.
XML_INVALID_CHARS = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")

# Metadata keys (from the rows before the header) needed for OFX output.
OFX_METADATA_KEYS = (
    "accountId",
    "bankId",
    "currency",
    "dateStart",
    "dateEnd",
    "closingBalance",
)

# Column indexes (spreadsheet letters). Accessed by position because the
# header contains "Poznámka" twice (columns L and Q).
COL_A_ID = 0  # ID operace
COL_B_DATE = 1  # Datum
COL_C_AMOUNT = 2  # Objem
COL_D_CURRENCY = 3  # Měna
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
    COL_A_ID: "ID operace",
    COL_B_DATE: "Datum",
    COL_C_AMOUNT: "Objem",
    COL_D_CURRENCY: "Měna",
    COL_E_ACCOUNT: "Protiúčet",
    COL_G_BANK_CODE: "Kód banky",
    COL_J_VS: "VS",
    COL_L_NOTE: "Poznámka",
    COL_M_MESSAGE: "Zpráva pro příjemce",
    COL_N_TYPE: "Typ",
    COL_Q_NOTE: "Poznámka",
}


class InputError(Exception):
    """Invalid input. The message is printed as "error: <message>"."""


@dataclass
class OfxTransaction:
    fitid: str
    posted: date
    amount: Decimal
    name: str
    memo: str


@dataclass
class Export:
    metadata: dict[str, str]
    header: list[str]
    rows: list[tuple[int, list[str]]]  # (line number, cells)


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


def parse_amount(text: str) -> Decimal:
    """Parse a Fio amount like "-884,04" or "4 893,11"."""
    normalized = text.replace(" ", "").replace("\u00a0", "").replace(",", ".")
    try:
        amount = Decimal(normalized)
    except InvalidOperation:
        raise InputError(f"invalid amount {text!r}") from None
    if not amount.is_finite():
        raise InputError(f"invalid amount {text!r}")
    return amount


def parse_date(text: str) -> date:
    """Parse a Fio date like "22.12.2026"."""
    try:
        return datetime.strptime(text.strip(), "%d.%m.%Y").date()
    except ValueError:
        raise InputError(f"invalid date {text!r}, expected DD.MM.YYYY") from None


def ofx_transactions(export: Export) -> list[OfxTransaction]:
    """Convert export rows to OFX transactions. Raises InputError."""
    for key in OFX_METADATA_KEYS:
        if not export.metadata.get(key):
            raise InputError(
                f"missing metadata {key!r} in the rows before the header "
                f"(wrong --skip-rows?)"
            )
    currency = export.metadata["currency"]

    transactions = []
    seen_ids = set()
    for line_num, row in export.rows:
        fitid = row[COL_A_ID].strip()
        if not fitid:
            raise InputError(f"line {line_num}: empty ID operace")
        if fitid in seen_ids:
            raise InputError(f"line {line_num}: duplicate ID operace {fitid}")
        seen_ids.add(fitid)

        row_currency = row[COL_D_CURRENCY].strip()
        if row_currency != currency:
            raise InputError(
                f"line {line_num}: currency {row_currency} differs from "
                f"the account currency {currency}"
            )

        try:
            posted = parse_date(row[COL_B_DATE])
            amount = parse_amount(row[COL_C_AMOUNT])
        except InputError as err:
            raise InputError(f"line {line_num}: {err}") from None

        name = make_payee(row, line_num)
        memo = make_notes(row)
        if XML_INVALID_CHARS.search(name + memo):
            raise InputError(f"line {line_num}: control character in text")

        transactions.append(
            OfxTransaction(
                fitid=fitid, posted=posted, amount=amount, name=name, memo=memo
            )
        )
    return transactions


def ofx_date(value: date) -> str:
    return value.strftime("%Y%m%d")


def ofx_amount(value: Decimal) -> str:
    return f"{value:.2f}"


def add_element(parent: ET.Element, tag: str, text: str | None = None) -> ET.Element:
    element = ET.SubElement(parent, tag)
    element.text = text
    return element


def add_status(parent: ET.Element) -> None:
    status = add_element(parent, "STATUS")
    add_element(status, "CODE", "0")
    add_element(status, "SEVERITY", "INFO")


def build_ofx(metadata: dict[str, str], transactions: list[OfxTransaction]) -> str:
    """Return an OFX 2.2 (XML) bank statement.

    XML rather than SGML, because Actual parses XML directly, while its SGML
    fallback is regex based and breaks on "<" or ">" in text.
    """
    date_end = ofx_date(parse_date(metadata["dateEnd"]))

    ofx = ET.Element("OFX")
    sonrs = add_element(add_element(ofx, "SIGNONMSGSRSV1"), "SONRS")
    add_status(sonrs)
    add_element(sonrs, "DTSERVER", date_end)
    add_element(sonrs, "LANGUAGE", "CES")

    stmttrnrs = add_element(add_element(ofx, "BANKMSGSRSV1"), "STMTTRNRS")
    add_element(stmttrnrs, "TRNUID", "0")
    add_status(stmttrnrs)
    stmtrs = add_element(stmttrnrs, "STMTRS")
    add_element(stmtrs, "CURDEF", metadata["currency"])
    account = add_element(stmtrs, "BANKACCTFROM")
    add_element(account, "BANKID", metadata["bankId"])
    add_element(account, "ACCTID", metadata["accountId"])
    add_element(account, "ACCTTYPE", "CHECKING")

    tranlist = add_element(stmtrs, "BANKTRANLIST")
    add_element(tranlist, "DTSTART", ofx_date(parse_date(metadata["dateStart"])))
    add_element(tranlist, "DTEND", date_end)
    for transaction in transactions:
        stmttrn = add_element(tranlist, "STMTTRN")
        add_element(stmttrn, "TRNTYPE", "DEBIT" if transaction.amount < 0 else "CREDIT")
        add_element(stmttrn, "DTPOSTED", ofx_date(transaction.posted))
        add_element(stmttrn, "TRNAMT", ofx_amount(transaction.amount))
        add_element(stmttrn, "FITID", transaction.fitid)
        add_element(stmttrn, "NAME", transaction.name)
        add_element(stmttrn, "MEMO", transaction.memo)

    ledgerbal = add_element(stmtrs, "LEDGERBAL")
    add_element(
        ledgerbal, "BALAMT", ofx_amount(parse_amount(metadata["closingBalance"]))
    )
    add_element(ledgerbal, "DTASOF", date_end)

    ET.indent(ofx)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<?OFX OFXHEADER="200" VERSION="220" SECURITY="NONE" '
        'OLDFILEUID="NONE" NEWFILEUID="NONE"?>\n'
        f"{ET.tostring(ofx, encoding='unicode')}\n"
    )


def summary(transactions: list[OfxTransaction], currency: str) -> str:
    """Return totals to check against the bank statement."""
    lines = [f"rows: {len(transactions)}"]
    if transactions:
        dates = [transaction.posted for transaction in transactions]
        lines.append(f"dates: {min(dates)} - {max(dates)}")
    amounts = [transaction.amount for transaction in transactions]
    inflow = sum((amount for amount in amounts if amount > 0), Decimal(0))
    outflow = sum((amount for amount in amounts if amount < 0), Decimal(0))
    lines.append(f"inflow: {ofx_amount(inflow)} {currency}")
    lines.append(f"outflow: {ofx_amount(outflow)} {currency}")
    return "\n".join(lines)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="input CSV file")
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        help="output file (default: <input>-actual.ofx or <input>-actual.csv)",
    )
    parser.add_argument(
        "-f",
        "--format",
        choices=["csv", "ofx"],
        default="ofx",
        help="csv: input CSV with PAYEE and NOTES columns added, "
        "ofx: OFX file with transaction IDs (default: ofx)",
    )
    parser.add_argument(
        "-s",
        "--skip-rows",
        type=int,
        default=DEFAULT_SKIP_ROWS,
        help=f"number of leading rows to discard before the header "
        f"(default: {DEFAULT_SKIP_ROWS})",
    )
    return parser.parse_args(argv)


def read_export(path: Path, skip_rows: int) -> Export:
    """Read and validate the export. Raises InputError on invalid input."""
    with path.open(newline="", encoding="utf-8-sig") as fin:
        reader = csv.reader(fin, delimiter=";")

        # Skipped rows of the form "key";"value" are export metadata.
        metadata = {}
        for _ in range(skip_rows):
            skipped_row = next(reader, None)
            if skipped_row is not None and len(skipped_row) == 2:
                metadata[skipped_row[0].strip()] = skipped_row[1].strip()

        header = next(reader, None)
        if header is None:
            raise InputError(f"no header found in {path}")
        errors = header_errors(header)
        if errors:
            details = "".join(f"\n  {err}" for err in errors)
            raise InputError(
                f"unexpected header on line {reader.line_num} "
                f"(wrong --skip-rows or changed export format?):{details}"
            )

        rows = []
        for row in reader:
            if not any(cell.strip() for cell in row):
                continue
            if len(row) != len(header):
                raise InputError(
                    f"line {reader.line_num}: expected {len(header)} "
                    f"columns (as in header), got {len(row)}"
                )
            rows.append((reader.line_num, row))
    return Export(metadata, header, rows)


def write_csv(output: Path, export: Export) -> None:
    out_rows = [[*export.header, "PAYEE", "NOTES"]]
    for line_num, row in export.rows:
        out_rows.append([*row, make_payee(row, line_num), make_notes(row)])
    with output.open("w", newline="", encoding="utf-8-sig") as fout:
        csv.writer(fout, delimiter=";", quoting=csv.QUOTE_ALL).writerows(out_rows)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    output = args.output or args.input.with_name(
        f"{args.input.stem}-actual.{args.format}"
    )

    # Read and validate everything before writing, so that an input error
    # never leaves a partial output file behind.
    try:
        export = read_export(args.input, args.skip_rows)
        if args.format == "ofx":
            transactions = ofx_transactions(export)
            ofx_text = build_ofx(export.metadata, transactions)
    except InputError as err:
        print(f"error: {err}", file=sys.stderr)
        return 1

    if args.format == "csv":
        write_csv(output, export)
    else:
        output.write_text(ofx_text, encoding="utf-8")
        print(summary(transactions, export.metadata["currency"]), file=sys.stderr)
    print(f"wrote {len(export.rows)} rows to {output}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
