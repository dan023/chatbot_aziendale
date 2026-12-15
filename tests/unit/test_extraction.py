"""FR-DOC-007, SRS §6.5: estrazione del testo con posizione e suddivisione in frammenti."""

from pathlib import Path

import pytest

from chatbot_aziendale.extraction.base import ExtractionError, Segment
from chatbot_aziendale.extraction.chunker import chunk_segments
from chatbot_aziendale.extraction.extractors import extract
from chatbot_aziendale.models.document import FileType
from tests import samples


def _extract(tmp_path: Path, file_type: FileType, data: bytes) -> list[Segment]:
    path = tmp_path / "f"
    path.write_bytes(data)
    return list(extract(path, file_type))


# --- PDF ---


def test_pdf_text_per_page(tmp_path: Path) -> None:
    segs = _extract(tmp_path, FileType.PDF, samples.pdf_bytes("Prima pagina", "", "Terza pagina"))
    assert [(s.page, s.text) for s in segs] == [(1, "Prima pagina"), (3, "Terza pagina")]


def test_pdf_without_text_yields_nothing(tmp_path: Path) -> None:
    assert _extract(tmp_path, FileType.PDF, samples.blank_pdf_bytes(2)) == []


def test_corrupted_pdf_raises_extraction_error(tmp_path: Path) -> None:
    with pytest.raises(ExtractionError):
        _extract(tmp_path, FileType.PDF, b"%PDF-1.7\nspazzatura\n%%EOF")


# --- DOCX ---


def test_docx_sections_and_tables(tmp_path: Path) -> None:
    data = samples.docx_bytes(
        sections={"Premessa": "Testo introduttivo.", "Condizioni": "Pagamento a 30 giorni."},
        table=[["Voce", "Importo"], ["Canone", "100"]],
    )
    segs = _extract(tmp_path, FileType.DOCX, data)
    by_section = [(s.section, s.text) for s in segs]
    assert ("Premessa", "Testo introduttivo.") in by_section
    assert ("Condizioni", "Pagamento a 30 giorni.") in by_section
    # la tabella è dopo l'ultimo titolo e mantiene righe e colonne
    assert ("Condizioni", "Voce | Importo\nCanone | 100") in by_section


def test_corrupted_docx_raises(tmp_path: Path) -> None:
    with pytest.raises(ExtractionError):
        _extract(tmp_path, FileType.DOCX, samples.zip_bytes({"[Content_Types].xml": b"x"}))


# --- XLSX ---


def test_xlsx_non_empty_cells_of_all_sheets(tmp_path: Path) -> None:
    """FR-DOC-007: celle non vuote di tutti i fogli, con foglio e intervallo."""
    data = samples.xlsx_bytes(
        sheets={
            "Listino": [["Prodotto", "Prezzo"], ["Penne", 1.5], [None, None], ["Fusilli", 2]],
            "Note": [[None, "Aggiornato a dicembre"]],
        }
    )
    segs = _extract(tmp_path, FileType.XLSX, data)
    assert [(s.sheet, s.span, s.text) for s in segs] == [
        ("Listino", ("A1", "B1"), "A1=Prodotto | B1=Prezzo"),
        ("Listino", ("A2", "B2"), "A2=Penne | B2=1.5"),
        ("Listino", ("A4", "B4"), "A4=Fusilli | B4=2"),
        ("Note", ("B1", "B1"), "B1=Aggiornato a dicembre"),
    ]


# --- TXT ---


def test_txt_utf8_and_line_ranges(tmp_path: Path) -> None:
    text = "\n".join(f"riga {i} è qui" for i in range(1, 46))
    segs = _extract(tmp_path, FileType.TXT, text.encode())
    assert [s.span for s in segs] == [("1", "20"), ("21", "40"), ("41", "45")]
    assert segs[0].text.startswith("riga 1 è qui")


def test_txt_windows_1252_fallback(tmp_path: Path) -> None:
    segs = _extract(tmp_path, FileType.TXT, "perché così".encode("cp1252"))
    assert segs[0].text == "perché così"


def test_txt_strips_utf8_bom(tmp_path: Path) -> None:
    segs = _extract(tmp_path, FileType.TXT, "﻿ciao".encode())
    assert segs[0].text == "ciao"


# --- Chunker ---


def test_small_segments_with_same_position_are_merged() -> None:
    segs = [Segment("uno", page=1), Segment("due", page=1), Segment("tre", page=2)]
    chunks = chunk_segments(segs, size=100, overlap=10, max_chars=10_000)
    assert [(c.page, c.text) for c in chunks] == [(1, "uno\ndue"), (2, "tre")]
    assert [c.ordinal for c in chunks] == [0, 1]


def test_chunks_never_cross_sheets_and_keep_cell_range() -> None:
    segs = [
        Segment("A1=x", sheet="S1", span=("A1", "A1")),
        Segment("A2=y", sheet="S1", span=("A2", "B2")),
        Segment("A1=z", sheet="S2", span=("A1", "A1")),
    ]
    chunks = chunk_segments(segs, size=100, overlap=0, max_chars=10_000)
    assert [(c.sheet, c.span) for c in chunks] == [("S1", ("A1", "B2")), ("S2", ("A1", "A1"))]


def test_long_segment_split_on_sentences_with_overlap() -> None:
    sentences = [f"Frase numero {i} con un po' di testo." for i in range(40)]
    chunks = chunk_segments(
        [Segment(" ".join(sentences), page=1)], size=200, overlap=40, max_chars=10_000
    )
    assert len(chunks) > 5
    assert all(len(c.text) <= 200 for c in chunks)
    assert all(c.page == 1 for c in chunks)
    # i tagli cadono a fine frase e nessun testo va perso
    assert all(c.text.endswith(".") for c in chunks)
    joined = " ".join(c.text for c in chunks)
    assert all(s in joined for s in sentences)
    # sovrapposizione: l'inizio di ogni frammento compare nel precedente
    assert chunks[1].text.split()[0] in chunks[0].text


def test_text_without_spaces_is_still_split() -> None:
    chunks = chunk_segments([Segment("x" * 1000)], size=300, overlap=50, max_chars=10_000)
    assert all(len(c.text) <= 300 for c in chunks)
    assert sum(len(c.text) for c in chunks) >= 1000


def test_max_extracted_chars_truncates() -> None:
    segs = [Segment("a" * 100, page=i) for i in range(1, 11)]
    chunks = chunk_segments(segs, size=1000, overlap=0, max_chars=250)
    assert sum(len(c.text) for c in chunks) == 250
