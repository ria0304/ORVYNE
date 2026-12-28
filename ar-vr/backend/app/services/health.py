from __future__ import annotations

from typing import Any


def health_response_ok(response, allowed_statuses: set[str]) -> bool:
    if response.status_code < 200 or response.status_code >= 300:
        return False
    try:
        body = response.json()
    except ValueError:
        return False
    if not isinstance(body, dict):
        return False
    status = body.get("status")
    return isinstance(status, str) and status.strip().lower() in allowed_statuses


def parse_service_contract(body: Any) -> dict[str, Any]:
    """Best-effort contract metadata from a service health payload."""
    if not isinstance(body, dict):
        return {"ok": False, "error": "health payload is not a JSON object"}
    service = body.get("service") or body.get("name")
    version = body.get("version") or body.get("api_version") or body.get("contract_version")
    status = body.get("status")
    return {
        "ok": isinstance(status, str),
        "service": str(service) if service is not None else None,
        "status": str(status).lower() if isinstance(status, str) else None,
        "version": str(version) if version is not None else None,
    }


def compatibility_issues(expected: dict[str, Any], actual: dict[str, Any]) -> list[str]:
    issues: list[str] = []
    if not actual.get("ok"):
        issues.append("health payload missing status/object")
        return issues
    expected_status = str(expected.get("status") or "").lower()
    actual_status = str(actual.get("status") or "").lower()
    if expected_status and actual_status and actual_status != expected_status:
        issues.append(f"status mismatch: expected {expected_status}, got {actual_status}")
    expected_service = expected.get("service")
    actual_service = actual.get("service")
    if expected_service and actual_service and str(expected_service) != str(actual_service):
        issues.append(f"service mismatch: expected {expected_service}, got {actual_service}")
    expected_version = expected.get("version")
    actual_version = actual.get("version")
    if expected_version and actual_version and str(expected_version) != str(actual_version):
        issues.append(f"version mismatch: expected {expected_version}, got {actual_version}")
    return issues
