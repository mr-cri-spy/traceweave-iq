"""Atomic fixed-minute budgets shared across API processes."""

import time

from fastapi import HTTPException
from sqlalchemy import case, or_, and_
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from .models import RequestBudget


def clock() -> int:
    return int(time.time())


def consume(db, tenant: str, scope: str, limit: int):
    if not limit:
        return
    now = clock()
    minute = now // 60
    table = RequestBudget.__table__
    dialect = db.get_bind().dialect.name
    if dialect not in {"sqlite", "postgresql"}:
        raise HTTPException(503, "Request budgeting unavailable")
    insert = sqlite_insert if dialect == "sqlite" else pg_insert
    statement = insert(table).values(tenant_id=tenant, scope=scope, minute=minute, used=1)
    statement = statement.on_conflict_do_update(
        index_elements=[table.c.tenant_id, table.c.scope],
        set_={"minute": minute, "used": case((table.c.minute < minute, 1), else_=table.c.used + 1)},
        where=or_(table.c.minute < minute, and_(table.c.minute == minute, table.c.used < limit)),
    ).returning(table.c.used)
    accepted = db.execute(statement).scalar_one_or_none()
    db.commit()
    if accepted is None:
        raise HTTPException(
            429, "Tenant request budget exhausted", headers={"Retry-After": str(60 - now % 60)}
        )
