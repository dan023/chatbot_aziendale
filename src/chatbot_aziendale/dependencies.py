"""Dipendenze FastAPI condivise. Le risorse sono create nel lifespan e lette da `app.state`."""

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from chatbot_aziendale.config import Settings, get_settings
from chatbot_aziendale.llm.base import LLMClient
from chatbot_aziendale.storage.local import LocalFileStorage


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    async for session in request.app.state.db.session():
        yield session


def get_llm(request: Request) -> LLMClient:
    return request.app.state.llm


def get_storage(request: Request) -> LocalFileStorage:
    return request.app.state.storage


SettingsDep = Annotated[Settings, Depends(get_settings)]
SessionDep = Annotated[AsyncSession, Depends(get_session)]
LLMDep = Annotated[LLMClient, Depends(get_llm)]
StorageDep = Annotated[LocalFileStorage, Depends(get_storage)]
