"""Tests run against a real PostgreSQL database (TEST_DATABASE_URL), migrated with Alembic."""

import os

os.environ.setdefault("SECRET_KEY", "t" * 64)
os.environ.setdefault("APP_URL", "http://atlas.test")
os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://atlas:atlas@localhost:5432/atlas_test"
)

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from atlas.core.db import get_engine, new_session  # noqa: E402

ORIGIN = {"Origin": "http://atlas.test"}


@pytest.fixture(scope="session", autouse=True)
def migrated():
    engine = get_engine()
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    cfg = Config(os.path.join(os.path.dirname(__file__), "..", "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(os.path.dirname(__file__), "..", "migrations"))
    cfg.set_main_option("sqlalchemy.url", os.environ["DATABASE_URL"])
    command.upgrade(cfg, "head")
    yield


@pytest.fixture(autouse=True)
def clean():
    yield
    with get_engine().begin() as conn:
        query = "SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename <> 'alembic_version'"
        tables = conn.execute(text(query)).scalars().all()
        if tables:
            conn.execute(text("TRUNCATE " + ", ".join(f'"{t}"' for t in tables) + " CASCADE"))


@pytest.fixture
def db():
    with new_session() as session:
        yield session
        session.rollback()


@pytest.fixture
def client():
    from atlas.main import app

    with TestClient(app, base_url="http://atlas.test") as c:
        c.headers.update(ORIGIN)
        yield c


PASSWORD = "correct horse battery"


def register(client, email="eva@example.org", password=PASSWORD, name="Eva", **extra):
    body = {
        "email": email,
        "password": password,
        "display_name": name,
        "interface_locale": "de",
        "accept_terms": True,
        "accept_privacy": True,
        "confirm_age": True,
        **extra,
    }
    return client.post("/api/auth/register", json=body)
