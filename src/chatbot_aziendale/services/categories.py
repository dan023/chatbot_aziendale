"""Gestione delle categorie (FR-CAT-001..004)."""

import uuid

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from chatbot_aziendale.core.errors import ConflictError, NotFoundError
from chatbot_aziendale.models.category import Category
from chatbot_aziendale.models.document import document_categories
from chatbot_aziendale.models.user import User
from chatbot_aziendale.schemas.category import CategoryCreate, CategoryUpdate
from chatbot_aziendale.services import audit

NAME_TAKEN = "Esiste già una categoria con questo nome"


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


async def list_categories(
    session: AsyncSession, *, q: str | None, limit: int, offset: int
) -> tuple[list[tuple[Category, int]], int]:
    """Categorie con il numero dei loro documenti."""
    documents = (
        select(func.count())
        .where(document_categories.c.category_id == Category.id)
        .scalar_subquery()
    )
    stmt = select(Category, documents)
    if q and q.strip():
        stmt = stmt.where(Category.name.ilike(f"%{_escape_like(q.strip())}%", escape="\\"))
    total = await session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = await session.execute(
        stmt.order_by(func.lower(Category.name)).limit(limit).offset(offset)
    )
    return [(category, count) for category, count in rows], total


async def get_category(session: AsyncSession, category_id: uuid.UUID) -> Category:
    category = await session.get(Category, category_id)
    if category is None:
        raise NotFoundError("Categoria non trovata")
    return category


async def _flush_unique(session: AsyncSession) -> None:
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError(NAME_TAKEN, code="category_name_taken") from exc


async def create_category(session: AsyncSession, data: CategoryCreate, *, actor: User) -> Category:
    actor_id = actor.id
    category = Category(name=data.name, description=data.description)
    session.add(category)
    await _flush_unique(session)
    audit.record(
        session,
        "category.create",
        actor_id=actor_id,
        target_type="category",
        target_id=category.id,
        details={"name": category.name},
    )
    await session.commit()
    await session.refresh(category)
    return category


async def update_category(
    session: AsyncSession, category_id: uuid.UUID, data: CategoryUpdate, *, actor: User
) -> Category:
    actor_id = actor.id
    category = await get_category(session, category_id)
    fields = data.model_dump(exclude_unset=True)
    if fields.get("name") is None:
        fields.pop("name", None)  # il nome non può essere cancellato
    if not fields:
        return category

    old_name = category.name
    for key, value in fields.items():
        setattr(category, key, value)
    await _flush_unique(session)
    details: dict[str, object] = {"fields": sorted(fields)}
    if "name" in fields and fields["name"] != old_name:
        details |= {"old_name": old_name, "new_name": fields["name"]}
    audit.record(
        session,
        "category.update",
        actor_id=actor_id,
        target_type="category",
        target_id=category.id,
        details=details,
    )
    await session.commit()
    await session.refresh(category)
    return category


async def delete_category(session: AsyncSession, category_id: uuid.UUID, *, actor: User) -> None:
    """FR-CAT-004: i documenti associati non vengono eliminati, perdono solo l'associazione.

    La conferma è richiesta dalla UI prima di chiamare l'endpoint.
    """
    category = await get_category(session, category_id)
    audit.record(
        session,
        "category.delete",
        actor_id=actor.id,
        target_type="category",
        target_id=category.id,
        details={"name": category.name},
    )
    await session.delete(category)
    await session.commit()
