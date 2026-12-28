import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session, object_session

from vektor.core import ratelimit, security
from vektor.core.config import get_settings
from vektor.core.db import get_db
from vektor.core.errors import AppError, not_found
from vektor.modules.identity import service
from vektor.modules.identity.deps import current
from vektor.modules.identity.schemas import (
    CodeIn,
    DeleteAccountIn,
    LoginIn,
    MeOut,
    PasswordIn,
    ProfileIn,
    ProfileOut,
    RegisterIn,
    ResendIn,
    SessionOut,
)
from vektor.modules.identity.service import Authenticated

router = APIRouter()


def _set_cookie(response: Response, token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        security.SESSION_COOKIE,
        token,
        max_age=settings.session_days * 86400,
        httponly=True,
        secure=settings.secure_cookies,
        samesite="lax",
        path="/",
    )


def _clear_cookie(response: Response) -> None:
    response.delete_cookie(security.SESSION_COOKIE, path="/")


def _is_admin(user) -> bool:
    from vektor.modules.admin.service import is_admin

    db = object_session(user)
    return bool(db is not None and is_admin(db, user.id))


def _challenge(db: Session, user, purpose: str) -> JSONResponse:
    """Second step: a code goes to the account's address; the session opens only after /auth/verify."""
    from vektor.modules.identity import codes

    row = codes.start(db, user, purpose)
    return JSONResponse(status_code=202, content={"code_required": True, "challenge": str(row.id)})


def _start_bot(db: Session, user) -> None:
    """A new account trades right away with play money; nothing has to be set up first."""
    from vektor.modules.bot.service import start_for_new_account

    start_for_new_account(db, user.id)


def _me(auth_user) -> MeOut:
    return MeOut(
        id=auth_user.id,
        email=auth_user.email,
        created_at=auth_user.created_at,
        profile=ProfileOut.model_validate(auth_user.profile),
        is_admin=_is_admin(auth_user),
    )


@router.post("/auth/register", status_code=201, response_model=MeOut)
def register(data: RegisterIn, request: Request, response: Response, db: Session = Depends(get_db)):
    ip = security.client_ip(request)
    ratelimit.hit(db, f"register:{security.hash_ip(ip)}", limit=20, window_seconds=3600)
    db.commit()
    from vektor.modules.identity import invites

    invite = invites.check(db, data.invite)
    user = service.register(db, data)
    if invite is not None:
        invites.take(db, invite, user.id)
    agent, country = request.headers.get("user-agent"), security.client_country(request)
    user.signup_ip, user.signup_country, user.signup_user_agent = ip[:45], country, (agent or "")[:300] or None
    from vektor.modules.identity import codes

    if codes.enabled():
        service.audit(db, user.id, "register", ip)
        return _challenge(db, user, "register")
    _start_bot(db, user)
    token = service.open_session(db, user, agent, ip, country)
    service.audit(db, user.id, "register", ip)
    _set_cookie(response, token)
    return _me(user)


@router.post("/auth/login", response_model=MeOut)
def login(data: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    ip = security.client_ip(request)
    ratelimit.hit(db, f"login-ip:{security.hash_ip(ip)}", limit=30, window_seconds=900)
    ratelimit.hit(db, f"login-email:{data.email.lower()}", limit=10, window_seconds=900)
    db.commit()
    user = service.authenticate(db, data.email, data.password)
    from vektor.modules.identity import codes

    if codes.enabled():
        return _challenge(db, user, "login")
    token = service.open_session(db, user, request.headers.get("user-agent"), ip, security.client_country(request))
    service.audit(db, user.id, "login", ip)
    _set_cookie(response, token)
    return _me(user)


@router.post("/auth/verify", response_model=MeOut)
def verify_code(data: CodeIn, request: Request, response: Response, db: Session = Depends(get_db)):
    from vektor.modules.identity import codes

    ip = security.client_ip(request)
    ratelimit.hit(db, f"verify-ip:{security.hash_ip(ip)}", limit=30, window_seconds=900)
    db.commit()
    user, purpose = codes.verify(db, data.challenge, data.code)
    if purpose == "register" or not service.has_signed_in(db, user.id):
        _start_bot(db, user)
    token = service.open_session(db, user, request.headers.get("user-agent"), ip, security.client_country(request))
    service.audit(db, user.id, "login" if purpose == "login" else "email_verified", ip)
    _set_cookie(response, token)
    return _me(user)


@router.post("/auth/resend", status_code=204)
def resend_code(data: ResendIn, request: Request, db: Session = Depends(get_db)):
    from vektor.modules.identity import codes

    ip = security.client_ip(request)
    ratelimit.hit(db, f"resend-ip:{security.hash_ip(ip)}", limit=10, window_seconds=900)
    db.commit()
    codes.resend(db, data.challenge)
    return Response(status_code=204)


@router.post("/auth/logout", status_code=204)
def logout(response: Response, auth: Authenticated = Depends(current), db: Session = Depends(get_db)):
    service.close_session(db, auth.session)
    _clear_cookie(response)
    response.status_code = 204
    return response


@router.get("/me", response_model=MeOut)
def me(auth: Authenticated = Depends(current)):
    return _me(auth.user)


@router.patch("/me/profile", response_model=ProfileOut)
def update_profile(data: ProfileIn, auth: Authenticated = Depends(current), db: Session = Depends(get_db)):
    return ProfileOut.model_validate(service.update_profile(db, auth.user, data))


@router.post("/me/password", status_code=204)
def change_password(
    data: PasswordIn, request: Request, auth: Authenticated = Depends(current), db: Session = Depends(get_db)
):
    ratelimit.hit(db, f"password:{auth.user.id}", limit=10, window_seconds=900)
    db.commit()
    service.change_password(db, auth, data.current_password, data.new_password)
    service.audit(db, auth.user.id, "password_changed", security.client_ip(request))
    return Response(status_code=204)


@router.get("/me/sessions", response_model=list[SessionOut])
def sessions(auth: Authenticated = Depends(current), db: Session = Depends(get_db)):
    return [
        SessionOut(
            id=s.id,
            created_at=s.created_at,
            last_seen_at=s.last_seen_at,
            user_agent=s.user_agent,
            current=s.id == auth.session.id,
        )
        for s in service.list_sessions(db, auth.user.id)
    ]


@router.delete("/me/sessions/{session_id}", status_code=204)
def revoke_session(session_id: uuid.UUID, auth: Authenticated = Depends(current), db: Session = Depends(get_db)):
    service.revoke_session(db, auth.user.id, session_id)
    return Response(status_code=204)


@router.get("/me/export")
def export(request: Request, auth: Authenticated = Depends(current), db: Session = Depends(get_db)):
    service.audit(db, auth.user.id, "export", security.client_ip(request))
    return JSONResponse(
        service.export(db, auth.user),
        headers={"Content-Disposition": 'attachment; filename="vektor-export.json"'},
    )


@router.post("/me/delete", status_code=204)
def delete_account(
    data: DeleteAccountIn,
    request: Request,
    auth: Authenticated = Depends(current),
    db: Session = Depends(get_db),
):
    ratelimit.hit(db, f"delete:{auth.user.id}", limit=5, window_seconds=900)
    db.commit()
    service.delete_account(db, auth.user, data.password)
    response = Response(status_code=204)
    _clear_cookie(response)
    return response


LEGAL_KINDS = {"terms", "privacy", "imprint"}


@router.get("/legal/{kind}")
def legal(kind: str, locale: str = "en"):
    """Legal texts are written by the operator and mounted as files; without them the page says so."""
    if kind not in LEGAL_KINDS or locale not in {"en", "de", "ru"}:
        raise not_found()
    base = Path(get_settings().legal_dir)
    for name in (f"{kind}.{locale}.md", f"{kind}.en.md", f"{kind}.de.md"):
        path = base / name
        if path.is_file():
            return {"kind": kind, "locale": name.split(".")[1], "markdown": path.read_text(encoding="utf-8")}
    raise AppError("not_configured", 404)
