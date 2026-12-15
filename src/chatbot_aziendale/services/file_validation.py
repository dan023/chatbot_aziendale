"""Validazione dei file caricati (FR-DOC-001, FR-DOC-003, FR-DOC-004, NFR-SEC-003).

Il tipo è dedotto dal contenuto reale, non dal Content-Type dichiarato dal client,
e deve coincidere con l'estensione. Il controllo di integrità è minimo: struttura
del contenitore e intestazione. L'analisi completa avviene durante l'indicizzazione.
"""

import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePath

from chatbot_aziendale.models.document import FileType

_HEAD = 8192
_PDF_EOF_WINDOW = 8192
_ZIP_REQUIRED = {
    FileType.DOCX: "word/document.xml",
    FileType.XLSX: "xl/workbook.xml",
}
# Limiti contro gli zip bomb: un DOCX/XLSX normale ha poche centinaia di voci
_ZIP_MAX_ENTRIES = 10_000
_ZIP_MAX_RATIO = 200


class FileValidationError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class ValidatedFile:
    file_type: FileType
    mime_type: str


def file_type_from_name(filename: str) -> FileType:
    suffix = PurePath(filename).suffix.lower().lstrip(".")
    try:
        return FileType(suffix)
    except ValueError:
        allowed = ", ".join(f".{t.value}" for t in FileType)
        raise FileValidationError(
            "unsupported_file_type",
            f"Formato non supportato. Formati ammessi: {allowed}",
        ) from None


def safe_display_name(filename: str | None) -> str:
    """Nome originale da conservare nei metadati: solo il nome base, senza percorsi
    né caratteri di controllo (NFR-SEC-004)."""
    name = PurePath((filename or "").replace("\\", "/")).name
    name = "".join(ch for ch in name if ch.isprintable()).strip()
    if not name or name in {".", ".."}:
        raise FileValidationError("invalid_filename", "Nome del file non valido")
    return name[:255]


def _corrupted(kind: str) -> FileValidationError:
    return FileValidationError("corrupted_file", f"Il file non è un {kind} valido o è danneggiato")


def _check_pdf(path: Path, size: int) -> None:
    with path.open("rb") as f:
        head = f.read(1024)
        f.seek(max(0, size - _PDF_EOF_WINDOW))
        tail = f.read()
    if b"%PDF-" not in head or b"%%EOF" not in tail:
        raise _corrupted("PDF")


def _check_ooxml(path: Path, file_type: FileType) -> None:
    kind = file_type.value.upper()
    if not zipfile.is_zipfile(path):
        raise _corrupted(kind)
    try:
        with zipfile.ZipFile(path) as zf:
            infos = zf.infolist()
            if len(infos) > _ZIP_MAX_ENTRIES:
                raise _corrupted(kind)
            compressed = sum(i.compress_size for i in infos) or 1
            if sum(i.file_size for i in infos) / compressed > _ZIP_MAX_RATIO:
                raise FileValidationError(
                    "suspicious_file", "Il file ha un rapporto di compressione anomalo"
                )
            names = {i.filename for i in infos}
            if "[Content_Types].xml" not in names or _ZIP_REQUIRED[file_type] not in names:
                raise _corrupted(kind)
    except zipfile.BadZipFile as exc:
        raise _corrupted(kind) from exc


def _check_txt(path: Path) -> None:
    with path.open("rb") as f:
        head = f.read(_HEAD)
    # Contenuto binario (NUL) o un altro formato rinominato in .txt
    if b"\x00" in head or head.startswith((b"%PDF-", b"PK\x03\x04", b"\x7fELF", b"MZ")):
        raise FileValidationError(
            "content_mismatch", "Il contenuto del file non corrisponde a un file di testo"
        )


def validate_file(path: Path, *, filename: str, size: int, max_size: int) -> ValidatedFile:
    """Eseguire in un thread: legge il file da disco."""
    file_type = file_type_from_name(filename)
    if size == 0:
        raise FileValidationError("empty_file", "Il file è vuoto")
    if size > max_size:
        raise FileValidationError(
            "file_too_large", f"Il file supera la dimensione massima di {max_size // 1_048_576} MB"
        )
    if file_type is FileType.PDF:
        _check_pdf(path, size)
    elif file_type is FileType.TXT:
        _check_txt(path)
    else:
        _check_ooxml(path, file_type)
    return ValidatedFile(file_type=file_type, mime_type=file_type.mime_type)
