"""Genera file di esempio validi e non validi per i test (niente binari nel repo)."""

import io
import zipfile

import docx
import openpyxl
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject


def pdf_bytes(*pages: str) -> bytes:
    """Un PDF con una pagina per argomento (testo latin-1, font standard)."""
    writer = PdfWriter()
    for text in pages or ("Contenuto di prova",):
        page = writer.add_blank_page(width=595, height=842)
        font = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }
        )
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
        )
        stream = DecodedStreamObject()
        escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        stream.set_data(f"BT /F1 12 Tf 72 770 Td ({escaped}) Tj ET".encode("latin-1"))
        page[NameObject("/Contents")] = writer._add_object(stream)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def blank_pdf_bytes(pages: int = 1) -> bytes:
    """PDF senza testo, come una scansione: richiederebbe OCR."""
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=595, height=842)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def docx_bytes(
    text: str = "Contenuto di prova",
    *,
    sections: dict[str, str] | None = None,
    table: list[list[str]] | None = None,
) -> bytes:
    document = docx.Document()
    if sections is None:
        document.add_heading("Titolo", level=1)
        document.add_paragraph(text)
    else:
        for heading, body in sections.items():
            document.add_heading(heading, level=1)
            document.add_paragraph(body)
    if table:
        t = document.add_table(rows=len(table), cols=len(table[0]))
        for r, row in enumerate(table):
            for c, value in enumerate(row):
                t.cell(r, c).text = value
    buf = io.BytesIO()
    document.save(buf)
    return buf.getvalue()


def xlsx_bytes(
    rows: list[list[object]] | None = None, *, sheets: dict[str, list[list[object]]] | None = None
) -> bytes:
    wb = openpyxl.Workbook()
    sheets = sheets or {"Foglio1": rows or [["Prodotto", "Prezzo"], ["Penne", 1.5]]}
    first = True
    for title, data in sheets.items():
        ws = wb.active if first else wb.create_sheet()
        first = False
        ws.title = title
        for row in data:
            ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def txt_bytes(text: str = "Contenuto di prova àèìòù") -> bytes:
    return text.encode("utf-8")


def zip_bytes(names: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in names.items():
            zf.writestr(name, data)
    return buf.getvalue()


VALID = {
    "pdf": pdf_bytes,
    "docx": docx_bytes,
    "xlsx": xlsx_bytes,
    "txt": txt_bytes,
}
