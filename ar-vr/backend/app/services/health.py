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
