"""Ricerca dei frammenti pertinenti nell'indice full-text locale (FR-AI-002, FR-AI-003, FR-AI-006).

La domanda viene ridotta alle radici delle parole significative (stemming e stopword
italiane di Postgres) e cercata in OR: `websearch_to_tsquery` richiederebbe tutte le
parole e fallirebbe su domande naturali come "Qual è il prezzo delle penne?", dove
"qual" non compare nel documento. L'ordinamento per `ts_rank_cd` premia i frammenti
che contengono più termini e più vicini tra loro.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import bindparam, text
from sqlalchemy.ext.asyncio import AsyncSession

from chatbot_aziendale.models.chunk import FTS_CONFIG


@dataclass(frozen=True)
class SearchHit:
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_name: str
    document_title: str | None
    text: str
    page: int | None
    sheet: str | None
    section: str | None
    cell_range: str | None
    line_range: str | None
    score: float
    document_note: str | None = None  # nota per l'AI del documento, anche se non trovata
    is_note: bool = False  # il testo è la nota, non un frammento del documento


# Le radici sono già normalizzate: si ricompongono con la config 'simple' per non
# applicare lo stemming due volte. quote_literal protegge da caratteri speciali.
# S608: nel testo SQL finiscono solo costanti del codice (FTS_CONFIG, _BY_*); la domanda
# dell'utente e gli ID passano sempre come parametri.
#
# Oltre ai frammenti si cercano le note per l'AI (FR-META-007): una nota trovata è un
# risultato a sé, con l'ID del documento al posto di quello del frammento.
_QUERY = f"""
WITH q AS (
    SELECT to_tsquery('simple', coalesce(array_to_string(array(
        SELECT quote_literal(lexeme)
        FROM unnest(tsvector_to_array(to_tsvector('{FTS_CONFIG}', :query))) AS lexeme
    ), ' | '), '')) AS tsq
), hits AS (
    SELECT c.id, c.document_id, d.original_name, d.title, c.text,
           c.page, c.sheet, c.section, c.cell_range, c.line_range,
           ts_rank_cd(c.search_vector, q.tsq, 32) AS score,
           d.ai_notes, false AS is_note, c.ordinal
    FROM document_chunks c
    JOIN documents d ON d.id = c.document_id
    CROSS JOIN q
    WHERE c.search_vector @@ q.tsq
      AND d.status = 'ready'
      {{filters}}
    UNION ALL
    SELECT d.id, d.id, d.original_name, d.title, d.ai_notes,
           NULL, NULL, NULL, NULL, NULL,
           ts_rank_cd(d.ai_notes_vector, q.tsq, 32),
           d.ai_notes, true, -1
    FROM documents d
    CROSS JOIN q
    WHERE d.ai_notes_vector @@ q.tsq
      AND d.status = 'ready'
      {{filters}}
)
SELECT id, document_id, original_name, title, text,
       page, sheet, section, cell_range, line_range, score, ai_notes, is_note
FROM hits
ORDER BY score DESC, document_id, ordinal
LIMIT :limit
"""  # noqa: S608

# Frammenti iniziali dei documenti trovati solo grazie alla nota
_LEADING = text("""
SELECT c.id, c.document_id, d.original_name, d.title, c.text,
       c.page, c.sheet, c.section, c.cell_range, c.line_range,
       0.0 AS score, d.ai_notes, false AS is_note
FROM document_chunks c
JOIN documents d ON d.id = c.document_id
WHERE c.document_id IN :document_ids AND c.ordinal < :count AND d.status = 'ready'
ORDER BY c.document_id, c.ordinal
""").bindparams(bindparam("document_ids", expanding=True))
LEADING_CHUNKS = 3

_BY_DOCUMENTS = "AND d.id IN :document_ids"
_BY_CATEGORIES = """AND EXISTS (
    SELECT 1 FROM document_categories dc
    WHERE dc.document_id = d.id AND dc.category_id IN :category_ids
)"""


async def search_chunks(
    session: AsyncSession,
    query: str,
    *,
    limit: int,
    document_ids: Sequence[uuid.UUID] | None = None,
    category_ids: Sequence[uuid.UUID] | None = None,
    min_score: float = 0.0,
) -> list[SearchHit]:
    """Senza filtri cerca in tutti i documenti disponibili. Con entrambi i filtri,
    un frammento deve rispettarli entrambi."""
    filters: list[str] = []
    params: dict[str, object] = {"query": query, "limit": limit}
    expanding: list[str] = []
    if document_ids:
        filters.append(_BY_DOCUMENTS)
        params["document_ids"] = list(document_ids)
        expanding.append("document_ids")
    if category_ids:
        filters.append(_BY_CATEGORIES)
        params["category_ids"] = list(category_ids)
        expanding.append("category_ids")

    stmt = text(_QUERY.format(filters="\n  ".join(filters)))
    if expanding:
        stmt = stmt.bindparams(*(bindparam(name, expanding=True) for name in expanding))
    rows = (await session.execute(stmt, params)).all()
    return await _expand_notes(session, [SearchHit(*row) for row in rows if row.score >= min_score])


async def _expand_notes(session: AsyncSession, hits: list[SearchHit]) -> list[SearchHit]:
    """Se di un documento è stata trovata solo la nota ("qui ci sono i costi di trasferta"),
    aggiunge subito dopo l'inizio del documento: la nota da sola direbbe dove si trova
    la risposta, ma non la risposta."""
    with_text = {h.document_id for h in hits if not h.is_note}
    note_only = [h.document_id for h in hits if h.is_note and h.document_id not in with_text]
    if not note_only:
        return hits
    rows = (
        await session.execute(_LEADING, {"document_ids": note_only, "count": LEADING_CHUNKS})
    ).all()
    leading: dict[uuid.UUID, list[SearchHit]] = {}
    for row in rows:
        leading.setdefault(row.document_id, []).append(SearchHit(*row))
    expanded: list[SearchHit] = []
    for hit in hits:
        expanded.append(hit)
        if hit.is_note:
            expanded += leading.get(hit.document_id, [])
    return expanded


async def count_terms(session: AsyncSession, query: str) -> int:
    """Termini significativi della domanda (radici, senza stopword)."""
    stmt = text(
        f"SELECT coalesce(array_length(tsvector_to_array(to_tsvector('{FTS_CONFIG}', :q)), 1), 0)"
    )
    return int(await session.scalar(stmt, {"q": query}) or 0)
