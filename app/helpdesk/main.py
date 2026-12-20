import json
import os
from collections.abc import Iterator

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse, StreamingResponse

from . import classification, extraction, report, suggestion
from .adapters.gateway import GatewayLanguageModel
from .adapters.jobs_memory import InMemoryJobRunner
from .adapters.tickets_file import JsonlTicketRepository
from .ports import ModelUnavailable
from .schemas import Classification, OrderData, PeriodInput, TicketInput, TopicsReport

# Ponto de composição: o único lugar que lê o ambiente e conhece os adaptadores concretos.
language_model = GatewayLanguageModel(os.environ["GATEWAY_URL"], os.environ["GATEWAY_API_KEY"])
ticket_repository = JsonlTicketRepository(os.environ.get("TICKETS_FILE", "/data/tickets.jsonl"))
jobs = InMemoryJobRunner()

app = FastAPI(title="Helpdesk")


@app.exception_handler(ModelUnavailable)
def model_unavailable(request: Request, error: ModelUnavailable) -> JSONResponse:
    # Erro explícito, gerado pela aplicação, em vez de 500 genérico ou 504 da borda.
    return JSONResponse(status_code=503, content={"detail": str(error)})


@app.get("/health")
def health():
    return {"status": "ok"}


# F1: síncrono (ADR 0003).
@app.post("/tickets/classification")
def classify_ticket(ticket: TicketInput) -> Classification:
    return classification.classify(ticket, language_model)


# F4: síncrono, sem fallback com modelo fraco (ADRs 0003 e 0005).
@app.post("/tickets/extraction")
def extract_order_data(ticket: TicketInput) -> OrderData:
    return extraction.extract(ticket, language_model)


# F2: streaming SSE (ADR 0003).
def _sse(data: dict, event: str | None = None) -> str:
    head = f"event: {event}\n" if event else ""
    return f"{head}data: {json.dumps(data, ensure_ascii=False)}\n\n"


@app.post("/tickets/reply-suggestion", response_model=None)
def suggest_reply(ticket: TicketInput) -> StreamingResponse:
    chunks = suggestion.suggest(ticket, language_model)
    # Espera o primeiro trecho antes de abrir o stream: se nenhum destino do gateway
    # responder, o cliente recebe um 503 explícito em vez de um 200 vazio.
    first = next(chunks, "")

    def events() -> Iterator[str]:
        if first:
            yield _sse({"chunk": first})
        try:
            for chunk in chunks:
                yield _sse({"chunk": chunk})
        except ModelUnavailable:
            yield _sse({"ticket_id": ticket.ticket_id, "message": "A geração foi interrompida"}, "error")
            return
        yield _sse({"ticket_id": ticket.ticket_id}, "end")

    # X-Accel-Buffering: sem isso o nginx da borda acumula os trechos e entrega em bloco.
    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# F3: Asynchronous Request-Reply (ADR 0003).
RETRY_AFTER_S = "5"


@app.post("/reports/topics", status_code=202, response_model=None)
def request_topics_report(period: PeriodInput) -> JSONResponse:
    report.check_period(period)
    job_id = jobs.submit(lambda progress: report.topics(period, language_model, ticket_repository, progress))
    return JSONResponse(status_code=202, content={"job_id": job_id, "state": "pending"},
                        headers={"Location": f"/reports/topics/status/{job_id}", "Retry-After": RETRY_AFTER_S})


def _job_or_404(job_id: str) -> dict | JSONResponse:
    job = jobs.get(job_id)
    return job if job else JSONResponse(status_code=404, content={"detail": "Relatório não encontrado"})


@app.get("/reports/topics/status/{job_id}", response_model=None)
def topics_report_status(job_id: str) -> JSONResponse | RedirectResponse:
    job = _job_or_404(job_id)
    if isinstance(job, JSONResponse):
        return job
    if job["state"] == "done":
        return RedirectResponse(f"/reports/topics/{job_id}", status_code=303)
    body = {"state": job["state"], "progress": job["progress"]}
    if job["state"] == "failed":
        body["reason"] = job["reason"]
    headers = {} if job["state"] == "failed" else {"Retry-After": RETRY_AFTER_S}
    return JSONResponse(status_code=200, content=body, headers=headers)


@app.get("/reports/topics/{job_id}", response_model=None)
def topics_report_result(job_id: str) -> TopicsReport | JSONResponse:
    job = _job_or_404(job_id)
    if isinstance(job, JSONResponse):
        return job
    if job["state"] != "done":
        return JSONResponse(status_code=409, content={"detail": f"Relatório ainda não está pronto ({job['state']})"},
                            headers={"Location": f"/reports/topics/status/{job_id}"})
    return TopicsReport(**job["result"])
