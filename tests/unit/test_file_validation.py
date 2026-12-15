"""FR-DOC-001, FR-DOC-003, FR-DOC-004, NFR-SEC-003: validazione dei file."""

from pathlib import Path

import pytest

from chatbot_aziendale.models.document import FileType
from chatbot_aziendale.services.file_validation import (
    FileValidationError,
    safe_display_name,
    validate_file,
)
from tests import samples

MAX = 10 * 1024 * 1024


def _validate(tmp_path: Path, name: str, data: bytes, max_size: int = MAX):
    path = tmp_path / "f"
    path.write_bytes(data)
    return validate_file(path, filename=name, size=len(data), max_size=max_size)


@pytest.mark.parametrize("ext", ["pdf", "docx", "xlsx", "txt"])
def test_valid_files_accepted(tmp_path: Path, ext: str) -> None:
    result = _validate(tmp_path, f"documento.{ext}", samples.VALID[ext]())
    assert result.file_type is FileType(ext)
    assert result.mime_type == FileType(ext).mime_type


def test_extension_is_case_insensitive(tmp_path: Path) -> None:
    assert _validate(tmp_path, "REPORT.PDF", samples.pdf_bytes()).file_type is FileType.PDF


@pytest.mark.parametrize("name", ["foto.png", "script.exe", "archivio.zip", "vecchio.doc", "senza"])
def test_unsupported_extensions_rejected(tmp_path: Path, name: str) -> None:
    with pytest.raises(FileValidationError) as exc:
        _validate(tmp_path, name, b"qualcosa")
    assert exc.value.code == "unsupported_file_type"
    assert ".pdf" in exc.value.message  # l'errore spiega cosa è ammesso


@pytest.mark.parametrize(
    ("name", "data"),
    [
        ("finto.pdf", b"non sono un pdf"),
        ("finto.pdf", samples.docx_bytes()),
        ("finto.docx", b"testo semplice"),
        ("finto.docx", samples.xlsx_bytes()),  # zip valido ma non è un DOCX
        ("finto.xlsx", samples.docx_bytes()),
        ("rotto.docx", samples.docx_bytes()[:500]),  # zip troncato
        ("rotto.pdf", samples.pdf_bytes()[:200]),  # manca %%EOF
    ],
)
def test_content_must_match_extension(tmp_path: Path, name: str, data: bytes) -> None:
    with pytest.raises(FileValidationError) as exc:
        _validate(tmp_path, name, data)
    assert exc.value.code == "corrupted_file"


@pytest.mark.parametrize(
    "data", [b"\x00\x01\x02binario", samples.pdf_bytes(), samples.docx_bytes(), b"MZ\x90\x00"]
)
def test_txt_must_be_text(tmp_path: Path, data: bytes) -> None:
    with pytest.raises(FileValidationError) as exc:
        _validate(tmp_path, "note.txt", data)
    assert exc.value.code == "content_mismatch"


def test_empty_file_rejected(tmp_path: Path) -> None:
    with pytest.raises(FileValidationError) as exc:
        _validate(tmp_path, "vuoto.txt", b"")
    assert exc.value.code == "empty_file"


def test_too_large_rejected(tmp_path: Path) -> None:
    with pytest.raises(FileValidationError) as exc:
        _validate(tmp_path, "grande.txt", b"a" * 2000, max_size=1000)
    assert exc.value.code == "file_too_large"


def test_zip_bomb_rejected(tmp_path: Path) -> None:
    bomb = samples.zip_bytes(
        {
            "[Content_Types].xml": b"<x/>",
            "word/document.xml": b"<x/>",
            "word/big.xml": b"0" * 50_000_000,
        }
    )
    with pytest.raises(FileValidationError) as exc:
        _validate(tmp_path, "bomba.docx", bomb)
    assert exc.value.code == "suspicious_file"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("contratto.pdf", "contratto.pdf"),
        ("../../etc/passwd.txt", "passwd.txt"),
        ("C:\\Users\\mario\\bilancio.xlsx", "bilancio.xlsx"),
        ("nome\x00con\ncontrollo.txt", "nomeconcontrollo.txt"),
        # la "/" del tag di chiusura è trattata come separatore di percorso
        ("<script>alert(1)</script>.txt", "script>.txt"),
    ],
)
def test_safe_display_name(raw: str, expected: str) -> None:
    """Solo il nome base, senza percorsi né caratteri di controllo.
    L'escaping HTML resta compito della UI (React lo fa di default)."""
    assert safe_display_name(raw) == expected


@pytest.mark.parametrize("raw", [None, "", "   ", "..", "/"])
def test_invalid_names_rejected(raw: str | None) -> None:
    with pytest.raises(FileValidationError):
        safe_display_name(raw)
