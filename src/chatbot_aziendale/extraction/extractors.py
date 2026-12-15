"""Estrattori per formato. Funzioni sincrone e CPU-bound: eseguirle in un thread."""

import logging
from collections.abc import Iterator
from pathlib import Path

import docx
import openpyxl
from docx.document import Document as DocxDocument
from docx.table import Table
from docx.text.paragraph import Paragraph
from openpyxl.utils import get_column_letter
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from chatbot_aziendale.extraction.base import ExtractionError, Segment
from chatbot_aziendale.models.document import FileType

logger = logging.getLogger(__name__)

_TXT_LINES_PER_SEGMENT = 20


def _clean(text: str) -> str:
    # Spazi multipli e caratteri di controllo non aggiungono nulla alla ricerca
    text = "".join(ch if ch.isprintable() or ch in "\n\t" else " " for ch in text)
    lines = (" ".join(line.split()) for line in text.splitlines())
    return "\n".join(line for line in lines if line)


# --- PDF ---


def extract_pdf(path: Path) -> Iterator[Segment]:
    try:
        reader = PdfReader(path)
        if reader.is_encrypted and not reader.decrypt(""):
            raise ExtractionError("PDF protetto da password")
        pages = reader.pages
    except PdfReadError as exc:
        raise ExtractionError(f"PDF non leggibile: {type(exc).__name__}") from exc

    for number, page in enumerate(pages, start=1):
        try:
            text = _clean(page.extract_text() or "")
        except Exception as exc:  # una pagina rotta non deve bloccare le altre
            logger.warning(
                "pdf_page_unreadable", extra={"page": number, "error": type(exc).__name__}
            )
            continue
        if text:
            yield Segment(text=text, page=number)


# --- DOCX ---


def _iter_block_items(document: DocxDocument) -> Iterator[Paragraph | Table]:
    """Paragrafi e tabelle nell'ordine in cui compaiono nel documento."""
    body = document.element.body
    for child in body.iterchildren():
        if child.tag.endswith("}p"):
            yield Paragraph(child, document)
        elif child.tag.endswith("}tbl"):
            yield Table(child, document)


def _is_heading(paragraph: Paragraph) -> bool:
    name = (paragraph.style.name if paragraph.style is not None else "") or ""
    return name.lower().startswith(("heading", "titolo", "title"))


def _table_text(table: Table) -> str:
    rows = []
    for row in table.rows:
        cells: list[str] = []
        for cell in row.cells:
            value = " ".join(cell.text.split())
            if value and (not cells or cells[-1] != value):  # celle unite ripetute
                cells.append(value)
        if cells:
            rows.append(" | ".join(cells))
    return "\n".join(rows)


def extract_docx(path: Path) -> Iterator[Segment]:
    try:
        document = docx.Document(str(path))
    except Exception as exc:
        raise ExtractionError(f"DOCX non leggibile: {type(exc).__name__}") from exc

    section: str | None = None
    for block in _iter_block_items(document):
        if isinstance(block, Paragraph):
            text = _clean(block.text)
            if not text:
                continue
            if _is_heading(block):
                section = text[:255]
            yield Segment(text=text, section=section)
        else:
            text = _clean(_table_text(block))
            if text:
                yield Segment(text=text, section=section)


# --- XLSX ---


def _format_cell(value: object) -> str:
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def extract_xlsx(path: Path) -> Iterator[Segment]:
    """FR-DOC-007: tutte le celle non vuote di tutti i fogli leggibili.

    Ogni riga diventa un segmento `A1=valore | B1=valore` così la risposta può citare
    il foglio e l'intervallo di celle.
    """
    # File aperto e non percorso: openpyxl rifiuta i nomi senza estensione .xlsx,
    # e nello storage i file hanno un nome interno (UUID) senza estensione.
    fh = path.open("rb")
    try:
        wb = openpyxl.load_workbook(fh, read_only=True, data_only=True)
    except Exception as exc:
        fh.close()
        raise ExtractionError(f"XLSX non leggibile: {type(exc).__name__}") from exc

    try:
        for ws in wb.worksheets:
            try:
                for row in ws.iter_rows():
                    cells = []
                    for cell in row:
                        if cell.value is None or getattr(cell, "column", None) is None:
                            continue
                        value = _format_cell(cell.value)
                        if value:
                            ref = f"{get_column_letter(cell.column)}{cell.row}"
                            cells.append((ref, value))
                    if cells:
                        text = " | ".join(f"{ref}={value}" for ref, value in cells)
                        yield Segment(
                            text=_clean(text), sheet=ws.title, span=(cells[0][0], cells[-1][0])
                        )
            except Exception as exc:  # foglio non leggibile: si prosegue con gli altri
                logger.warning("xlsx_sheet_unreadable", extra={"error": type(exc).__name__})
    finally:
        wb.close()
        fh.close()


# --- TXT ---


def _decode(data: bytes) -> str:
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")


def extract_txt(path: Path) -> Iterator[Segment]:
    lines = _decode(path.read_bytes()).splitlines()
    for start in range(0, len(lines), _TXT_LINES_PER_SEGMENT):
        block = lines[start : start + _TXT_LINES_PER_SEGMENT]
        text = _clean("\n".join(block))
        if text:
            yield Segment(text=text, span=(str(start + 1), str(start + len(block))))


EXTRACTORS = {
    FileType.PDF: extract_pdf,
    FileType.DOCX: extract_docx,
    FileType.XLSX: extract_xlsx,
    FileType.TXT: extract_txt,
}


def extract(path: Path, file_type: FileType) -> Iterator[Segment]:
    return EXTRACTORS[file_type](path)
