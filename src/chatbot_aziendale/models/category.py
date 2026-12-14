"""Categoria documentale (SRS §6.2, FR-CAT-002)."""

from sqlalchemy import Index, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from chatbot_aziendale.models.base import Base, TimestampMixin, UUIDPkMixin


class Category(UUIDPkMixin, TimestampMixin, Base):
    __tablename__ = "categories"

    name: Mapped[str] = mapped_column(String(100))
    description: Mapped[str | None] = mapped_column(Text)

    def __repr__(self) -> str:
        return f"Category(id={self.id}, name={self.name!r})"


# Unicità case-insensitive: "Contratti" e "contratti" sono la stessa categoria
Index("uq_categories_name_lower", func.lower(Category.name), unique=True)
