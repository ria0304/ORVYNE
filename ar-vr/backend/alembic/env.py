from __future__ import annotations

import os
from logging.config import fileConfig

from alembic import context
from app.config import DATABASE_URL
from app.database import Base
from sqlalchemy import Column, MetaData, String, Table, engine_from_config, inspect, pool, text

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def get_url() -> str:
    return os.getenv("DATABASE_URL", DATABASE_URL)


def run_migrations_offline() -> None:
    context.configure(
        url=get_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def ensure_version_table(connection) -> None:
    """Make room for long revision ids before Alembic writes one.

    Alembic creates ``alembic_version.version_num`` as VARCHAR(32). Some of our
    revision ids are longer: SQLite ignores the limit, PostgreSQL rejects the
    upgrade. Create the table wider, or widen an existing one.
    """
    if not inspect(connection).has_table("alembic_version"):
        Table(
            "alembic_version",
            MetaData(),
            Column("version_num", String(128), primary_key=True, nullable=False),
        ).create(connection)
    elif connection.dialect.name == "postgresql":
        connection.execute(text("ALTER TABLE alembic_version ALTER COLUMN version_num TYPE VARCHAR(128)"))
    connection.commit()


def run_migrations_online() -> None:
    section = config.get_section(config.config_ini_section, {})
    section["sqlalchemy.url"] = get_url()
    connectable = engine_from_config(section, prefix="sqlalchemy.", poolclass=pool.NullPool)
    with connectable.connect() as connection:
        ensure_version_table(connection)
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
