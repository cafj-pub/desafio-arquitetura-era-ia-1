"""Tarefas assíncronas em memória, cada uma numa thread (ADR 0003, seção F3).

Estado não sobrevive a reinício da aplicação (fora de escopo do desafio). Uma tarefa nunca
fica presa em running: qualquer exceção do trabalho a leva a failed, com o motivo.
"""
import threading
import uuid
from collections.abc import Callable
from typing import Any

from ..ports import JobRunner, Progress


class InMemoryJobRunner(JobRunner):
    def __init__(self):
        self._jobs: dict[str, dict] = {}
        self._lock = threading.Lock()

    def submit(self, work: Callable[[Progress], Any]) -> str:
        job_id = uuid.uuid4().hex[:12]
        with self._lock:
            self._jobs[job_id] = {"state": "pending", "progress": None, "reason": None, "result": None}
        threading.Thread(target=self._run, args=(job_id, work), daemon=True).start()
        return job_id

    def get(self, job_id: str) -> dict | None:
        with self._lock:
            job = self._jobs.get(job_id)
            return dict(job) if job else None

    def _update(self, job_id: str, **fields) -> None:
        with self._lock:
            self._jobs[job_id].update(fields)

    def _run(self, job_id: str, work: Callable[[Progress], Any]) -> None:
        self._update(job_id, state="running")
        try:
            result = work(lambda done, total: self._update(job_id, progress=f"{done}/{total}"))
        except Exception as e:  # noqa: BLE001 - toda falha vira estado visível ao cliente
            self._update(job_id, state="failed", reason=str(e) or type(e).__name__)
            return
        self._update(job_id, state="done", result=result.model_dump(mode="json"))
