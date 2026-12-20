import json
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait

from fastapi import HTTPException

from .ports import LanguageModel, Progress, TicketRepository
from .schemas import PeriodInput, Topic, TopicsReport

CAPABILITY = "topic-summarizer"

# O período não cabe na janela de contexto do modelo: tickets por chamada.
TICKETS_PER_CALL = 150
# Lotes em paralelo: o mês (34 lotes de ~10 s) cai de ~6 min para ~1 min.
PARALLEL_BATCHES = 6
# Por lote: cobre primário (20 s) + fallback técnico (20 s) do gateway. Um lote que não
# termina nesse tempo derruba a tarefa, que chega a failed antes de 60 s (ADR 0003).
BATCH_TIMEOUT_S = 45


def check_period(period: PeriodInput) -> None:
    if period.start > period.end:
        raise HTTPException(status_code=422, detail="A data inicial é posterior à data final")


def topics(period: PeriodInput, model: LanguageModel, tickets: TicketRepository,
           progress: Progress = lambda done, total: None) -> TopicsReport:
    check_period(period)
    selected = tickets.in_period(period.start, period.end)
    batches = [selected[i:i + TICKETS_PER_CALL] for i in range(0, len(selected), TICKETS_PER_CALL)]
    progress(0, len(selected))

    def run(batch: list[dict]) -> dict:
        content = "\n".join(f"[{t['id']}] {t['text']}" for t in batch)
        return json.loads(model.complete(CAPABILITY, "topics", content, BATCH_TIMEOUT_S))

    answers: list[dict | None] = [None] * len(batches)
    pool = ThreadPoolExecutor(max_workers=PARALLEL_BATCHES)
    try:
        futures = {pool.submit(run, batch): index for index, batch in enumerate(batches)}
        pending, done_count = set(futures), 0
        while pending:
            finished, pending = wait(pending, return_when=FIRST_COMPLETED)
            for future in finished:
                answers[futures[future]] = future.result()  # falha de um lote = falha do relatório
                done_count += len(batches[futures[future]])
            progress(done_count, len(selected))
    finally:
        # Desistir também é cancelar: lotes que ainda não começaram não chegam ao gateway.
        pool.shutdown(wait=False, cancel_futures=True)

    # Consolida na ordem dos lotes, como a versão sequencial: mesmo resultado.
    totals: dict[str, dict] = {}
    for answer in answers:
        for item in answer["topics"]:
            current = totals.setdefault(item["topic"], {"count": 0, "examples": []})
            current["count"] += item["count"]
            current["examples"] = (current["examples"] + item["examples"])[:3]

    items = [Topic(topic=name, **data) for name, data in totals.items()]
    items.sort(key=lambda t: (-t.count, t.topic))
    return TopicsReport(start=period.start, end=period.end, total_tickets=len(selected), topics=items)
