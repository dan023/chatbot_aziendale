"""Tipi comuni dell'estrazione del testo (FR-DOC-007, SRS §6.5)."""

from dataclasses import dataclass


class ExtractionError(Exception):
    """Il file non è leggibile o non contiene testo estraibile.

    Il messaggio finisce in `error_detail`: non deve contenere testo del documento.
    """


@dataclass(frozen=True)
class Segment:
    """Porzione di testo con la sua posizione nel documento.

    - PDF: `page`
    - DOCX: `section` (titolo corrente)
    - XLSX: `sheet` + `span` = (prima cella, ultima cella)
    - TXT: `span` = (prima riga, ultima riga)
    """

    text: str
    page: int | None = None
    sheet: str | None = None
    section: str | None = None
    span: tuple[str, str] | None = None

    @property
    def group_key(self) -> tuple[int | None, str | None, str | None]:
        """Segmenti con la stessa chiave possono finire nello stesso frammento."""
        return (self.page, self.sheet, self.section)
