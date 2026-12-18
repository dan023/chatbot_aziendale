"""Ricerca dei frammenti pertinenti nell'indice full-text locale (FR-AI-002, FR-AI-003, FR-AI-006).

La domanda viene ridotta alle radici delle parole significative (stemming e stopword
italiane di Postgres) e cercata in OR: `websearch_to_tsquery` richiederebbe tutte le
parole e fallirebbe su domande naturali come "Qual è il prezzo delle penne?", dove
"qual" non compare nel documento. L'ordinamento per `ts_rank_cd` premia i frammenti
che contengono più termini e più vicini tra loro.
"""

import uuid
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import String, bindparam, text
from sqlalchemy.dialects.postgresql import ARRAY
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
    # Il testo è una nota sul documento, non un suo frammento. `chunk_id` è l'ID del
    # documento per la nota principale, l'ID della nota per quelle aggiuntive.
    is_note: bool = False
    note_author: str | None = None
    note_date: datetime | None = None

    @property
    def is_main_note(self) -> bool:
        return self.is_note and self.chunk_id == self.document_id


MAX_NOTE_HITS = 4

# Le radici sono già normalizzate: si ricompongono con la config 'simple' per non
# applicare lo stemming due volte. quote_literal protegge da caratteri speciali.
# S608: nel testo SQL finiscono solo costanti del codice (FTS_CONFIG, _BY_*); la domanda
# dell'utente e gli ID passano sempre come parametri.
#
# Oltre ai frammenti si cercano le note, principale e aggiuntive (FR-META-005). Hanno un
# limite proprio: tante note simili non devono togliere posto al testo del documento.
_QUERY = f"""
WITH q AS (
    SELECT to_tsquery('simple', coalesce(array_to_string(array(
        SELECT quote_literal(lexeme)
        FROM unnest(tsvector_to_array(to_tsvector('{FTS_CONFIG}', :query))) AS lexeme
    ), ' | '), '')) AS tsq
), chunk_hits AS (
    SELECT c.id, c.document_id, d.original_name, d.title, c.text,
           c.page, c.sheet, c.section, c.cell_range, c.line_range,
           ts_rank_cd(c.search_vector, q.tsq, 32) AS score,
           false AS is_note, NULL::text AS author, NULL::timestamptz AS noted_at, c.ordinal
    FROM document_chunks c
    JOIN documents d ON d.id = c.document_id
    CROSS JOIN q
    WHERE c.search_vector @@ q.tsq
      AND d.status = 'ready'
      {{filters}}
    ORDER BY score DESC, c.document_id, c.ordinal
    LIMIT :limit
), note_hits AS (
    SELECT d.id, d.id AS document_id, d.original_name, d.title, d.ai_notes AS text,
           ts_rank_cd(d.ai_notes_vector, q.tsq, 32) AS score,
           NULL::text AS author, NULL::timestamptz AS noted_at
    FROM documents d
    CROSS JOIN q
    WHERE d.ai_notes_vector @@ q.tsq
      AND d.status = 'ready'
      {{filters}}
    UNION ALL
    SELECT n.id, d.id, d.original_name, d.title, n.text,
           ts_rank_cd(n.search_vector, q.tsq, 32), u.username, n.created_at
    FROM document_notes n
    JOIN documents d ON d.id = n.document_id
    LEFT JOIN users u ON u.id = n.author_id
    CROSS JOIN q
    WHERE n.search_vector @@ q.tsq
      AND d.status = 'ready'
      {{filters}}
    ORDER BY score DESC, noted_at DESC NULLS FIRST
    LIMIT {MAX_NOTE_HITS}
), hits AS (
    SELECT * FROM chunk_hits
    UNION ALL
    SELECT id, document_id, original_name, title, text, NULL, NULL, NULL, NULL, NULL,
           score, true, author, noted_at, -1
    FROM note_hits
)
SELECT id, document_id, original_name, title, text, page, sheet, section, cell_range,
       line_range, score, is_note, author, noted_at
FROM hits
ORDER BY score DESC, document_id, ordinal
"""  # noqa: S608

# Frammenti iniziali dei documenti trovati solo grazie a una nota
_LEADING = text("""
SELECT c.id, c.document_id, d.original_name, d.title, c.text,
       c.page, c.sheet, c.section, c.cell_range, c.line_range, 0::float8 AS score
FROM document_chunks c
JOIN documents d ON d.id = c.document_id
WHERE c.document_id IN :document_ids AND c.ordinal < :count AND d.status = 'ready'
ORDER BY c.document_id, c.ordinal
""").bindparams(bindparam("document_ids", expanding=True))

# Tutte le note dei documenti usati nella risposta: la principale, poi le più recenti
_NOTES = text("""
SELECT * FROM (
    SELECT d.id, d.id AS document_id, d.original_name, d.title, d.ai_notes AS text,
           NULL, NULL, NULL, NULL, NULL, 0::float8 AS score, true AS is_note,
           NULL::text AS author, NULL::timestamptz AS noted_at
    FROM documents d
    WHERE d.id IN :document_ids AND d.ai_notes IS NOT NULL
    UNION ALL
    SELECT r.* FROM documents d CROSS JOIN LATERAL (
        SELECT n.id, d.id, d.original_name, d.title, n.text,
               NULL, NULL, NULL, NULL, NULL, 0::float8, true, u.username, n.created_at
        FROM document_notes n
        LEFT JOIN users u ON u.id = n.author_id
        WHERE n.document_id = d.id
        ORDER BY n.created_at DESC
        LIMIT :per_document
    ) r
    WHERE d.id IN :document_ids
) notes
ORDER BY document_id, noted_at DESC NULLS FIRST
""").bindparams(bindparam("document_ids", expanding=True))
MAX_NOTES_PER_DOCUMENT = 20  # oltre non entrerebbero comunque nel contesto del modello
LEADING_CHUNKS = 3

_BY_DOCUMENTS = "AND d.id IN :document_ids"
_BY_CATEGORIES = """AND EXISTS (
    SELECT 1 FROM document_categories dc
    WHERE dc.document_id = d.id AND dc.category_id IN :category_ids
)"""
# L'autore è testo libero: si confronta senza distinguere maiuscole e spazi ai bordi
_BY_AUTHORS = "AND lower(btrim(d.document_author)) IN :authors"
_BY_TAGS = "AND d.tags && :tags"  # almeno uno dei tag scelti
_BY_FILE_TYPES = "AND d.file_type IN :file_types"
# Un documento senza data non rientra in nessun intervallo
_DATE_FROM = "AND d.document_date >= :date_from"
_DATE_TO = "AND d.document_date <= :date_to"


@dataclass(frozen=True)
class SearchFilters:
    """Limiti alla ricerca scelti nella chat (FR-AI-003). Tra filtri diversi vale l'AND,
    tra i valori dello stesso filtro l'OR; un filtro vuoto non limita nulla."""

    document_ids: Sequence[uuid.UUID] = ()
    category_ids: Sequence[uuid.UUID] = ()
    authors: Sequence[str] = ()
    tags: Sequence[str] = ()
    file_types: Sequence[str] = ()
    date_from: date | None = None
    date_to: date | None = None

    def sql(self) -> tuple[list[str], dict[str, object], list[str]]:
        """Condizioni SQL, parametri e nomi dei parametri da espandere in `IN (...)`."""
        clauses: list[str] = []
        params: dict[str, object] = {}
        expanding: list[str] = []
        for name, clause, values in (
            ("document_ids", _BY_DOCUMENTS, list(self.document_ids)),
            ("category_ids", _BY_CATEGORIES, list(self.category_ids)),
            ("authors", _BY_AUTHORS, [a.strip().lower() for a in self.authors]),
            ("file_types", _BY_FILE_TYPES, [str(t) for t in self.file_types]),
        ):
            if values:
                clauses.append(clause)
                params[name] = values
                expanding.append(name)
        if self.tags:
            clauses.append(_BY_TAGS)
            params["tags"] = [t.strip() for t in self.tags]
        if self.date_from:
            clauses.append(_DATE_FROM)
            params["date_from"] = self.date_from
        if self.date_to:
            clauses.append(_DATE_TO)
            params["date_to"] = self.date_to
        return clauses, params, expanding


async def search_chunks(
    session: AsyncSession,
    query: str,
    *,
    limit: int,
    document_ids: Sequence[uuid.UUID] | None = None,
    category_ids: Sequence[uuid.UUID] | None = None,
    filters: SearchFilters | None = None,
    min_score: float = 0.0,
) -> list[SearchHit]:
    """Senza filtri cerca in tutti i documenti disponibili; con più filtri, un frammento
    deve rispettarli tutti. `document_ids` e `category_ids` sono una scorciatoia per
    `SearchFilters` con i soli documenti o categorie."""
    if filters is None:
        filters = SearchFilters(document_ids=document_ids or (), category_ids=category_ids or ())
    clauses, extra, expanding = filters.sql()
    params: dict[str, object] = {"query": query, "limit": limit, **extra}

    stmt = text(_QUERY.format(filters="\n  ".join(clauses)))
    binds = [bindparam(name, expanding=True) for name in expanding]
    if "tags" in params:
        binds.append(bindparam("tags", type_=ARRAY(String())))
    if binds:
        stmt = stmt.bindparams(*binds)
    rows = (await session.execute(stmt, params)).all()
    return await _expand_notes(session, [SearchHit(*row) for row in rows if row.score >= min_score])


async def _expand_notes(session: AsyncSession, hits: list[SearchHit]) -> list[SearchHit]:
    """Se di un documento sono state trovate solo note ("qui ci sono i costi di trasferta"),
    aggiunge subito dopo l'inizio del documento: la nota da sola direbbe dove si trova
    la risposta, ma non la risposta."""
    with_text = {h.document_id for h in hits if not h.is_note}
    note_only = {h.document_id for h in hits if h.is_note} - with_text
    if not note_only:
        return hits
    rows = (
        await session.execute(_LEADING, {"document_ids": list(note_only), "count": LEADING_CHUNKS})
    ).all()
    leading: dict[uuid.UUID, list[SearchHit]] = {}
    for row in rows:
        leading.setdefault(row.document_id, []).append(SearchHit(*row))
    expanded: list[SearchHit] = []
    for hit in hits:
        expanded.append(hit)
        if hit.is_note:
            expanded += leading.pop(hit.document_id, [])
    return expanded


async def load_notes(
    session: AsyncSession, document_ids: Collection[uuid.UUID]
) -> dict[uuid.UUID, list[SearchHit]]:
    """Note dei documenti usati in una risposta, anche se non corrispondono alla domanda:
    "i prezzi sono IVA esclusa" serve a chi chiede un prezzo, non a chi cerca "IVA"."""
    if not document_ids:
        return {}
    rows = await session.execute(
        _NOTES, {"document_ids": list(document_ids), "per_document": MAX_NOTES_PER_DOCUMENT}
    )
    notes: dict[uuid.UUID, list[SearchHit]] = {}
    for row in rows:
        hit = SearchHit(*row)
        notes.setdefault(hit.document_id, []).append(hit)
    return notes


async def count_terms(session: AsyncSession, query: str) -> int:
    """Termini significativi della domanda (radici, senza stopword)."""
    stmt = text(
        f"SELECT coalesce(array_length(tsvector_to_array(to_tsvector('{FTS_CONFIG}', :q)), 1), 0)"
    )
    return int(await session.scalar(stmt, {"q": query}) or 0)
