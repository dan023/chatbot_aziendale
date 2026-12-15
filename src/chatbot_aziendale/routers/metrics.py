"""Metriche in formato Prometheus (NFR-MNT-004): solo admin o `METRICS_TOKEN`."""

from fastapi import APIRouter, Response

from chatbot_aziendale.core.metrics import CONTENT_TYPE
from chatbot_aziendale.dependencies import (
    LLMDep,
    MetricsAccess,
    MetricsDep,
    SessionDep,
    SettingsDep,
    StorageDep,
)
from chatbot_aziendale.services import monitoring

router = APIRouter(prefix="/metrics", tags=["monitoring"], dependencies=[MetricsAccess])


@router.get(
    "",
    response_class=Response,
    responses={200: {"content": {CONTENT_TYPE: {}}, "description": "Formato testo Prometheus"}},
)
async def metrics(
    metrics: MetricsDep,
    session: SessionDep,
    storage: StorageDep,
    llm: LLMDep,
    settings: SettingsDep,
) -> Response:
    await monitoring.collect_metrics(metrics, session, storage, llm, settings)
    return Response(metrics.render(), media_type=CONTENT_TYPE)
