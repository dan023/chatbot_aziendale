"""Router delle API versionate (FR-API-001): tutto è montato sotto `/api/v1`."""

from fastapi import APIRouter

from chatbot_aziendale.routers import auth, categories, chats, documents, health, users

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(categories.router)
api_router.include_router(documents.router)
api_router.include_router(chats.router)
