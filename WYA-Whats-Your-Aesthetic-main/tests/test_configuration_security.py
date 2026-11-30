from pathlib import Path


def test_frontend_build_does_not_inline_gemini_api_key():
    config = (Path(__file__).resolve().parents[1] / "vite.config.ts").read_text(encoding="utf-8")
    assert "GEMINI_API_KEY" not in config
    assert "process.env.API_KEY" not in config


def test_api_responses_carry_security_headers(client):
    response = client.post(
        "/api/auth/login",
        json={"email": "missing@example.test", "password": "WrongPassword1!"},
    )
    assert response.status_code == 401
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["Referrer-Policy"] == "no-referrer"
    assert "frame-ancestors 'none'" in response.headers["Content-Security-Policy"]
