import shutil
import xml.etree.ElementTree as ET
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from fio_csv_to_actual import (
    InputError,
    OfxTransaction,
    main,
    make_notes,
    ofx_transactions,
    parse_amount,
    parse_date,
    read_export,
)

TESTDATA = Path(__file__).parent / "testdata"
FIXTURE = TESTDATA / "fio-sample.csv"
GOLDEN_CSV = TESTDATA / "fio-sample-actual.csv"


def write_mutated_fixture(path: Path, mutation: str) -> None:
    """Copy the fixture to path, changing its text according to mutation."""
    text = FIXTURE.read_text(encoding="utf-8-sig")
    if mutation == "extra_cell_in_row":
        text = text.replace('"20000000003"', '"20000000003";"extra"')
    elif mutation == "no_transactions":
        text = text[: text.index('"10000000001";"01.12.2026"')]
    elif mutation == "duplicate_id":
        text = text.replace('"10000000002"', '"10000000001"')
    elif mutation == "no_header":
        text = text.replace('"ID operace"', '"ID"')
    elif mutation == "renamed_header_column":
        text = text.replace('"Typ";', '"Type";')
    elif mutation == "extra_metadata_row":
        text = text.replace('"idTo"', '"newKey";"x"\r\n"idTo"')
    path.write_text(text, encoding="utf-8-sig", newline="")


def test_csv_output_matches_golden(tmp_path):
    output = tmp_path / "out.csv"
    assert main([str(FIXTURE), "-f", "csv", "-o", str(output)]) == 0
    assert output.read_bytes() == GOLDEN_CSV.read_bytes()


def test_csv_default_output_path(tmp_path):
    input_path = tmp_path / "x.csv"
    shutil.copy(FIXTURE, input_path)
    assert main([str(input_path), "-f", "csv"]) == 0
    assert (tmp_path / "x-actual.csv").read_bytes() == GOLDEN_CSV.read_bytes()


@pytest.mark.parametrize(
    "mutation, message_part",
    [
        ("no_header", "no header row starting with 'ID operace' found"),
        ("renamed_header_column", "unexpected header"),
        ("extra_cell_in_row", "expected 19 columns"),
    ],
)
def test_csv_invalid_input_writes_nothing(tmp_path, capsys, mutation, message_part):
    input_path = tmp_path / "in.csv"
    output = tmp_path / "out.csv"
    write_mutated_fixture(input_path, mutation)
    assert main([str(input_path), "-f", "csv", "-o", str(output)]) == 1
    assert message_part in capsys.readouterr().err
    assert not output.exists()


def test_extra_metadata_row_before_header(tmp_path):
    input_path = tmp_path / "in.csv"
    write_mutated_fixture(input_path, "extra_metadata_row")
    csv_output = tmp_path / "out.csv"
    assert main([str(input_path), "-f", "csv", "-o", str(csv_output)]) == 0
    assert csv_output.read_bytes() == GOLDEN_CSV.read_bytes()
    assert read_export(input_path).metadata["newKey"] == "x"


@pytest.mark.parametrize(
    "text, expected",
    [
        ("-150", Decimal("-150")),
        ("884,04", Decimal("884.04")),
        ("-884,04", Decimal("-884.04")),
        ("4 893,11", Decimal("4893.11")),
        ("4\u00a0893,11", Decimal("4893.11")),
    ],
)
def test_parse_amount(text, expected):
    assert parse_amount(text) == expected


@pytest.mark.parametrize("text", ["", "abc", "1,2,3", "NaN", "Infinity"])
def test_parse_amount_invalid(text):
    with pytest.raises(InputError):
        parse_amount(text)


@pytest.mark.parametrize(
    "text, expected",
    [
        ("22.12.2026", date(2026, 12, 22)),
        ("01.02.2026", date(2026, 2, 1)),
    ],
)
def test_parse_date(text, expected):
    assert parse_date(text) == expected


@pytest.mark.parametrize("text", ["2026-12-22", "32.12.2026", ""])
def test_parse_date_invalid(text):
    with pytest.raises(InputError):
        parse_date(text)


def test_ofx_transactions_from_fixture():
    export = read_export(FIXTURE)
    transactions = ofx_transactions(export)
    assert len(transactions) == 5
    assert transactions[0] == OfxTransaction(
        fitid="10000000001",
        posted=date(2026, 12, 1),
        amount=Decimal("-150"),
        name="Pekárna Novák",
        memo=make_notes(export.rows[0][1]),
    )
    assert transactions[0].memo.endswith(" | CU:111111111/0800 | VS:123")
    assert transactions[3].name == "Platba kartou"


def mutate_export(export, mutation: str) -> None:
    rows = [row for _, row in export.rows]
    if mutation == "empty_id_row_2":
        rows[1][0] = " "
    elif mutation == "duplicate_id_row_2_as_row_1":
        rows[1][0] = rows[0][0]
    elif mutation == "currency_eur_row_3":
        rows[2][3] = "EUR"
    elif mutation == "missing_metadata_bankId":
        del export.metadata["bankId"]
    elif mutation == "bad_date_row_1":
        rows[0][1] = "2026-12-01"
    elif mutation == "bad_amount_row_1":
        rows[0][2] = "x"
    elif mutation == "control_char_in_message_row_2":
        rows[1][12] = "Faktura\x01"


@pytest.mark.parametrize(
    "mutation, message_part",
    [
        ("empty_id_row_2", "line 15: empty ID operace"),
        ("duplicate_id_row_2_as_row_1", "line 15: duplicate ID operace 10000000001"),
        ("currency_eur_row_3", "line 16: currency EUR"),
        ("missing_metadata_bankId", "missing metadata 'bankId'"),
        ("bad_date_row_1", "line 14"),
        ("bad_amount_row_1", "line 14"),
        ("control_char_in_message_row_2", "line 15: control character"),
    ],
)
def test_ofx_transactions_invalid(mutation, message_part):
    export = read_export(FIXTURE)
    mutate_export(export, mutation)
    with pytest.raises(InputError) as excinfo:
        ofx_transactions(export)
    assert message_part in str(excinfo.value)


OFX_HEADER = (
    '<?xml version="1.0" encoding="UTF-8"?>\n<?OFX OFXHEADER="200" VERSION="220"'
)


def parse_ofx(path: Path) -> ET.Element:
    """Parse an OFX file the way Actual does: split at <OFX>, parse as XML."""
    text = path.read_text(encoding="utf-8")
    body = text.split("<OFX>", 1)[1]
    return ET.fromstring(f"<OFX>{body}")


def run_ofx(tmp_path: Path) -> ET.Element:
    output = tmp_path / "out.ofx"
    assert main([str(FIXTURE), "-f", "ofx", "-o", str(output)]) == 0
    assert output.read_text(encoding="utf-8").startswith(OFX_HEADER)
    return parse_ofx(output)


def test_ofx_header_and_account(tmp_path):
    stmtrs = run_ofx(tmp_path).find("BANKMSGSRSV1/STMTTRNRS/STMTRS")
    assert stmtrs.findtext("CURDEF") == "CZK"
    assert stmtrs.findtext("BANKACCTFROM/BANKID") == "2010"
    assert stmtrs.findtext("BANKACCTFROM/ACCTID") == "1234567890"
    assert stmtrs.findtext("BANKACCTFROM/ACCTTYPE") == "CHECKING"
    assert stmtrs.findtext("BANKTRANLIST/DTSTART") == "20261201"
    assert stmtrs.findtext("BANKTRANLIST/DTEND") == "20261205"
    assert stmtrs.findtext("LEDGERBAL/BALAMT") == "2735.00"
    assert stmtrs.findtext("LEDGERBAL/DTASOF") == "20261205"


@pytest.mark.parametrize(
    "index, expected",
    [
        (
            0,
            {
                "TRNTYPE": "DEBIT",
                "DTPOSTED": "20261201",
                "TRNAMT": "-150.00",
                "FITID": "10000000001",
                "NAME": "Pekárna Novák",
            },
        ),
        (1, {"TRNTYPE": "CREDIT", "TRNAMT": "1500.50", "NAME": "ACME s.r.o."}),
        (3, {"TRNAMT": "-115.50", "NAME": "Platba kartou"}),
    ],
)
def test_ofx_transaction_fields(tmp_path, index, expected):
    stmttrn = run_ofx(tmp_path).findall(".//STMTTRN")[index]
    for tag, value in expected.items():
        assert stmttrn.findtext(tag) == value


def test_ofx_special_characters_round_trip(tmp_path):
    stmttrn = run_ofx(tmp_path).findall(".//STMTTRN")[1]
    assert stmttrn.findtext("MEMO").startswith("Faktura <1> & dobropis | ")


def test_ofx_is_default_format_with_default_output_path_and_summary(tmp_path, capsys):
    input_path = tmp_path / "x.csv"
    shutil.copy(FIXTURE, input_path)
    assert main([str(input_path)]) == 0
    assert len(parse_ofx(tmp_path / "x-actual.ofx").findall(".//STMTTRN")) == 5
    err_lines = capsys.readouterr().err.splitlines()
    for line in [
        "rows: 5",
        "dates: 2026-12-01 - 2026-12-05",
        "inflow: 2500.50 CZK",
        "outflow: -765.50 CZK",
    ]:
        assert line in err_lines


def test_ofx_no_transactions(tmp_path, capsys):
    input_path = tmp_path / "in.csv"
    output = tmp_path / "out.ofx"
    write_mutated_fixture(input_path, "no_transactions")
    assert main([str(input_path), "-f", "ofx", "-o", str(output)]) == 0
    assert parse_ofx(output).findall(".//STMTTRN") == []
    err = capsys.readouterr().err
    assert "rows: 0" in err.splitlines()
    assert "dates:" not in err


def test_ofx_invalid_input_writes_nothing(tmp_path, capsys):
    input_path = tmp_path / "in.csv"
    output = tmp_path / "out.ofx"
    write_mutated_fixture(input_path, "duplicate_id")
    assert main([str(input_path), "-f", "ofx", "-o", str(output)]) == 1
    assert "duplicate ID operace" in capsys.readouterr().err
    assert not output.exists()
