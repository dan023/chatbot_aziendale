"""Metriche Prometheus (NFR-MNT-004): API, job, database, storage, indice e Ollama.

Registro per istanza dell'app (niente registro globale: i test creano molte app).
Le grandezze che vivono nel database (documenti per stato, coda, worker attivi) si
leggono al momento della richiesta di `/metrics`, così valgono anche per il worker,
che gira in un processo separato.

Etichette a cardinalità limitata: il percorso è il modello della rotta
(`/api/v1/documents/{document_id}`), mai l'URL effettivo.
"""

from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)

from chatbot_aziendale.models.document import DocumentStatus

CONTENT_TYPE = CONTENT_TYPE_LATEST

COMPONENTS = ("database", "storage", "index", "worker", "ollama")


class Metrics:
    def __init__(self) -> None:
        r = self.registry = CollectorRegistry()

        # API
        self.http_requests = Counter(
            "chatbot_http_requests",
            "Richieste HTTP servite",
            ["method", "route", "status"],
            registry=r,
        )
        self.http_duration = Histogram(
            "chatbot_http_request_duration_seconds",
            "Durata delle richieste HTTP (per lo streaming: fino all'ultimo byte)",
            ["method", "route"],
            buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10, 30, 60, 120),
            registry=r,
        )
        self.rate_limited = Counter(
            "chatbot_rate_limited", "Richieste respinte dal rate limiting", ["scope"], registry=r
        )

        # Ollama (chiamate fatte da questo processo API)
        self.llm_requests = Counter(
            "chatbot_llm_requests",
            "Generazioni chieste al modello, per esito (complete, interrupted o codice di errore)",
            ["outcome"],
            registry=r,
        )
        self.llm_first_token = Histogram(
            "chatbot_llm_first_token_seconds",
            "Attesa della prima parola dal modello (NFR-PERF-004: 10 s)",
            buckets=(0.25, 0.5, 1, 2, 5, 10, 20, 30, 60, 120, 180),
            registry=r,
        )
        self.llm_duration = Histogram(
            "chatbot_llm_generation_seconds",
            "Durata complessiva della generazione",
            buckets=(1, 2, 5, 10, 20, 30, 60, 120, 300),
            registry=r,
        )

        # Stato letto al momento della richiesta di /metrics
        self.component_up = Gauge(
            "chatbot_component_up", "1 se il componente funziona", ["component"], registry=r
        )
        self.documents = Gauge("chatbot_documents", "Documenti per stato", ["status"], registry=r)
        self.queue_oldest = Gauge(
            "chatbot_indexing_queue_oldest_seconds",
            "Da quanto aspetta il documento più vecchio in coda o in elaborazione",
            registry=r,
        )
        self.index_chunks = Gauge(
            "chatbot_index_chunks", "Frammenti interrogabili nell'indice testuale", registry=r
        )
        self.storage_documents_bytes = Gauge(
            "chatbot_storage_documents_bytes", "Spazio occupato dai documenti caricati", registry=r
        )
        self.storage_free_bytes = Gauge(
            "chatbot_storage_free_bytes", "Spazio libero nel filesystem dello storage", registry=r
        )
        self.workers_alive = Gauge(
            "chatbot_workers_alive", "Worker di indicizzazione attivi (battito recente)", registry=r
        )
        self.worker_jobs = Gauge(
            "chatbot_worker_jobs",
            "Job elaborati dai worker attivi dal loro avvio, per esito",
            ["outcome"],
            registry=r,
        )

        for component in COMPONENTS:
            self.component_up.labels(component)
        for status in DocumentStatus:
            self.documents.labels(status.value)
        for outcome in ("done", "failed"):
            self.worker_jobs.labels(outcome)

    def observe_request(self, method: str, route: str, status: int, seconds: float) -> None:
        self.http_requests.labels(method, route, str(status)).inc()
        self.http_duration.labels(method, route).observe(seconds)

    def render(self) -> bytes:
        return generate_latest(self.registry)
