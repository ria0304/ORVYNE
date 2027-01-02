import os
import subprocess
import sys
from pathlib import Path


def test_frontend_build_does_not_inline_gemini_api_key():
    config = (Path(__file__).resolve().parents[1] / "vite.config.ts").read_text(encoding="utf-8")
    assert "GEMINI_API_KEY" not in config
    assert "process.env.API_KEY" not in config


def test_dotenv_is_loaded_before_routers_are_imported(tmp_path):
    root = Path(__file__).resolve().parents[1]
    luna_server = root.parent / "luna-stylist-main" / "server"
    (tmp_path / ".env").write_text(
        "JWT_SECRET=test-jwt-secret\nTRUSTED_PROXY_IPS=203.0.113.9\n",
        encoding="utf-8",
    )
    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join((str(root), str(luna_server)))
    env["DB_PATH"] = str(tmp_path / "wya.db")
    env["RATE_LIMIT_ENABLED"] = "false"
    env.pop("TRUSTED_PROXY_IPS", None)
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import main, rate_limiter; print(sorted(rate_limiter._TRUSTED_PROXIES))",
        ],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "203.0.113.9" in result.stdout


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
