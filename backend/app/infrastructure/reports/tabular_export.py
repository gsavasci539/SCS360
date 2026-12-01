"""Render the same scoped rows used by the report API as CSV or XLSX."""
import csv
import re
from io import BytesIO, StringIO
from itertools import chain


_CSV_TEXT_PREFIX = re.compile(r"^[\s\ufeff]*[\t\r\n=+\-@＝＋－＠]")


def _csv_cell(value):
    if isinstance(value, str) and _CSV_TEXT_PREFIX.match(value):
        return "'" + value
    return value


def export_rows(rows: list[dict], format: str) -> str | bytes:
    columns = list(dict.fromkeys(key for row in rows for key in row))
    if format == "csv":
        buffer = StringIO(newline="")
        writer = csv.writer(buffer, quoting=csv.QUOTE_ALL)
        writer.writerow(_csv_cell(key) for key in columns)
        writer.writerows([_csv_cell(row.get(key)) for key in columns] for row in rows)
        return "\ufeff" + buffer.getvalue()
    from openpyxl import Workbook
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Rapor"
    table = chain((columns,), ([row.get(key) for key in columns] for row in rows))
    for row_index, row in enumerate(table, start=1):
        for column_index, value in enumerate(row, start=1):
            cell = sheet.cell(row=row_index, column=column_index, value=value)
            if isinstance(value, str):
                cell.data_type = "s"
    buffer = BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()
