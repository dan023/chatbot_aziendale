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


# Le radici sono già normalizzate: si ricompongono con la config 'simple' per non
# applicare lo stemming due volte. quote_literal protegge da caratteri speciali.
# S608: nel testo SQL finiscono solo costanti del codice (FTS_CONFIG, _BY_*); la domanda
# dell'utente e gli ID passano sempre come parametri.
_QUERY = f"""
WITH q AS (
    SELECT to_tsquery('simple', coalesce(array_to_string(array(
        SELECT quote_literal(lexeme)
        FROM unnest(tsvector_to_array(to_tsvector('{FTS_CONFIG}', :query))) AS lexeme
    ), ' | '), '')) AS tsq
)
SELECT c.id, c.document_id, d.original_name, d.title, c.text,
       c.page, c.sheet, c.section, c.cell_range, c.line_range,
       ts_rank_cd(c.search_vector, q.tsq, 32) AS score
FROM document_chunks c
JOIN documents d ON d.id = c.document_id
CROSS JOIN q
WHERE c.search_vector @@ q.tsq
  AND d.status = 'ready'
  {{filters}}
ORDER BY score DESC, c.document_id, c.ordinal
LIMIT :limit
"""  # noqa: S608

_BY_DOCUMENTS = "AND c.document_id IN :document_ids"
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
    return [SearchHit(*row) for row in rows if row.score >= min_score]


async def count_terms(session: AsyncSession, query: str) -> int:
    """Termini significativi della domanda (radici, senza stopword)."""
    stmt = text(
        f"SELECT coalesce(array_length(tsvector_to_array(to_tsvector('{FTS_CONFIG}', :q)), 1), 0)"
    )
    return int(await session.scalar(stmt, {"q": query}) or 0)
