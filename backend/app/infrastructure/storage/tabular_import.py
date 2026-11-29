"""Bound CSV and workbook parsing for multipart imports."""
import logging
from io import BytesIO
from zipfile import BadZipFile, ZipFile

import pandas as pd
from fastapi import HTTPException, UploadFile

from app.core.config import get_settings

MAX_IMPORT_ROWS = 5000
MAX_XLSX_MEMBERS = 1024
MAX_XLSX_EXPANDED_BYTES = 64 * 1024 * 1024
_STUDENT_HEALTH_HEADERS = {
    "allergy", "allergies", "blood_group", "blood_type", "health_notes",
    "alerji", "alerjiler", "kan_grubu", "sağlik_notu", "sağlik_notlari",
}


def _check_xlsx_archive(contents: BytesIO) -> None:
    try:
        with ZipFile(contents) as workbook:
            members = workbook.infolist()
            if len(members) > MAX_XLSX_MEMBERS or sum(item.file_size for item in members) > MAX_XLSX_EXPANDED_BYTES:
                raise HTTPException(status_code=413, detail="Excel arşivi işleme sınırını aşıyor")
    except (BadZipFile, OSError, ValueError):
        raise HTTPException(status_code=400, detail="Excel dosyası okunamadı") from None
    contents.seek(0)


async def read_tabular_import(
    file: UploadFile, *, formats: tuple[str, ...] = ("xlsx", "csv"), student_roster: bool = False,
) -> pd.DataFrame:
    _, dot, extension = (file.filename or "").lower().rpartition(".")
    if not dot or extension not in formats:
        allowed = ", ".join(f".{kind}" for kind in formats)
        raise HTTPException(status_code=400, detail=f"İzin verilen dosya biçimleri {allowed}.")

    limit = get_settings().max_upload_size_bytes
    contents = await file.read(limit + 1)
    if len(contents) > limit:
        raise HTTPException(status_code=413, detail="İçe aktarma dosyası boyut sınırını aşıyor")
    source = BytesIO(contents)
    if extension == "xlsx":
        _check_xlsx_archive(source)

    try:
        options = {"dtype": str, "keep_default_na": False, "nrows": MAX_IMPORT_ROWS + 1}
        if extension == "csv":
            table = pd.read_csv(source, encoding="utf-8-sig", **options)
        else:
            engine = "openpyxl" if extension == "xlsx" else "xlrd"
            table = pd.read_excel(source, engine=engine, **options)
    except Exception as exc:
        logging.getLogger(__name__).warning("import_file_parse_failed exception_type=%s", type(exc).__name__)
        raise HTTPException(status_code=400, detail="İçe aktarma dosyası okunamadı") from None

    if len(table) > MAX_IMPORT_ROWS:
        raise HTTPException(status_code=413, detail=f"Bir dosyada en fazla {MAX_IMPORT_ROWS} satır içe aktarılabilir")
    if student_roster:
        normalized_headers = {
            "_".join(str(header).casefold().replace("ı", "i").replace("-", " ").split())
            for header in table.columns
        }
        if normalized_headers & _STUDENT_HEALTH_HEADERS:
            raise HTTPException(
                status_code=400, detail="Öğrenci içe aktarma dosyası sağlık bilgisi sütunları içeremez.",
            )
    return table
