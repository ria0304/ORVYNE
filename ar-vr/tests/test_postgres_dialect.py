"""PostgreSQL dialect guard.

A PostgreSQL server is not available in every workspace, but the schema must
still be valid for it: every table and index has to compile under the
PostgreSQL dialect (JSON, DateTime(timezone=True), server defaults, reserved
words, partial index predicates). This is a compile-time check, not a live
database - the SQLite suite exercises behaviour.
"""

from __future__ import annotations

from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateIndex, CreateTable

from app.database import Base


def test_every_table_and_index_compiles_for_postgresql():
    dialect = postgresql.dialect()
    tables = list(Base.metadata.sorted_tables)
    assert len(tables) > 100
    for table in tables:
        ddl = str(CreateTable(table).compile(dialect=dialect))
        assert "CREATE TABLE" in ddl
        for index in table.indexes:
            assert "CREATE" in str(CreateIndex(index).compile(dialect=dialect))
