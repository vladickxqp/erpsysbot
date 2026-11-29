from fastapi import Depends, Request
from sqlalchemy.orm import Session

from vektor.core.db import get_db
from vektor.core.errors import AppError
from vektor.core.security import SESSION_COOKIE
from vektor.modules.identity.service import Authenticated, resolve


def current(request: Request, db: Session = Depends(get_db)) -> Authenticated:
    auth = resolve(db, request.cookies.get(SESSION_COOKIE))
    if auth is None:
        raise AppError("unauthenticated", 401)
    return auth
