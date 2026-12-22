import shutil
from pathlib import Path

import pytest

from fio_csv_to_actual import main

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
