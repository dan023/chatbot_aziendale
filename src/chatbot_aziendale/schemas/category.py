"""Schemi delle categorie (FR-CAT-001, FR-CAT-002)."""

import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

CategoryName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
]
Description = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]


class CategoryCreate(BaseModel):
    name: CategoryName
    description: Description | None = None


class CategoryUpdate(BaseModel):
    """Campi assenti = non modificati; `description: null` la cancella."""

    name: CategoryName | None = None
    description: Description | None = None


class CategoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    description: str | None
    created_at: datetime
    updated_at: datetime


class CategoryListItem(CategoryOut):
    """Voce dell'elenco: con il numero di documenti, in qualunque stato (FR-CAT-004)."""

    document_count: int


class CategoryFilters(BaseModel):
    q: Annotated[str | None, Field(max_length=100, description="Cerca nel nome")] = None
