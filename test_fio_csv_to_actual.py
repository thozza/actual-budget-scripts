import shutil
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
    path.write_text(text, encoding="utf-8-sig", newline="")


def test_csv_output_matches_golden(tmp_path):
    output = tmp_path / "out.csv"
    assert main([str(FIXTURE), "-o", str(output)]) == 0
    assert output.read_bytes() == GOLDEN_CSV.read_bytes()


def test_csv_is_default_format_and_default_output_path(tmp_path):
    input_path = tmp_path / "x.csv"
    shutil.copy(FIXTURE, input_path)
    assert main([str(input_path)]) == 0
    assert (tmp_path / "x-actual.csv").read_bytes() == GOLDEN_CSV.read_bytes()


@pytest.mark.parametrize(
    "mutation, extra_args, message_part",
    [
        ("none", ["--skip-rows", "11"], "unexpected header"),
        ("extra_cell_in_row", [], "expected 19 columns"),
    ],
)
def test_csv_invalid_input_writes_nothing(
    tmp_path, capsys, mutation, extra_args, message_part
):
    input_path = tmp_path / "in.csv"
    output = tmp_path / "out.csv"
    write_mutated_fixture(input_path, mutation)
    assert main([str(input_path), "-o", str(output), *extra_args]) == 1
    assert message_part in capsys.readouterr().err
    assert not output.exists()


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
    export = read_export(FIXTURE, 12)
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


@pytest.mark.parametrize(
    "mutation, message_part",
    [
        ("empty_id_row_2", "line 15: empty ID operace"),
        ("duplicate_id_row_2_as_row_1", "line 15: duplicate ID operace 10000000001"),
        ("currency_eur_row_3", "line 16: currency EUR"),
        ("missing_metadata_bankId", "missing metadata 'bankId'"),
        ("bad_date_row_1", "line 14"),
        ("bad_amount_row_1", "line 14"),
    ],
)
def test_ofx_transactions_invalid(mutation, message_part):
    export = read_export(FIXTURE, 12)
    mutate_export(export, mutation)
    with pytest.raises(InputError) as excinfo:
        ofx_transactions(export)
    assert message_part in str(excinfo.value)
