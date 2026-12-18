"""Router delle API versionate (FR-API-001): tutto è montato sotto `/api/v1`."""

from fastapi import APIRouter

from chatbot_aziendale.dependencies import DefaultRateLimit
from chatbot_aziendale.routers import (
    auth,
    categories,
    chats,
    documents,
    health,
    metrics,
    notes,
    users,
)

api_router = APIRouter(prefix="/api/v1")
# Health check e metriche restano fuori dal limite generale: li interrogano i sistemi
# di monitoraggio, anche a intervalli ravvicinati.
api_router.include_router(health.router)
api_router.include_router(metrics.router)
# Limite generale per IP (NFR-SEC-006); login, upload e chat hanno anche il proprio.
for resource in (auth, users, categories, documents, notes, chats):
    api_router.include_router(resource.router, dependencies=[DefaultRateLimit])
