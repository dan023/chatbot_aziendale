"""Schemi condivisi: paginazione (FR-API-005)."""

from pydantic import BaseModel


class Page[T](BaseModel):
    items: list[T]
    total: int
    limit: int
    offset: int
