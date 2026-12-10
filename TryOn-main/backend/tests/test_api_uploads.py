def test_upload_requires_auth(client, sample_png_bytes):
    resp = client.post(
        "/api/uploads/garment",
        files={"file": ("garment.png", sample_png_bytes, "image/png")},
    )
    assert resp.status_code == 401


def test_upload_rejects_unsupported_content_type(client, user_headers, sample_png_bytes):
    resp = client.post(
        "/api/uploads/garment",
        files={"file": ("garment.txt", sample_png_bytes, "text/plain")},
        headers=user_headers,
    )
    assert resp.status_code == 400


def test_upload_with_background_removal_skipped_returns_original_dims(client, user_headers, sample_png_bytes):
    resp = client.post(
        "/api/uploads/garment?skip_background_removal=true",
        files={"file": ("garment.png", sample_png_bytes, "image/png")},
        headers=user_headers,
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["width"] == 64
    assert body["height"] == 64
    assert body["cutoutUrl"] is None  # skipped
    assert body["suggestedCategory"] in {
        "top", "bottom", "dress", "jacket", "shoes", "bag", "jewellery", "accessories",
    }


def test_upload_full_pipeline_produces_cutout_and_category(client, user_headers, sample_png_bytes):
    """End-to-end: real rembg background removal + real classification
    heuristic + real color detection, against an already-downloaded local
    rembg model (no network calls happen mid-test)."""
    resp = client.post(
        "/api/uploads/garment",
        files={"file": ("garment.png", sample_png_bytes, "image/png")},
        headers=user_headers,
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["cutoutUrl"] is not None
    assert body["cutoutUrl"].startswith("/static/cutouts/")
    assert body["url"].startswith("/static/uploads/")
    assert body["suggestedCategory"] is not None
    assert 0 <= body["suggestionConfidence"] <= 1
    # The garment must actually be fitted onto the mannequin canvas.
    assert body["warpedUrl"] is not None
    assert body["warpedUrl"].startswith("/static/warped/")


def test_upload_over_size_limit_is_rejected(client, user_headers):
    huge = b"\x00" * (5 * 1024 * 1024 + 1)
    resp = client.post(
        "/api/uploads/garment",
        files={"file": ("garment.png", huge, "image/png")},
        headers=user_headers,
    )
    assert resp.status_code == 400


def test_upload_rejects_mismatched_image_bytes_without_writing(client, user_headers):
    from config import UPLOADS_DIR

    before = set(UPLOADS_DIR.iterdir())
    resp = client.post(
        "/api/uploads/garment?skip_background_removal=true",
        files={"file": ("garment.png", b"not an image", "image/png")},
        headers=user_headers,
    )
    assert resp.status_code == 400
    assert set(UPLOADS_DIR.iterdir()) == before


def test_upload_rejects_images_over_dimension_limit(client, user_headers, sample_png_bytes, monkeypatch):
    import routers.uploads as uploads

    monkeypatch.setattr(uploads, "MAX_IMAGE_DIMENSION", 32)
    resp = client.post(
        "/api/uploads/garment?skip_background_removal=true",
        files={"file": ("garment.png", sample_png_bytes, "image/png")},
        headers=user_headers,
    )
    assert resp.status_code == 400


def test_static_root_storage_files_are_not_served(client):
    from config import STORAGE_DIR

    secret = STORAGE_DIR / "secret-test.txt"
    secret.write_text("not public")
    try:
        assert client.get("/static/secret-test.txt").status_code == 404
    finally:
        secret.unlink(missing_ok=True)


def test_tryon_rejects_external_garment_url(client, user_headers):
    resp = client.post(
        "/api/tryon",
        json={"garmentImageUrl": "https://example.test/static/uploads/garment.png"},
        headers=user_headers,
    )
    assert resp.status_code == 400


def test_tryon_rejects_traversal_garment_url(client, user_headers):
    resp = client.post(
        "/api/tryon",
        json={"garmentImageUrl": "/static/uploads/../../tryon.db"},
        headers=user_headers,
    )
    assert resp.status_code == 400


def test_tryon_rejects_blank_garment_url(client, user_headers):
    resp = client.post(
        "/api/tryon",
        json={"garmentImageUrl": ""},
        headers=user_headers,
    )
    assert resp.status_code == 422 or resp.status_code == 400


def test_tryon_accepts_same_origin_absolute_garment_url(client, user_headers):
    """Absolute URLs from our own origin are resolved (missing file -> 404, not 400)."""
    resp = client.post(
        "/api/tryon",
        json={"garmentImageUrl": "http://testserver/static/uploads/does-not-exist.png"},
        headers=user_headers,
    )
    assert resp.status_code == 404
