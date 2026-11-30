"""Pytest-only isolation for Velaris SQLite storage."""
import atexit
import os
import shutil
import tempfile

_DB_DIR = tempfile.mkdtemp(prefix="velaris-pytest-")
os.environ["VELARIS_DB_PATH"] = os.path.join(_DB_DIR, "velaris.db")
atexit.register(shutil.rmtree, _DB_DIR, ignore_errors=True)
