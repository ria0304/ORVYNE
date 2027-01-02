"""Shared object storage abstraction: local filesystem or S3/minio-compatible.

Default backend: "local" (existing filesystem behaviour). Switch to "minio"
by setting STORAGE_BACKEND=minio and the MINIO_* environment variables.

Interface provides deterministic I/O operations that work identically regardless
of backend. Importers (avatar/store.py, etc.) should use the exported functions
rather than directly manipulating Path objects when STORAGE_BACKEND != local.

Directory constants (ASSETS_DIR, GARMENTS_DIR, AVATAR_ASSETS_DIR) are always
available as module-level names but may refer to virtual paths when using minio.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Optional, Union, List

# ─── Backend selection ──────────────────────────────────────────────────────

_BACKEND = os.getenv("STORAGE_BACKEND", "local").strip().lower()
STORAGE_BACKEND = _BACKEND

if _BACKEND not in ("local", "minio"):
    raise RuntimeError(f"Invalid STORAGE_BACKEND: {_BACKEND!r}. Must be 'local' or 'minio'.")

# ─── Directory constants — always available at module level ──────────────────

if _BACKEND == "local":
    _ASSETS_DIR = Path(os.getenv(
        "ASSETS_DIR",
        str(Path(__file__).resolve().parent.parent / "assets")
    ))
    _GARMENTS_DIR = _ASSETS_DIR / "garments"
    _AVATAR_ASSETS_DIR = _ASSETS_DIR / "avatars"
    for d in (_ASSETS_DIR, _GARMENTS_DIR, _AVATAR_ASSETS_DIR):
        d.mkdir(parents=True, exist_ok=True)
elif _BACKEND == "minio":
    _ASSETS_DIR = Path("minio://")
    _GARMENTS_DIR = Path("minio://")
    _AVATAR_ASSETS_DIR = Path("minio://")

ASSETS_DIR = _ASSETS_DIR  # noqa: F811 - redefined per backend
GARMENTS_DIR = _GARMENTS_DIR  # noqa: F811
AVATAR_ASSETS_DIR = _AVATAR_ASSETS_DIR  # noqa: F811

# ─── I/O operations — local backend ─────────────────────────────────────────

if _BACKEND == "local":

    def write_bytes(path: Union[str, Path], data: bytes) -> str:
        p = Path(path) if isinstance(path, str) else path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        return str(p)

    def read_bytes(path: Union[str, Path]) -> bytes:
        p = Path(path) if isinstance(path, str) else path
        return p.read_bytes()

    def delete_path(path: Union[str, Path]) -> None:
        p = Path(path) if isinstance(path, str) else path
        try:
            p.unlink()
        except FileNotFoundError:
            pass

    def path_exists(path: Union[str, Path]) -> bool:
        p = Path(path) if isinstance(path, str) else path
        return p.exists()

    def list_dir(path: Union[str, Path]) -> List[str]:
        p = Path(path) if isinstance(path, str) else path
        return [f.name for f in p.iterdir()] if p.exists() else []

    def get_size(path: Union[str, Path]) -> int:
        p = Path(path) if isinstance(path, str) else path
        try:
            return p.stat().st_size
        except FileNotFoundError:
            return 0

# ─── I/O operations — minio / S3 backend ─────────────────────────────────────

if _BACKEND == "minio":

    MINIO_ENDPOINT = os.getenv("MINIO_ENDPOINT", "").strip()
    MINIO_BUCKET = os.getenv("MINIO_BUCKET", "").strip()
    MINIO_ACCESS_KEY = os.getenv("MINIO_ACCESS_KEY", "").strip()
    MINIO_SECRET_KEY = os.getenv("MINIO_SECRET_KEY", "").strip()
    MINIO_SECURE = os.getenv("MINIO_SECURE", "true").strip().lower() not in ("0", "false", "no")

    if not all([MINIO_ENDPOINT, MINIO_BUCKET, MINIO_ACCESS_KEY, MINIO_SECRET_KEY]):
        missing = [v for v in ("MINIO_ENDPOINT", "MINIO_BUCKET", "MINIO_ACCESS_KEY", "MINIO_SECRET_KEY")
                   if not os.getenv(v, "").strip()]
        raise RuntimeError(f"Minio backend enabled but missing required env vars: {', '.join(missing)}")

    import boto3  # type: ignore
    from botocore.config import Config  # type: Ignore

    _S3_CLIENT = boto3.client(
        "s3",
        endpoint_url=MINIO_ENDPOINT if not MINIO_SECURE else None,
        aws_access_key_id=MINIO_ACCESS_KEY,
        aws_secret_access_key=MINIO_SECRET_KEY,
        config=Config(
            retries={"max_attempts": 5, "mode": "standard"},
            signature_version="s3v4",
        ),
        verify=MINIO_SECURE,
    )

    try:
        _S3_CLIENT.head_bucket(Bucket=MINIO_BUCKET)
    except Exception:
        _S3_CLIENT.create_bucket(Bucket=MINIO_BUCKET)

    def write_bytes(path: Union[str, Path], data: bytes) -> str:
        key = str(path).lstrip("/")
        _S3_CLIENT.put_object(Bucket=MINIO_BUCKET, Key=key, Body=data)
        return key

    def read_bytes(path: Union[str, Path]) -> bytes:
        key = str(path).lstrip("/")
        response = _S3_CLIENT.get_object(Bucket=MINIO_BUCKET, Key=key)
        return response["Body"].read()

    def delete_path(path: Union[str, Path]) -> None:
        key = str(path).lstrip("/")
        try:
            _S3_CLIENT.delete_object(Bucket=MINIO_BUCKET, Key=key)
        except Exception:
            pass

    def path_exists(path: Union[str, Path]) -> bool:
        key = str(path).lstrip("/")
        try:
            _S3_CLIENT.head_object(Bucket=MINIO_BUCKET, Key=key)
            return True
        except Exception:
            return False

    def list_dir(path: Union[str, Path]) -> List[str]:
        prefix = str(path).lstrip("/")
        try:
            objects = _S3_CLIENT.list_objects_v2(Bucket=MINIO_BUCKET, Prefix=prefix)
            return [obj["Key"].split("/")[-1] for obj in objects.get("Contents", []) if obj["Key"] != prefix]
        except Exception:
            return []

    def get_size(path: Union[str, Path]) -> int:
        key = str(path).lstrip("/")
        try:
            response = _S3_CLIENT.head_object(Bucket=MINIO_BUCKET, Key=key)
            return response["ContentLength"]
        except Exception:
            return 0

# ─── Export names ────────────────────────────────────────────────────────___

__all__ = [
    "ASSETS_DIR",
    "GARMENTS_DIR",
    "AVATAR_ASSETS_DIR",
    "STORAGE_BACKEND",
    "write_bytes",
    "read_bytes",
    "delete_path",
    "path_exists",
    "list_dir",
    "get_size",
]
