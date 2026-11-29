from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine

from vektor.core.config import Settings
from vektor.core.db import Base
from vektor.registry import load_modules

if context.config.config_file_name:
    fileConfig(context.config.config_file_name)

load_modules()
target_metadata = Base.metadata
# Settings() directly: migrations need only the database URL, not the secret key.
url = context.config.get_main_option("sqlalchemy.url") or Settings().database_url


def run_offline() -> None:
    context.configure(url=url, target_metadata=target_metadata, literal_binds=True, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


def run_online() -> None:
    engine = create_engine(url)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata, compare_type=True)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_offline()
else:
    run_online()
