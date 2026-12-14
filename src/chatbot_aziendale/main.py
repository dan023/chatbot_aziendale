from fastapi import FastAPI
from .routers import router
from pydantic import BaseModel

class HealthCheckResponse(BaseModel):
    status: str

app = FastAPI(title="Chatbot Aziendale", description="API per il chatbot aziendale", version="0.1.0", prefix="/api/v1")
app.include_router(router)