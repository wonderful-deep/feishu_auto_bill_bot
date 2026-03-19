from __future__ import annotations

import shutil
from datetime import datetime
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import delete, select, text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import SessionLocal, get_db
from app.models import AuditLog, BudgetWeek, Transaction
from app.services.budget_service import BudgetService

router = APIRouter(prefix="/admin", tags=["admin"])
settings = get_settings()


def _local_only(request: Request) -> None:
    host = request.client.host if request.client else ""
    if host not in {"127.0.0.1", "::1"}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="admin only on localhost")


def _audit(db: Session, action: str, detail: str, actor: str = "local_admin") -> None:
    db.add(AuditLog(actor_user_id=actor, action=action, detail=detail))
    db.flush()


@router.get("/health")
def admin_health(request: Request):
    _local_only(request)
    return {"ok": True}


@router.post("/db/cleanup")
def cleanup_transactions(
    request: Request,
    before: str = Query(..., description="delete transactions before this ISO datetime"),
    chat_id: Optional[str] = None,
    user_id: Optional[str] = None,
    db: Session = Depends(get_db),
):
    _local_only(request)
    try:
        before_dt = datetime.fromisoformat(before)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="invalid datetime format") from exc
    stmt = delete(Transaction).where(Transaction.created_at < before_dt)
    if chat_id:
        stmt = stmt.where(Transaction.chat_id == chat_id)
    if user_id:
        stmt = stmt.where(Transaction.user_id == user_id)
    result = db.execute(stmt)
    budget = BudgetService(db)
    if chat_id:
        budget.rebuild_chat_weeks(chat_id=chat_id, include_vehicle_income=settings.include_vehicle_income)
    else:
        db.execute(delete(BudgetWeek))
    _audit(db, "cleanup_transactions", f"before={before},chat={chat_id},user={user_id},rows={result.rowcount}")
    db.commit()
    return {"deleted": result.rowcount or 0}


@router.post("/db/backup")
def backup_db(request: Request, db: Session = Depends(get_db)):
    _local_only(request)
    data_dir = Path(settings.data_dir)
    src = data_dir / "billbot.db"
    if not src.exists():
        raise HTTPException(status_code=404, detail="database file missing")
    backup_dir = data_dir / "backup"
    backup_dir.mkdir(parents=True, exist_ok=True)
    target = backup_dir / f"billbot-{datetime.now().strftime('%Y%m%d-%H%M%S')}.db"
    db.close()
    shutil.copy2(src, target)
    with SessionLocal() as session:
        _audit(session, "backup_db", str(target))
        session.commit()
    return {"backup_path": str(target)}


@router.post("/db/purge")
def purge_all(
    request: Request,
    confirm: str = Query(..., description="must be PURGE_ALL"),
    db: Session = Depends(get_db),
):
    _local_only(request)
    if confirm != "PURGE_ALL":
        raise HTTPException(status_code=400, detail="confirm must be PURGE_ALL")
    table_names = [
        "transactions",
        "budget_weeks",
        "budget_policies",
        "event_idempotency",
    ]
    for t in table_names:
        db.execute(text(f"DELETE FROM {t}"))
    _audit(db, "purge_all", "all business tables")
    db.commit()
    return {"purged": table_names}


@router.get("/audits")
def list_audits(request: Request, limit: int = 50, db: Session = Depends(get_db)):
    _local_only(request)
    rows = db.scalars(select(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit)).all()
    return {
        "items": [
            {"id": r.id, "actor": r.actor_user_id, "action": r.action, "detail": r.detail, "time": r.created_at.isoformat()}
            for r in rows
        ]
    }
