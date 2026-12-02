"""Bounded multipart reads shared by document upload endpoints."""
from io import BytesIO
from zipfile import BadZipFile, ZipFile

from fastapi import UploadFile

from app.core.config import get_settings
from app.core.exceptions import ValidationException


MAX_OFFICE_ARCHIVE_MEMBERS = 4096
MAX_OFFICE_EXPANDED_BYTES = 128 * 1024 * 1024


def upload_name(file: UploadFile) -> str:
    name = (file.filename or "").replace("\\", "/").rsplit("/", 1)[-1].strip()
    if not name or len(name) > 255 or any(ord(char) < 32 for char in name):
        raise ValidationException("Geçerli bir dosya adı gerekli")
    return name


async def read_upload(
    file: UploadFile, extensions: set[str] | None = None, *, max_size_mb: int | None = None,
) -> tuple[str, bytes]:
    settings = get_settings()
    name = upload_name(file)
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    allowed = extensions if extensions is not None else set(settings.allowed_file_types_list)
    if ext not in allowed:
        raise ValidationException("İzin verilmeyen dosya türü")
    # A single over-limit chunk is sufficient; never read an unbounded upload.
    maximum = settings.MAX_UPLOAD_SIZE_MB if max_size_mb is None else min(max_size_mb, settings.MAX_UPLOAD_SIZE_MB)
    limit = maximum * 1024 * 1024
    content = await file.read(limit + 1)
    if len(content) > limit:
        raise ValidationException(f"Dosya boyutu {maximum}MB limitini aşıyor")
    if not content:
        raise ValidationException("Boş dosya yüklenemez")
    validate_upload_content(ext, content)
    return name, content


def validate_upload_content(ext: str, content: bytes) -> None:
    signatures = {"pdf": b"%PDF-", "jpg": b"\xff\xd8\xff", "jpeg": b"\xff\xd8\xff",
        "png": b"\x89PNG\r\n\x1a\n"}
    if ext in signatures and not content.startswith(signatures[ext]):
        raise ValidationException("Dosya içeriği uzantısıyla eşleşmiyor")
    if ext in {"docx", "pptx"}:
        try:
            with ZipFile(BytesIO(content)) as archive:
                members = archive.infolist()
        except (BadZipFile, OSError, ValueError):
            raise ValidationException("Geçersiz Office belgesi") from None
        if (len(members) > MAX_OFFICE_ARCHIVE_MEMBERS
                or sum(item.file_size for item in members) > MAX_OFFICE_EXPANDED_BYTES):
            raise ValidationException("Office arşivi işleme sınırını aşıyor")
        names = {item.filename for item in members}
        document = "word/document.xml" if ext == "docx" else "ppt/presentation.xml"
        if len(names) != len(members) or "[Content_Types].xml" not in names or document not in names:
            raise ValidationException("Geçersiz Office belgesi")
