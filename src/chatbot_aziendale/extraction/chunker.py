"""Suddivisione del testo estratto in frammenti indicizzabili (SRS §6.5).

I segmenti consecutivi con la stessa posizione (pagina, foglio, sezione) vengono
accorpati fino a `size` caratteri; i segmenti troppo lunghi vengono spezzati su
confini di frase o di parola, con una sovrapposizione di `overlap` caratteri.
Un frammento non attraversa mai due pagine, fogli o sezioni diversi: così ogni
fonte citata ha una posizione precisa.
"""

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass

from chatbot_aziendale.extraction.base import Segment

_BREAKS = re.compile(r"(?<=[.!?;:])\s+|\n+")


@dataclass(frozen=True)
class ChunkData:
    ordinal: int
    text: str
    page: int | None
    sheet: str | None
    section: str | None
    span: tuple[str, str] | None


def _split_long(text: str, size: int, overlap: int) -> Iterator[str]:
    """Spezza un testo più lungo di `size` preferendo la fine di una frase."""
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            window = text[start:end]
            cut = max((m.end() for m in _BREAKS.finditer(window)), default=0)
            if cut < size // 2:  # nessuna frase utile: si taglia su uno spazio
                cut = window.rfind(" ")
            if cut > size // 4:
                end = start + cut
        piece = text[start:end].strip()
        if piece:
            yield piece
        if end >= len(text):
            break
        next_start = end - overlap
        # sovrapposizione allineata a un inizio di parola
        space = text.find(" ", next_start, end)
        start = space + 1 if space != -1 else max(next_start, start + 1)


def chunk_segments(
    segments: Iterable[Segment], *, size: int, overlap: int, max_chars: int
) -> list[ChunkData]:
    chunks: list[ChunkData] = []
    buf: list[Segment] = []
    total = 0

    def flush() -> None:
        if not buf:
            return
        first, last = buf[0], buf[-1]
        text = "\n".join(s.text for s in buf)
        span = (first.span[0], last.span[1]) if first.span and last.span else None
        for piece in _split_long(text, size, overlap):
            chunks.append(
                ChunkData(
                    ordinal=len(chunks),
                    text=piece,
                    page=first.page,
                    sheet=first.sheet,
                    section=first.section,
                    span=span,
                )
            )
        buf.clear()

    for seg in segments:
        if total >= max_chars:
            break
        text = seg.text[: max_chars - total]
        total += len(text)
        seg = Segment(text, seg.page, seg.sheet, seg.section, seg.span)
        current = sum(len(s.text) + 1 for s in buf)
        if buf and (buf[0].group_key != seg.group_key or current + len(seg.text) > size):
            flush()
        buf.append(seg)
    flush()
    return chunks
