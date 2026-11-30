from pathlib import Path


def test_frontend_build_does_not_inline_gemini_api_key():
    config = (Path(__file__).resolve().parents[1] / "vite.config.ts").read_text(encoding="utf-8")
    assert "GEMINI_API_KEY" not in config
    assert "process.env.API_KEY" not in config
