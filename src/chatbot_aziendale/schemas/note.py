"""Schemi delle note aggiuntive di un documento."""

import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, StringConstraints

from chatbot_aziendale.models.note import DocumentNote
from chatbot_aziendale.schemas.document import MAX_NOTE_CHARS, UserRef

NoteText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_NOTE_CHARS)
]


class NoteIn(BaseModel):
    """Solo il testo: autore e data li assegna il sistema."""

    text: NoteText


class NoteOut(BaseModel):
    id: uuid.UUID
    text: str
    author: UserRef | None
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_model(cls, note: DocumentNote) -> NoteOut:
        author = note.author
        return cls(
            id=note.id,
            text=note.text,
            author=UserRef(id=author.id, username=author.username) if author else None,
            created_at=note.created_at,
            updated_at=note.updated_at,
        )
