"""Guard: the Alembic history must resolve to exactly one head.

Production runs ``alembic upgrade head`` before serving (docker-compose), which
fails outright with multiple heads. This test keeps branch merges honest.
"""

from __future__ import annotations

import os

from alembic.config import Config
from alembic.script import ScriptDirectory


BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "backend"))


def _script_directory() -> ScriptDirectory:
    config_path = os.path.join(BACKEND_DIR, "alembic.ini")
    cfg = Config(config_path)
    cfg.set_main_option("script_location", os.path.join(BACKEND_DIR, "alembic"))
    return ScriptDirectory.from_config(cfg)


def test_alembic_has_a_single_head():
    heads = _script_directory().get_heads()
    assert len(heads) == 1, f"Multiple Alembic heads would break `alembic upgrade head`: {heads}"


def test_every_revision_resolves_to_the_head():
    script = _script_directory()
    head = script.get_heads()[0]
    # Walking the revision map must not raise (no missing down_revisions).
    revisions = [rev.revision for rev in script.walk_revisions(base="base", head=head)]
    assert revisions, "Migration history is empty"
    assert revisions[0] == head