import csv
from io import BytesIO, StringIO

from openpyxl import load_workbook

from app.infrastructure.reports.tabular_export import export_rows


def test_export_preserves_values_and_prevents_formula_execution():
    rows = [
        {"student": "=2+2", "amount": 120.50},
        {"student": "  ＝2+2", "amount": -10},
        {"student": '\tAd, "Soyad"', "amount": 0},
    ]
    result = export_rows(rows, "csv")
    assert list(csv.reader(StringIO(result.removeprefix("\ufeff")))) == [
        ["student", "amount"],
        ["'=2+2", "120.5"],
        ["'  ＝2+2", "-10"],
        ["'\tAd, \"Soyad\"", "0"],
    ]
    workbook = load_workbook(BytesIO(export_rows(rows, "excel")))
    assert workbook.active["A2"].data_type == "s"
    assert workbook.active["A2"].value == "=2+2"
    assert workbook.active["B2"].value == 120.50
    assert workbook.active["B3"].value == -10
    assert workbook.active["A4"].value == '\tAd, "Soyad"'
