"""Categorie: FR-CAT-001, FR-CAT-002, FR-CAT-004, FR-AUTH-001, FR-AUTH-005."""

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from chatbot_aziendale.models import AuditLog
from chatbot_aziendale.models.user import Role
from tests.integration.conftest import CreateUser, Login
from tests.integration.test_documents import upload

pytestmark = pytest.mark.integration

URL = "/api/v1/categories"


@pytest.fixture
async def auth(create_user: CreateUser, login: Login) -> dict[str, str]:
    await create_user("mario", role=Role.ADMIN)
    return await login("mario")


async def _create(api: httpx.AsyncClient, auth: dict[str, str], name: str, **extra) -> dict:
    resp = await api.post(URL, json={"name": name, **extra}, headers=auth)
    assert resp.status_code == 201, resp.text
    return resp.json()


async def test_create_and_get_category(api: httpx.AsyncClient, auth: dict[str, str]):
    created = await _create(api, auth, "  Contratti  ", description="Contratti fornitori")
    assert created["name"] == "Contratti"  # spazi rimossi
    assert created["description"] == "Contratti fornitori"
    assert created["id"]

    resp = await api.get(f"{URL}/{created['id']}", headers=auth)
    assert resp.status_code == 200
    assert resp.json() == created


async def test_name_is_unique_case_insensitive(api: httpx.AsyncClient, auth: dict[str, str]):
    await _create(api, auth, "Contratti")
    resp = await api.post(URL, json={"name": "CONTRATTI"}, headers=auth)
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "category_name_taken"


@pytest.mark.parametrize("name", ["", "   ", "x" * 101])
async def test_invalid_name_rejected(api: httpx.AsyncClient, auth: dict[str, str], name: str):
    resp = await api.post(URL, json={"name": name}, headers=auth)
    assert resp.status_code == 422


async def test_rename_category(api: httpx.AsyncClient, auth: dict[str, str]):
    cat = await _create(api, auth, "Contratti")
    resp = await api.patch(f"{URL}/{cat['id']}", json={"name": "Contratti 2026"}, headers=auth)
    assert resp.status_code == 200
    assert resp.json()["name"] == "Contratti 2026"
    assert resp.json()["description"] is None


async def test_rename_to_existing_name_conflicts(api: httpx.AsyncClient, auth: dict[str, str]):
    await _create(api, auth, "Contratti")
    other = await _create(api, auth, "Fatture")
    resp = await api.patch(f"{URL}/{other['id']}", json={"name": "contratti"}, headers=auth)
    assert resp.status_code == 409


async def test_rename_changing_only_case_is_allowed(api: httpx.AsyncClient, auth: dict[str, str]):
    cat = await _create(api, auth, "contratti")
    resp = await api.patch(f"{URL}/{cat['id']}", json={"name": "Contratti"}, headers=auth)
    assert resp.status_code == 200
    assert resp.json()["name"] == "Contratti"


async def test_patch_description_only_and_clear(api: httpx.AsyncClient, auth: dict[str, str]):
    cat = await _create(api, auth, "Contratti", description="vecchia")
    url = f"{URL}/{cat['id']}"
    resp = await api.patch(url, json={"description": "nuova"}, headers=auth)
    assert resp.json() | {"updated_at": None} == cat | {"description": "nuova", "updated_at": None}
    resp = await api.patch(url, json={"description": None}, headers=auth)
    assert resp.json()["description"] is None
    # `name: null` viene ignorato: il nome non si può cancellare
    resp = await api.patch(url, json={"name": None}, headers=auth)
    assert resp.json()["name"] == "Contratti"


async def test_delete_category(api: httpx.AsyncClient, auth: dict[str, str]):
    cat = await _create(api, auth, "Contratti")
    resp = await api.delete(f"{URL}/{cat['id']}", headers=auth)
    assert resp.status_code == 204
    assert (await api.get(f"{URL}/{cat['id']}", headers=auth)).status_code == 404
    assert (await api.delete(f"{URL}/{cat['id']}", headers=auth)).status_code == 404


async def test_list_search_and_paginate(api: httpx.AsyncClient, auth: dict[str, str]):
    for name in ["Fatture", "contratti", "Contratti quadro", "Verbali"]:
        await _create(api, auth, name)

    page = (await api.get(URL, headers=auth)).json()
    assert page["total"] == 4
    # ordinamento alfabetico senza distinzione maiuscole/minuscole
    assert [c["name"] for c in page["items"]] == [
        "contratti",
        "Contratti quadro",
        "Fatture",
        "Verbali",
    ]

    found = (await api.get(URL, params={"q": "CONTR"}, headers=auth)).json()
    assert {c["name"] for c in found["items"]} == {"contratti", "Contratti quadro"}
    assert found["total"] == 2

    second = (await api.get(URL, params={"limit": 2, "offset": 2}, headers=auth)).json()
    assert [c["name"] for c in second["items"]] == ["Fatture", "Verbali"]
    assert second["total"] == 4


async def test_list_counts_documents_per_category(api: httpx.AsyncClient, auth: dict[str, str]):
    """FR-CAT-004: l'elenco dice quanti documenti contiene ogni categoria, così la conferma
    di eliminazione può dire che restano."""
    used, empty = await _create(api, auth, "Listini"), await _create(api, auth, "Verbali")
    for name in ("a.txt", "b.txt"):
        await upload(api, auth, name, name.encode() * 20, category_ids=[used["id"]])

    page = (await api.get(URL, headers=auth)).json()
    assert {c["name"]: c["document_count"] for c in page["items"]} == {"Listini": 2, "Verbali": 0}
    assert empty["id"] in {c["id"] for c in page["items"]}


async def test_search_treats_wildcards_literally(api: httpx.AsyncClient, auth: dict[str, str]):
    await _create(api, auth, "Sconto 10%")
    await _create(api, auth, "Sconto 100")
    found = (await api.get(URL, params={"q": "10%"}, headers=auth)).json()
    assert [c["name"] for c in found["items"]] == ["Sconto 10%"]


async def test_unknown_or_malformed_id(api: httpx.AsyncClient, auth: dict[str, str]):
    assert (
        await api.get(f"{URL}/00000000-0000-0000-0000-000000000000", headers=auth)
    ).status_code == 404
    assert (await api.get(f"{URL}/non-un-uuid", headers=auth)).status_code == 422


async def test_requires_authentication(api: httpx.AsyncClient):
    assert (await api.get(URL)).status_code == 401
    assert (await api.post(URL, json={"name": "X"})).status_code == 401


async def test_operations_are_audited(
    api: httpx.AsyncClient, auth: dict[str, str], db_session: AsyncSession
):
    cat = await _create(api, auth, "Contratti")
    await api.patch(f"{URL}/{cat['id']}", json={"name": "Contratti 2026"}, headers=auth)
    await api.delete(f"{URL}/{cat['id']}", headers=auth)

    rows = (
        await db_session.scalars(select(AuditLog).where(AuditLog.target_type == "category"))
    ).all()
    assert [r.action for r in sorted(rows, key=lambda r: r.created_at)] == [
        "category.create",
        "category.update",
        "category.delete",
    ]
    update = next(r for r in rows if r.action == "category.update")
    assert update.details["old_name"] == "Contratti"
    assert update.details["new_name"] == "Contratti 2026"
