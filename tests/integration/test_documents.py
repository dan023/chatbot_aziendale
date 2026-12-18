"""API documenti su database reale.

FR-DOC-001..015, FR-META-001..006, FR-CAT-003/004/005, FR-API-007, AC-001..004, AC-008,
AC-010, AC-015.
"""

import hashlib
import uuid
from pathlib import Path

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from chatbot_aziendale.config import Settings
from chatbot_aziendale.models import AuditLog, Document, DocumentStatus, Role
from tests import samples
from tests.integration.conftest import CreateUser, Login

pytestmark = pytest.mark.integration

URL = "/api/v1/documents"
Headers = dict[str, str]


def stored_files(settings: Settings) -> list[Path]:
    return [p for p in Path(settings.storage_dir).rglob("*") if p.is_file()]


@pytest.fixture
async def mario(create_user: CreateUser, login: Login) -> Headers:
    await create_user("mario")
    return await login("mario")


@pytest.fixture
async def giulia(create_user: CreateUser, login: Login) -> Headers:
    await create_user("giulia")
    return await login("giulia")


@pytest.fixture
async def admin(create_user: CreateUser, login: Login) -> Headers:
    await create_user("admin", role=Role.ADMIN)
    return await login("admin")


async def upload(
    api: httpx.AsyncClient,
    headers: Headers,
    name: str = "contratto.pdf",
    data: bytes | None = None,
    *,
    expect: int = 201,
    params: dict | None = None,
    **form,
) -> dict:
    if data is None:
        data = samples.VALID[name.rsplit(".", 1)[-1].lower()]()
    resp = await api.post(
        URL,
        files={"file": (name, data, "application/octet-stream")},
        data=form,
        params=params,
        headers=headers,
    )
    assert resp.status_code == expect, resp.text
    return resp.json()


async def _category(api: httpx.AsyncClient, headers: Headers, name: str) -> str:
    resp = await api.post("/api/v1/categories", json={"name": name}, headers=headers)
    return resp.json()["id"]


# --- Caricamento (FR-DOC-001..006, FR-API-007, AC-001, AC-002) ---


@pytest.mark.parametrize("ext", ["pdf", "docx", "xlsx", "txt"])
async def test_upload_each_supported_format(api: httpx.AsyncClient, mario: Headers, ext: str):
    data = samples.VALID[ext]()
    doc = await upload(api, mario, f"file.{ext}", data)

    assert uuid.UUID(doc["id"])
    assert doc["status"] == "uploaded"  # risponde subito, senza attendere l'indicizzazione
    assert doc["file"] == {
        "original_name": f"file.{ext}",
        "file_type": ext,
        "mime_type": doc["file"]["mime_type"],
        "size_bytes": len(data),
        "content_hash": hashlib.sha256(data).hexdigest(),
    }
    assert doc["uploaded_by"]["username"] == "mario"


async def test_upload_with_initial_metadata(
    api: httpx.AsyncClient, mario: Headers, admin_headers: Headers
):
    cat_a = await _category(api, admin_headers, "Contratti")
    cat_b = await _category(api, admin_headers, "Fornitori")
    doc = await upload(
        api,
        mario,
        title="Contratto ACME",
        description="Fornitura 2026",
        document_author="Ufficio legale",
        document_date="2026-03-01",
        tags=["urgente", "Urgente", "acme"],
        category_ids=[cat_a, cat_b],
    )
    meta = doc["metadata"]
    assert meta["title"] == "Contratto ACME"
    assert meta["document_author"] == "Ufficio legale"
    assert meta["document_date"] == "2026-03-01"
    assert meta["tags"] == ["urgente", "acme"]  # duplicati rimossi
    assert {c["name"] for c in meta["categories"]} == {"Contratti", "Fornitori"}


@pytest.mark.parametrize(
    ("name", "data", "status", "code"),
    [
        ("foto.png", b"\x89PNG....", 415, "unsupported_file_type"),
        ("finto.pdf", b"non sono un pdf", 422, "corrupted_file"),
        ("vuoto.txt", b"", 422, "empty_file"),
        ("binario.txt", b"\x00\x01\x02", 422, "content_mismatch"),
    ],
)
async def test_invalid_uploads_rejected_and_not_stored(
    api: httpx.AsyncClient,
    mario: Headers,
    int_settings: Settings,
    db_session: AsyncSession,
    name: str,
    data: bytes,
    status: int,
    code: str,
):
    body = await upload(api, mario, name, data, expect=status)
    assert body["error"]["code"] == code
    assert body["error"]["message"]
    assert (await db_session.scalar(select(Document).limit(1))) is None
    assert stored_files(int_settings) == []


async def test_upload_too_large(api: httpx.AsyncClient, mario: Headers, int_settings: Settings):
    big = b"a" * (int_settings.max_upload_bytes + 1)
    body = await upload(api, mario, "grande.txt", big, expect=413)
    assert body["error"]["code"] == "file_too_large"
    assert stored_files(int_settings) == []


async def test_upload_with_unknown_category(api: httpx.AsyncClient, mario: Headers):
    body = await upload(api, mario, category_ids=[str(uuid.uuid4())], expect=422)
    assert body["error"]["code"] == "unknown_category"


async def test_stored_with_internal_name_outside_web(
    api: httpx.AsyncClient, mario: Headers, int_settings: Settings, db_session: AsyncSession
):
    """AC-015, NFR-SEC-009: nome interno UUID, file solo nella directory configurata."""
    doc = await upload(api, mario, "Bilancio 2026.xlsx")
    row = await db_session.get(Document, uuid.UUID(doc["id"]))
    assert row is not None
    files = stored_files(int_settings)
    assert [p.name for p in files] == [row.storage_key]
    assert "Bilancio" not in row.storage_key
    # nessuna route statica espone lo storage
    assert (await api.get(f"/storage/{row.storage_key}")).status_code == 404


# --- Duplicati (FR-DOC-014) ---


async def test_duplicate_detected_then_allowed_explicitly(api: httpx.AsyncClient, mario: Headers):
    data = samples.pdf_bytes("unico")
    first = await upload(api, mario, "a.pdf", data)
    body = await upload(api, mario, "copia.pdf", data, expect=409)
    assert body["error"]["code"] == "duplicate_document"
    assert body["error"]["details"]["existing_id"] == first["id"]

    second = await upload(api, mario, "copia.pdf", data, params={"allow_duplicate": "true"})
    assert second["id"] != first["id"]


# --- Elenco, ricerca e filtri (FR-DOC-010, FR-DOC-011, AC-004) ---


async def test_list_search_filter_and_paginate(
    api: httpx.AsyncClient, mario: Headers, admin_headers: Headers
):
    contratti = await _category(api, admin_headers, "Contratti")
    await upload(api, mario, "contratto-acme.pdf", category_ids=[contratti], tags=["acme"])
    await upload(api, mario, "listino.xlsx", title="Prezzi ACME")
    await upload(api, mario, "note.txt", category_ids=[contratti])

    async def names(**params) -> list[str]:
        page = (await api.get(URL, params=params, headers=mario)).json()
        return sorted(d["file"]["original_name"] for d in page["items"])

    assert await names() == ["contratto-acme.pdf", "listino.xlsx", "note.txt"]
    assert await names(q="acme") == ["contratto-acme.pdf", "listino.xlsx"]  # nome o titolo
    assert await names(category_id=contratti) == ["contratto-acme.pdf", "note.txt"]
    assert await names(file_type="xlsx") == ["listino.xlsx"]
    assert await names(status="uploaded") == ["contratto-acme.pdf", "listino.xlsx", "note.txt"]
    assert await names(status="ready") == []
    assert await names(tag="acme") == ["contratto-acme.pdf"]

    page = (await api.get(URL, params={"limit": 2}, headers=mario)).json()
    assert page["total"] == 3
    assert len(page["items"]) == 2
    # più recenti prima
    assert page["items"][0]["file"]["original_name"] == "note.txt"

    bad = await api.get(URL, params={"file_type": "exe"}, headers=mario)
    assert bad.status_code == 422


# --- Scheda metadati (FR-META-*, AC-003) ---


async def test_detail_contains_mandatory_metadata(api: httpx.AsyncClient, mario: Headers):
    """FR-META-002: ID, nome, MIME, dimensione, hash, data e autore del caricamento,
    stato, categorie, ultimo aggiornamento."""
    doc = await upload(api, mario)
    detail = (await api.get(f"{URL}/{doc['id']}", headers=mario)).json()
    assert detail["id"] == doc["id"]
    for key in ("original_name", "mime_type", "size_bytes", "content_hash"):
        assert detail["file"][key]
    assert detail["created_at"]
    assert detail["updated_at"]
    assert detail["uploaded_by"]["username"] == "mario"
    assert detail["status"] == "uploaded"
    assert detail["metadata"]["categories"] == []


async def test_update_metadata(
    api: httpx.AsyncClient, mario: Headers, admin_headers: Headers, giulia: Headers
):
    cat = await _category(api, admin_headers, "Contratti")
    doc = await upload(api, mario, title="Vecchio", tags=["a"])
    url = f"{URL}/{doc['id']}"

    resp = await api.patch(
        url,
        json={
            "title": "Nuovo titolo",
            "document_date": "2025-12-31",
            "tags": ["b", "c"],
            "category_ids": [cat],
        },
        headers=admin_headers,
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["metadata"]["title"] == "Nuovo titolo"
    assert body["metadata"]["tags"] == ["b", "c"]
    assert [c["name"] for c in body["metadata"]["categories"]] == ["Contratti"]
    assert body["metadata_updated_by"]["username"] == "amministratore"  # FR-META-006
    assert body["metadata_updated_at"]
    assert body["file"] == doc["file"]  # i dati calcolati non cambiano

    # FR-META-005: subito ricercabile, senza nuovo caricamento
    found = (await api.get(URL, params={"q": "nuovo titolo"}, headers=mario)).json()
    assert [d["id"] for d in found["items"]] == [doc["id"]]

    # campi assenti invariati, null svuota
    resp = await api.patch(url, json={"title": None, "category_ids": []}, headers=mario)
    assert resp.json()["metadata"]["title"] is None
    assert resp.json()["metadata"]["tags"] == ["b", "c"]
    assert resp.json()["metadata"]["categories"] == []


async def test_computed_metadata_cannot_be_modified(api: httpx.AsyncClient, mario: Headers):
    """FR-META-004: i campi calcolati non sono accettati dal PATCH."""
    doc = await upload(api, mario)
    resp = await api.patch(
        f"{URL}/{doc['id']}",
        json={"status": "ready", "size_bytes": 1, "original_name": "x.pdf"},
        headers=mario,
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "uploaded"
    assert resp.json()["file"] == doc["file"]


@pytest.mark.parametrize(
    "payload",
    [
        {"title": "x" * 256},
        {"tags": ["x" * 51]},
        {"tags": [f"t{i}" for i in range(31)]},
        {"document_date": "non-una-data"},
        {"category_ids": ["non-un-uuid"]},
    ],
)
async def test_invalid_metadata_rejected(api: httpx.AsyncClient, mario: Headers, payload: dict):
    doc = await upload(api, mario)
    resp = await api.patch(f"{URL}/{doc['id']}", json=payload, headers=mario)
    assert resp.status_code == 422


# --- Categorie e documenti (FR-CAT-003/004/005) ---


async def test_deleting_category_keeps_documents(
    api: httpx.AsyncClient, mario: Headers, admin_headers: Headers
):
    cat = await _category(api, admin_headers, "Contratti")
    doc = await upload(api, mario, category_ids=[cat])
    assert (await api.delete(f"/api/v1/categories/{cat}", headers=admin_headers)).status_code == 204
    detail = await api.get(f"{URL}/{doc['id']}", headers=mario)
    assert detail.status_code == 200
    assert detail.json()["metadata"]["categories"] == []


# --- Download (FR-DOC-012) ---


async def test_download_original_file(api: httpx.AsyncClient, mario: Headers, giulia: Headers):
    data = samples.docx_bytes("scaricami")
    doc = await upload(api, mario, "Verbale riunione è.docx", data)
    resp = await api.get(f"{URL}/{doc['id']}/content", headers=giulia)
    assert resp.status_code == 200
    assert resp.content == data
    assert resp.headers["content-type"] == doc["file"]["mime_type"]
    assert resp.headers["x-content-type-options"] == "nosniff"
    disposition = resp.headers["content-disposition"]
    assert disposition.startswith("attachment")
    assert "Verbale%20riunione%20%C3%A8.docx" in disposition


async def test_download_requires_auth(api: httpx.AsyncClient, mario: Headers):
    """AC-010"""
    doc = await upload(api, mario)
    assert (await api.get(f"{URL}/{doc['id']}/content")).status_code == 401
    bad = {"Authorization": "Bearer x"}
    assert (await api.get(f"{URL}/{doc['id']}/content", headers=bad)).status_code == 401


# --- Eliminazione (FR-DOC-013, AC-008) ---


async def test_uploader_deletes_document(
    api: httpx.AsyncClient, mario: Headers, int_settings: Settings
):
    doc = await upload(api, mario)
    url = f"{URL}/{doc['id']}"
    assert (await api.delete(url, headers=mario)).status_code == 204

    assert (await api.get(url, headers=mario)).status_code == 404
    assert (await api.get(f"{url}/content", headers=mario)).status_code == 404
    assert (await api.get(URL, headers=mario)).json()["total"] == 0
    assert stored_files(int_settings) == []


async def test_other_user_cannot_delete_but_admin_can(
    api: httpx.AsyncClient, mario: Headers, giulia: Headers, admin: Headers
):
    doc = await upload(api, mario)
    url = f"{URL}/{doc['id']}"
    resp = await api.delete(url, headers=giulia)
    assert resp.status_code == 403
    assert (await api.get(url, headers=giulia)).status_code == 200
    assert (await api.delete(url, headers=admin)).status_code == 204


# --- Reindicizzazione ed errori (FR-DOC-009, FR-DOC-015) ---


async def test_reindex_error_document_and_error_detail_visibility(
    api: httpx.AsyncClient, mario: Headers, admin: Headers, db_session: AsyncSession
):
    doc = await upload(api, mario)
    row = await db_session.get(Document, uuid.UUID(doc["id"]))
    assert row is not None
    row.status = DocumentStatus.ERROR
    row.error_detail = "pypdf: stream non valido a offset 1234"
    await db_session.commit()

    url = f"{URL}/{doc['id']}"
    as_user = (await api.get(url, headers=mario)).json()
    as_admin = (await api.get(url, headers=admin)).json()
    assert as_user["status"] == "error"
    assert as_user["error_message"]
    assert as_user["error_detail"] is None  # dettaglio diagnostico solo agli admin
    assert as_admin["error_detail"].startswith("pypdf")

    resp = await api.post(f"{url}/reindex", headers=mario)
    assert resp.status_code == 202
    assert resp.json()["status"] == "uploaded"
    assert resp.json()["error_message"] is None


async def test_reindex_while_processing_conflicts(
    api: httpx.AsyncClient, mario: Headers, db_session: AsyncSession
):
    doc = await upload(api, mario)
    row = await db_session.get(Document, uuid.UUID(doc["id"]))
    assert row is not None
    row.status = DocumentStatus.PROCESSING
    await db_session.commit()
    resp = await api.post(f"{URL}/{doc['id']}/reindex", headers=mario)
    assert resp.status_code == 409


# --- Audit (FR-AUTH-005) ---


async def test_document_operations_are_audited(
    api: httpx.AsyncClient, mario: Headers, db_session: AsyncSession
):
    doc = await upload(api, mario)
    await api.patch(f"{URL}/{doc['id']}", json={"title": "T"}, headers=mario)
    await api.delete(f"{URL}/{doc['id']}", headers=mario)
    actions = set(
        (
            await db_session.scalars(select(AuditLog.action).where(AuditLog.target_id == doc["id"]))
        ).all()
    )
    assert actions == {"document.upload", "document.update_metadata", "document.delete"}
