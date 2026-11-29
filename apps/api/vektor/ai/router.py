from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from vektor.ai import gateway
from vektor.core.db import get_db
from vektor.modules.identity.deps import current
from vektor.modules.identity.service import Authenticated

router = APIRouter()


@router.get("/ai/status")
def ai_status(auth: Authenticated = Depends(current), db: Session = Depends(get_db)):
    return gateway.status(db, auth.user.id)
