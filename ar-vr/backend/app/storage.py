"""Shared object storage abstraction: local filesystem or S3/minio-compatible.

Default backend: "local" (existing filesystem behaviour). Switch to "minio"
by setting MINIO_ENDPOINT in the environment; all other MINIO_* vars are
then required.

Interface mirrors the existing file-based operations used by avatar/store.py,
upload_security.py, and the garment/config pathways.
"""

from __future__ import annotations

import os
import io
from pathlib import Path
from typing import Any, Optional, Tuple, Union

# ─── Backend selection ──────────────────────────────────────────────────────

_BACKEND = os.getenv("STORAGE_BACKEND", "local").strip().lower()

if _BACKEND not in ("local", "minio"):
    raise RuntimeError(f"Invalid STORAGE_BACKEND: {_BACKEND!r}. Must be 'local' or 'minio'.")

# ─── Local backend paths ────────────────────────────────────────────────────

ASSETS_DIR = Path(os.getenv("ASSETS_DIR", str(Path(__file__).resolve().parent.parent / "assets")))
GARMENTS_DIR = ASSETS_DIR / "garments"
AVATAR_ASSETS_DIR = ASSETS_DIR / "avatars"
PUBLIC_AVATAR_DIR = AVATAR_ASSETS_DIR / "private"


def _ensure_local_dirs() -> None:
    for d in (ASSETS_DIR, GARMENTS_DIR, AVATAR_ASSETS_DIR):
        d.mkdir(parents=True, exist_ok=True)


if _BACKEND == "local":
    _ensure_local_dirs()

# ─── Minio / S3 backend ─────────────────────────────────────────────────────

if _BACKEND == "minio":
    MINIO_ENDPOINT = os.getenv("MINIO_ENDPOINT", "").strip()
    MINIO_BUCKET = os.getenv("MINIO_BUCKET", "").strip()
    MINIO_ACCESS_KEY = os.getenv("MINIO_ACCESS_KEY", "").strip()
    MINIO_SECRET_KEY = os.getenv("MINIO_SECRET_KEY", "").strip()
    MINIO_SECURE = os.getenv("MINIO_SECURE", "true").strip().lower() not in ("0", "false", "no")

    if not all([MINIO_ENDPOINT, MINIO_BUCKET, MINIO_ACCESS_KEY, MINIO_SECRET_KEY]):
        missing = [v for v in ("MINIO_ENDPOINT", "MINIO_BUCKET", "MINIO_ACCESS_KEY", "MINIO_SECRET_KEY") if not os.getenv(v, "").strip()]
        raise RuntimeError(f"Minio backend enabled but missing required env vars: {', '.join(missing)}")

    try:
        import boto3  # type: ignore
        from botocore.config import Config  # type: Ignore

        _s3_client = boto3.client(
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

        # Ensure bucket exists on first import
        try:
            _s3_client.head_bucket(Bucket=MINIO_BUCKET)
        except Exception:
            _s3_client.create_bucket(Bucket=MINIO_BUCKET)

    except ImportError as exc:
        raise RuntimeError("Minio backend requested but 'boto3' is not installed") from exc

# ─── Public API (identical interface regardless of backend) ───────────────────

if _BACKEND == "local":
    _local = True

    def _local_path(*parts: str) -> Path:
        return ASSETS_DIR.joinpath(*parts) if parts else ASSETS_DIR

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

    def list_dir(path: Union[str, Path]) -> list[str]:
        p = Path(path) if isinstance(path, str) else path
        return [f.name for f in p.iterdir()] if p.exists() else []

    def get_size(path: Union[str, Path]) -> int:
        p = Path(path) if isinstance(path, str) else path
        try:
            return p.stat().st_size
        except FileNotFoundError:
            return 0


elif _BACKEND == "minio":
    _local = False

    def _make_key(*parts: str) -> str:
        return "/".join(parts)

    def write_bytes(path: Union[str, Path], data: bytes) -> str:
        key = _make_key(*str(path).split("/"))
        _s3_client.put_object(Bucket=MINIO_BUCKET, Key=key, Body=data)
        return key

    def read_bytes(path: Union[str, Path]) -> bytes:
        key = _make_key(*str(path).split("/")) if isinstance(path, str) else _make_key(*str(path).split("/"))
        response = _s3_client.get_object(Bucket=MINIO_BUCKET, Key=key)
        return response["Body"].read()

    def delete_path(path: Union[str, Path]) -> None:
        key = _make_key(*str(path).split("/")) if isinstance(path, str) else _make_key(*str(path).split("/"))
        try:
            _s3_client.delete_object(Bucket=MINIO_BUCKET, Key=key)
        except Exception:
            pass

    def path_exists(path: Union[str, Path]) -> bool:
        key = _make_key(*str(path).split("/")) if isinstance(path, str) else _make_key(*str(path).split("/"))
        try:
            _s3_client.head_object(Bucket=MINIO_BUCKET, Key=key)
            return True
        except Exception:
            return False

    def list_dir(path: Union[str, Path]) -> list[str]:
        prefix = _make_key(*str(path).split("/")) if isinstance(path, str) else _make_key(*str(path).split("/"))
        try:
            objects = _s3_client.list_objects_v2(Bucket=MINIO_BUCKET, Prefix=prefix)
            return [obj["Key"].split("/")[-1] for obj in objects.get("Contents", []) if obj["Key"] != prefix]
        except Exception:
            return []

    def get_size(path: Union[str, Path]) -> int:
        key = _make_key(*str(path).split("/")) if isinstance(path, str) else _make_key(*str(path).split("/"))
        try:
            response = _s3_client.head_object(Bucket=MINIO_BUCKET, Key=key)
            return response["ContentLength"]
        except Exception:
            return 0

# ─── Export names expected by importers ──────────────────────────────────────

ASSETS_DIR_EXPORT = ASSETS_DIR
GARMENTS_DIR_EXPORT = GARMENTS_DIR
AVATAR_ASSETS_DIR_EXPORT = AVATAR_ASSETS_DIR

__all__ = [
    "ASSETS_DIR",
    "GARMENTS_DIR",
    "AVATAR_ASSETS_DIR",
    "PUBLIC_AVATAR_DIR",
    "STORAGE_BACKEND",
    "write_bytes",
    "read_bytes",
    "delete_path",
    "path_exists",
    "list_dir",
    "get_size",
]