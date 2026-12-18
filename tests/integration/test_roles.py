"""Ruoli utente, editor, admin (FR-AUTH-004, FR-AUTH-005).

- `user`: solo consultazione (documenti, download, chat);
- `editor`: carica documenti e modifica, elimina, reindicizza e annota solo i propri;
- `admin`: tutto, comprese categorie e utenti.
"""

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from chatbot_aziendale.cli import main as cli_main
from chatbot_aziendale.models import User
from chatbot_aziendale.models.user import Role
from tests.integration.conftest import CreateUser, Login
from tests.integration.test_documents import upload

pytestmark = pytest.mark.integration

Headers = dict[str, str]
DOCS = "/api/v1/documents"
CATS = "/api/v1/categories"


@pytest.fixture
async def lettore(create_user: CreateUser, login: Login) -> Headers:
    await create_user("lettore", role=Role.USER)
    return await login("lettore")


@pytest.fixture
async def editor(create_user: CreateUser, login: Login) -> Headers:
    await create_user("editor1", role=Role.EDITOR)
    return await login("editor1")


@pytest.fixture
async def altro_editor(create_user: CreateUser, login: Login) -> Headers:
    await create_user("editor2", role=Role.EDITOR)
    return await login("editor2")


async def test_user_can_only_read(
    api: httpx.AsyncClient, lettore: Headers, editor: Headers, admin_headers: Headers
):
    """Il ruolo `user` consulta ma non modifica nulla."""
    doc = await upload(api, editor, "listino.txt", b"Prezzi 2026")
    url = f"{DOCS}/{doc['id']}"

    assert (await api.get(DOCS, headers=lettore)).status_code == 200
    assert (await api.get(url, headers=lettore)).status_code == 200
    assert (await api.get(f"{url}/content", headers=lettore)).status_code == 200
    assert (await api.get(CATS, headers=lettore)).status_code == 200
    assert (await api.post("/api/v1/chats", json={}, headers=lettore)).status_code == 201

    await upload(api, lettore, "mio.txt", b"Nuovo", expect=403)
    assert (await api.patch(url, json={"title": "x"}, headers=lettore)).status_code == 403
    assert (await api.post(f"{url}/reindex", headers=lettore)).status_code == 403
    notes = await api.post(f"{url}/notes", json={"text": "nota"}, headers=lettore)
    assert notes.status_code == 403
    assert (await api.delete(url, headers=lettore)).status_code == 403
    assert (await api.post(CATS, json={"name": "X"}, headers=lettore)).status_code == 403


async def test_editor_manages_only_own_documents(
    api: httpx.AsyncClient, editor: Headers, altro_editor: Headers
):
    mine = await upload(api, editor, "mio.txt", b"Mio")
    theirs = await upload(api, altro_editor, "suo.txt", b"Suo")
    mine_url, theirs_url = f"{DOCS}/{mine['id']}", f"{DOCS}/{theirs['id']}"

    resp = await api.patch(mine_url, json={"title": "Mio", "tags": ["a"]}, headers=editor)
    assert resp.status_code == 200
    note = await api.post(f"{mine_url}/notes", json={"text": "ok"}, headers=editor)
    assert note.status_code == 201
    assert (await api.post(f"{mine_url}/reindex", headers=editor)).status_code == 202

    for call in (
        api.patch(theirs_url, json={"title": "No"}, headers=editor),
        api.post(f"{theirs_url}/notes", json={"text": "No"}, headers=editor),
        api.post(f"{theirs_url}/reindex", headers=editor),
        api.delete(theirs_url, headers=editor),
    ):
        resp = await call
        assert resp.status_code == 403
        assert resp.json()["error"]["code"] == "forbidden"

    # consultare i documenti degli altri resta possibile
    assert (await api.get(theirs_url, headers=editor)).status_code == 200
    assert (await api.delete(mine_url, headers=editor)).status_code == 204


async def test_only_admin_manages_categories(
    api: httpx.AsyncClient, editor: Headers, admin_headers: Headers
):
    assert (await api.post(CATS, json={"name": "Nuova"}, headers=editor)).status_code == 403
    cat = await api.post(CATS, json={"name": "Nuova"}, headers=admin_headers)
    assert cat.status_code == 201
    cat_url = f"{CATS}/{cat.json()['id']}"
    assert (await api.patch(cat_url, json={"name": "X"}, headers=editor)).status_code == 403
    assert (await api.delete(cat_url, headers=editor)).status_code == 403
    # l'editor può però assegnare una categoria esistente ai propri documenti
    doc = await upload(api, editor, "mio.txt", b"Mio", category_ids=[cat.json()["id"]])
    assert doc["metadata"]["categories"][0]["name"] == "Nuova"
    assert (await api.delete(cat_url, headers=admin_headers)).status_code == 204


async def test_admin_manages_every_document(
    api: httpx.AsyncClient, editor: Headers, admin_headers: Headers
):
    doc = await upload(api, editor, "mio.txt", b"Mio")
    url = f"{DOCS}/{doc['id']}"
    assert (
        await api.patch(url, json={"title": "Rivisto"}, headers=admin_headers)
    ).status_code == 200
    note = await api.post(f"{url}/notes", json={"text": "Visto"}, headers=admin_headers)
    assert note.status_code == 201
    assert (await api.delete(url, headers=admin_headers)).status_code == 204


async def test_admin_assigns_editor_role_and_old_token_expires(
    api: httpx.AsyncClient, lettore: Headers, admin_headers: Headers
):
    users = (await api.get("/api/v1/users", headers=admin_headers)).json()["items"]
    user_id = next(u["id"] for u in users if u["username"] == "lettore")
    resp = await api.patch(
        f"/api/v1/users/{user_id}", json={"role": "editor"}, headers=admin_headers
    )
    assert resp.status_code == 200
    assert resp.json()["role"] == "editor"
    # il token emesso col ruolo precedente non vale più
    assert (await api.get(DOCS, headers=lettore)).status_code == 401


async def test_cli_set_role(
    create_user: CreateUser, db_session: AsyncSession, int_settings, monkeypatch
):
    await create_user("bruno", role=Role.USER)
    monkeypatch.setattr("chatbot_aziendale.cli.get_settings", lambda: int_settings)
    assert await _run_cli(["set-role", "--username", "bruno", "--role", "editor"]) == 0
    db_session.expire_all()
    user = await db_session.scalar(select(User).where(User.username == "bruno"))
    assert user is not None and user.role is Role.EDITOR
    assert await _run_cli(["set-role", "--username", "nessuno", "--role", "editor"]) == 1


async def _run_cli(argv: list[str]) -> int:
    # main() usa asyncio.run: va eseguito fuori dal loop del test
    import anyio

    return await anyio.to_thread.run_sync(cli_main, argv)


# --- Accesso con l'account di un altro utente (FR-AUTH-004, FR-AUTH-005) ---


async def _user_id(api: httpx.AsyncClient, admin: Headers, username: str) -> str:
    users = (await api.get("/api/v1/users", headers=admin)).json()["items"]
    return next(u["id"] for u in users if u["username"] == username)


async def test_admin_can_use_another_account(
    api: httpx.AsyncClient, lettore: Headers, admin_headers: Headers, db_session: AsyncSession
):
    uid = await _user_id(api, admin_headers, "lettore")
    resp = await api.post(f"/api/v1/users/{uid}/impersonate", headers=admin_headers)
    assert resp.status_code == 200
    as_reader = {"Authorization": f"Bearer {resp.json()['access_token']}"}

    me = (await api.get("/api/v1/auth/me", headers=as_reader)).json()
    assert me["username"] == "lettore" and me["role"] == "user"
    # con i permessi dell'utente, non dell'admin
    assert (await api.post(CATS, json={"name": "X"}, headers=as_reader)).status_code == 403
    # il token dell'admin resta valido per tornare indietro
    assert (await api.get("/api/v1/users", headers=admin_headers)).status_code == 200

    from chatbot_aziendale.models import AuditLog

    actions = (await db_session.scalars(select(AuditLog.action))).all()
    assert "user.impersonate" in actions


async def test_impersonation_limits(
    api: httpx.AsyncClient,
    lettore: Headers,
    editor: Headers,
    admin_headers: Headers,
    create_user: CreateUser,
):
    reader_id = await _user_id(api, admin_headers, "lettore")
    # solo un admin
    resp = await api.post(f"/api/v1/users/{reader_id}/impersonate", headers=editor)
    assert resp.status_code == 403
    # mai verso un altro admin
    await create_user("admin2", role=Role.ADMIN)
    admin2 = await _user_id(api, admin_headers, "admin2")
    resp = await api.post(f"/api/v1/users/{admin2}/impersonate", headers=admin_headers)
    assert resp.status_code == 403
    # né verso un account disattivato
    await api.patch(f"/api/v1/users/{reader_id}", json={"is_active": False}, headers=admin_headers)
    resp = await api.post(f"/api/v1/users/{reader_id}/impersonate", headers=admin_headers)
    assert resp.status_code == 409
