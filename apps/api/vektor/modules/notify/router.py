from fastapi import APIRouter, Depends, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from vektor.core import ratelimit
from vektor.core.db import get_db
from vektor.modules.identity.deps import current
from vektor.modules.identity.service import Authenticated, audit
from vektor.modules.notify import service
from vektor.modules.notify.models import Notification

router = APIRouter()


@router.get("/telegram")
def telegram(auth: Authenticated = Depends(current), db: Session = Depends(get_db)):
    return service.status(db, auth.user.id)


@router.post("/telegram/link-code")
def link_code(auth: Authenticated = Depends(current), db: Session = Depends(get_db)):
    ratelimit.hit(db, f"tg-code:{auth.user.id}", limit=10, window_seconds=3600)
    db.commit()
    return service.link_code(db, auth.user.id)


@router.delete("/telegram", status_code=204)
def unlink(auth: Authenticated = Depends(current), db: Session = Depends(get_db)):
    service.unlink(db, auth.user.id)
    audit(db, auth.user.id, "telegram_unlinked", None)
    return Response(status_code=204)


@router.get("/notifications")
def notifications(auth: Authenticated = Depends(current), db: Session = Depends(get_db)):
    rows = db.scalars(
        select(Notification)
        .where(Notification.owner_id == auth.user.id)
        .order_by(Notification.created_at.desc())
        .limit(50)
    )
    return [
        {
            "time": n.created_at.isoformat(),
            "kind": n.kind,
            "text": service.to_plain(n.text),
            "telegram": "sent" if n.telegram_sent_at else ("error" if n.telegram_error else None),
        }
        for n in rows
    ]
