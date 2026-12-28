"""Durable retry queue for the narrowly allowlisted integrity-check operation."""

import time
from uuid import uuid4
from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from .db import get_db
from .models import RecoveryJob, Workspace
from .rooms import current_room
from .schemas import StrictModel
from .security import require_writer
from .service import get_task, verify_task_chain

router = APIRouter(prefix="/v1/room/jobs", tags=["recovery jobs"])
MAX_ATTEMPTS = 3
LEASE_SECONDS = 60


class Submission(StrictModel):
    task_id: str = Field(min_length=1, max_length=36)
    request_id: str = Field(min_length=1, max_length=120, pattern=r"\S")


def describe(job):
    return {
        "id": job.id,
        "task_id": job.task_id,
        "state": job.state,
        "attempts": job.attempts,
        "operation": "verify_integrity",
        "result": job.result,
    }


@router.post("", dependencies=[Depends(require_writer)], status_code=202)
def submit(
    body: Submission, room: Workspace = Depends(current_room), db: Session = Depends(get_db)
):
    if get_task(db, room.tenant_id, body.task_id) is None:
        raise HTTPException(404, "Task not found")

    def existing():
        return db.scalar(
            select(RecoveryJob).where(
                RecoveryJob.tenant_id == room.tenant_id, RecoveryJob.request_id == body.request_id
            )
        )

    def replay(job):
        if job.task_id != body.task_id:
            raise HTTPException(409, "Request ID already used for another task")
        return describe(job)

    job = existing()
    if job:
        return replay(job)
    job = RecoveryJob(
        tenant_id=room.tenant_id,
        task_id=body.task_id,
        request_id=body.request_id,
        available_at=int(time.time()),
    )
    db.add(job)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        duplicate = existing()
        if duplicate is None:
            raise HTTPException(409, "Job submission conflict") from exc
        return replay(duplicate)
    return describe(job)


@router.get("/{job_id}")
def read(job_id: str, room: Workspace = Depends(current_room), db: Session = Depends(get_db)):
    job = db.scalar(
        select(RecoveryJob).where(RecoveryJob.id == job_id, RecoveryJob.tenant_id == room.tenant_id)
    )
    if job is None:
        raise HTTPException(404, "Job not found")
    return describe(job)


def run_once(session_factory, *, now=None):
    """Claim one due job using a compare-and-swap lease. Never execute arbitrary text."""
    now = int(time.time()) if now is None else now
    with session_factory() as db:
        due = RecoveryJob.state.in_(["queued", "running"]) & (RecoveryJob.available_at <= now)
        # A crashed final attempt is terminal; it cannot restart indefinitely.
        db.execute(
            update(RecoveryJob)
            .where(due, RecoveryJob.attempts >= MAX_ATTEMPTS)
            .values(state="failed", lease_id=None, result={"error": "Attempt budget exhausted"})
        )
        job = db.scalar(
            select(RecoveryJob)
            .where(due, RecoveryJob.attempts < MAX_ATTEMPTS)
            .order_by(RecoveryJob.available_at, RecoveryJob.id)
            .limit(1)
        )
        if job is None:
            db.commit()
            return False
        lease = str(uuid4())
        identity = (job.id, job.tenant_id, job.task_id, job.attempts + 1)
        won = db.execute(
            update(RecoveryJob)
            .where(RecoveryJob.id == job.id, due, RecoveryJob.attempts == job.attempts)
            .values(
                state="running",
                attempts=job.attempts + 1,
                available_at=now + LEASE_SECONDS,
                lease_id=lease,
            )
        )
        db.commit()
        if won.rowcount != 1:
            return False
    job_id, tenant, task_id, attempt = identity
    try:
        with session_factory() as db:
            if get_task(db, tenant, task_id) is None:
                raise ValueError("Missing task")
            result = verify_task_chain(db, tenant, task_id)
        state = "succeeded"
    except Exception:
        # Exception text can contain infrastructure secrets. Store a generic reason.
        result = {"error": "Integrity check unavailable"}
        state = "queued" if attempt < MAX_ATTEMPTS else "failed"
    with session_factory() as db:
        db.execute(
            update(RecoveryJob)
            .where(
                RecoveryJob.id == job_id,
                RecoveryJob.lease_id == lease,
                RecoveryJob.state == "running",
            )
            .values(state=state, lease_id=None, result=result, available_at=now + 2**attempt)
        )
        db.commit()
    return True


def main():
    import argparse
    from .db import SessionLocal

    parser = argparse.ArgumentParser(description="Process safe IQ integrity jobs")
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    while True:
        processed = run_once(SessionLocal)
        if args.once:
            return
        if not processed:
            time.sleep(1)
