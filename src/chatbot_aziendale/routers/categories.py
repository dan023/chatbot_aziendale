"""Categorie (FR-CAT-001..004): disponibili a ogni utente autenticato."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, status

from chatbot_aziendale.dependencies import CurrentUserDep, PaginationDep, SessionDep
from chatbot_aziendale.schemas.category import (
    CategoryCreate,
    CategoryFilters,
    CategoryListItem,
    CategoryOut,
    CategoryUpdate,
)
from chatbot_aziendale.schemas.common import Page
from chatbot_aziendale.services import categories as service

router = APIRouter(prefix="/categories", tags=["categories"])


@router.get("")
async def list_categories(
    session: SessionDep,
    page: PaginationDep,
    filters: Annotated[CategoryFilters, Query()],
    _: CurrentUserDep,
) -> Page[CategoryListItem]:
    items, total = await service.list_categories(
        session, q=filters.q, limit=page.limit, offset=page.offset
    )
    return Page(
        items=[
            CategoryListItem(**CategoryOut.model_validate(c).model_dump(), document_count=n)
            for c, n in items
        ],
        total=total,
        limit=page.limit,
        offset=page.offset,
    )


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_category(
    body: CategoryCreate, session: SessionDep, user: CurrentUserDep
) -> CategoryOut:
    return CategoryOut.model_validate(await service.create_category(session, body, actor=user))


@router.get("/{category_id}")
async def get_category(
    category_id: uuid.UUID, session: SessionDep, _: CurrentUserDep
) -> CategoryOut:
    return CategoryOut.model_validate(await service.get_category(session, category_id))


@router.patch("/{category_id}")
async def update_category(
    category_id: uuid.UUID, body: CategoryUpdate, session: SessionDep, user: CurrentUserDep
) -> CategoryOut:
    category = await service.update_category(session, category_id, body, actor=user)
    return CategoryOut.model_validate(category)


@router.delete("/{category_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_category(
    category_id: uuid.UUID, session: SessionDep, user: CurrentUserDep
) -> None:
    """Elimina la categoria senza eliminare i documenti associati."""
    await service.delete_category(session, category_id, actor=user)
