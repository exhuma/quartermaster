"""
How the sources of a space are doing, for the people who manage it.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

from purveyor.sources.models import Source
from purveyor.sync.delivery import Problem
from purveyor.sync.models import Collection, File, Job, JobState
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.spaces.content import shared_problems

#: A runner that can read a source takes the job within seconds, or after a few
#: minutes when it is busy.
_PATIENCE = timedelta(minutes=5)

Activity = Literal["idle", "queued", "running"]
Status = Literal["never", "succeeded", "partial", "failed"]


@dataclass(frozen=True, slots=True, kw_only=True)
class SourceState:
    """
    How one source is doing.

    :param activity: What happens right now.
    :param waiting_for_runner: Whether the sync has waited so long that
        probably no runner can read the source.
    :param last_sync_at: When the latest sync ended.
    :param last_success_at: When the latest one ended that did not fail.
    :param last_status: How the latest sync ended; ``partial`` when the source
        was read, but something in it is wrong.
    :param problems: What the latest sync found, and what the files have wrong
        in regard to those of the other sources (:func:`shared_problems`).
    :param files: How many files the source holds now.
    """

    activity: Activity
    waiting_for_runner: bool
    last_sync_at: datetime | None
    last_success_at: datetime | None
    last_status: Status
    problems: list[dict[str, str]]
    files: int


def source_states(
    session: Session, sources: Sequence[Source]
) -> dict[uuid.UUID, SourceState]:
    """Return how each of *sources*, all of one space, is doing, by its id."""
    shared = shared_problems(session, sources[0].space_id) if sources else {}
    ids = [source.id for source in sources]
    jobs: dict[uuid.UUID, list[Job]] = defaultdict(list)
    newest_first = (
        select(Job)
        .where(Job.source_id.in_(ids))
        .order_by(Job.created_at.desc(), Job.id)
    )
    for job in session.scalars(newest_first):
        jobs[job.source_id].append(job)
    counts = {
        source_id: count
        for source_id, count in session.execute(
            select(Collection.source_id, func.count())
            .join(File, File.collection_id == Collection.id)
            .where(Collection.source_id.in_(ids), Collection.job_id.is_(None))
            .group_by(Collection.source_id)
        )
    }
    return {
        i: _state(jobs[i], shared.get(i, []), counts.get(i, 0)) for i in ids
    }


def _state(jobs: list[Job], shared: list[Problem], files: int) -> SourceState:
    """Sum up the *jobs* of one source, which come newest first."""
    running = any(job.state == JobState.RUNNING for job in jobs)
    queued = next((j for j in jobs if j.state == JobState.QUEUED), None)
    ended = next((j for j in jobs if j.finished_at is not None), None)
    good = next((j for j in jobs if j.state == JobState.SUCCEEDED), None)
    problems = [
        *(ended.problems if ended else []),
        *(asdict(problem) for problem in shared),
    ]
    waiting = queued is not None and not running
    since = queued.created_at if queued else datetime.now(UTC)
    return SourceState(
        activity="running" if running else "queued" if queued else "idle",
        waiting_for_runner=waiting and datetime.now(UTC) - since > _PATIENCE,
        last_sync_at=ended.finished_at if ended else None,
        last_success_at=good.finished_at if good else None,
        last_status=_status(ended, problems),
        problems=problems,
        files=files,
    )


def _status(job: Job | None, problems: list[dict[str, str]]) -> Status:
    """Return how a finished *job* ended."""
    if job is None:
        return "never"
    if job.state == JobState.FAILED:
        return "failed"
    return "partial" if problems else "succeeded"
