from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from atlas.ai import gateway
from atlas.core.db import get_db
from atlas.modules.identity.deps import current
from atlas.modules.identity.service import Authenticated

router = APIRouter()


@router.get("/ai/status")
def ai_status(auth: Authenticated = Depends(current), db: Session = Depends(get_db)):
    return gateway.status(db, auth.user.id)
