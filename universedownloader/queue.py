"""Antrean unduhan persisten (FR-30).

State di disk JSON; aman dari restart; tidak menyimpan secret (header
kustom **tidak** disimpan ke queue file secara default).
"""
from __future__ import annotations

import json
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path

__all__ = ["QueueJob", "Queue", "JobStatus"]

JobStatus = str  # queued | downloading | paused | completed | failed | cancelled | skipped


@dataclass
class QueueJob:
    id: str
    url: str
    output_dir: str = "."
    filename: str | None = None
    connections: int = 4
    retry: int = 3
    max_segments: int | None = None
    use_extractor: bool | None = None
    mode: str | None = None
    rate_limit: float | None = None
    cookies: str | None = None
    status: JobStatus = "queued"
    added: float = field(default_factory=time.time)
    updated: float = field(default_factory=time.time)
    result_path: str | None = None
    error: str | None = None
    attempts: int = 0

    def to_json(self) -> dict:
        return asdict(self)


class Queue:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.jobs: list[QueueJob] = []
        self._load()

    def _load(self) -> None:
        if self.path.exists():
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                self.jobs = [QueueJob(**j) for j in raw]
            except (json.JSONDecodeError, TypeError, OSError):
                self.jobs = []

    def _save(self) -> None:
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps([j.to_json() for j in self.jobs], ensure_ascii=False, indent=2),
                       encoding="utf-8")
        tmp.replace(self.path)

    def add(self, url: str, **kw) -> QueueJob:
        job = QueueJob(id=uuid.uuid4().hex[:12], url=url, **kw)
        self.jobs.append(job)
        self._save()
        return job

    def list(self, status: JobStatus | None = None) -> list[QueueJob]:
        if status is None:
            return list(self.jobs)
        return [j for j in self.jobs if j.status == status]

    def update(self, job_id: str, **fields) -> QueueJob | None:
        for j in self.jobs:
            if j.id == job_id:
                for k, v in fields.items():
                    setattr(j, k, v)
                j.updated = time.time()
                self._save()
                return j
        return None

    def remove(self, job_id: str) -> bool:
        n = len(self.jobs)
        self.jobs = [j for j in self.jobs if j.id != job_id]
        changed = len(self.jobs) != n
        if changed:
            self._save()
        return changed

    def clear(self) -> None:
        self.jobs = []
        self._save()

    def clear_completed(self) -> None:
        self.jobs = [j for j in self.jobs if j.status not in ("completed", "cancelled", "skipped")]
        self._save()
