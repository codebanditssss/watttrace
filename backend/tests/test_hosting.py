import base64

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.hosting import create_deployment_app

PASSWORD = "test-password-not-a-real-secret"


@pytest.fixture
def hosted(tmp_path, monkeypatch):
    monkeypatch.setenv("TONNETRACE_AUTH_USER", "owner")
    monkeypatch.setenv("TONNETRACE_AUTH_PASSWORD", PASSWORD)
    (tmp_path / "index.html").write_text("<html>TonneTrace frontend</html>")
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "app.js").write_text("console.log('app')")
    api = FastAPI()

    @api.get("/api/private")
    def private():
        return {"private": True}

    @api.post("/api/write")
    def write():
        return {"ok": True}

    return TestClient(create_deployment_app(api=api, static_dir=tmp_path))


@pytest.mark.parametrize("path", ["/", "/report", "/profile", "/assets/app.js", "/api/private",
                                 "/docs", "/openapi.json", "/api/missing"])
def test_anonymous_access_is_denied(hosted, path):
    response = hosted.get(path)
    assert response.status_code == 401
    assert response.headers["www-authenticate"].startswith("Basic ")
    assert response.headers["cache-control"] == "no-store"
    assert "private" not in response.text and "frontend" not in response.text


@pytest.mark.parametrize("header", ["", "Bearer something", "Basic %%%", "Basic bm9jb2xvbg==",
                                  "Basic " + "A" * 3000,
                                  "Basic " + base64.b64encode(b"owner:incorrect").decode()])
def test_malformed_and_wrong_credentials_fail(hosted, header):
    assert hosted.get("/api/private", headers={"Authorization": header}).status_code == 401


def test_authenticated_routes_assets_and_api(hosted):
    auth = ("owner", PASSWORD)
    for path in ["/", "/plant", "/waste", "/fix", "/report", "/passport", "/profile"]:
        response = hosted.get(path, auth=auth)
        assert response.status_code == 200 and "TonneTrace frontend" in response.text
    assert hosted.get("/assets/app.js", auth=auth).status_code == 200
    assert hosted.get("/api/private", auth=auth).json() == {"private": True}
    for path in ["/api/missing", "/assets/missing.js"]:
        assert hosted.get(path, auth=auth).status_code == 404
    assert hosted.get("/openapi.json", auth=auth).status_code == 200


def test_health_is_the_only_public_route(hosted):
    assert hosted.get("/healthz").json() == {"status": "ok"}
    assert hosted.post("/healthz").status_code == 401
    assert hosted.get("/api/health").status_code == 401


def test_cross_site_writes_rejected(hosted):
    auth = ("owner", PASSWORD)
    assert hosted.post("/api/write", auth=auth).status_code == 200
    assert hosted.post("/api/write", auth=auth, headers={"Origin": "http://testserver"}).status_code == 200
    for origin in ["https://attacker.example", "null", "http://testserver.attacker.example",
                   "http://attacker@testserver"]:
        assert hosted.post("/api/write", auth=auth, headers={"Origin": origin}).status_code == 403


@pytest.mark.parametrize("password", ["", "short"])
def test_missing_or_weak_secret_fails_closed(tmp_path, monkeypatch, password):
    monkeypatch.setenv("TONNETRACE_AUTH_PASSWORD", password)
    with pytest.raises(RuntimeError, match="password"):
        create_deployment_app(api=FastAPI(), static_dir=tmp_path)


def test_missing_build_fails_closed(tmp_path, monkeypatch):
    monkeypatch.setenv("TONNETRACE_AUTH_PASSWORD", PASSWORD)
    with pytest.raises(RuntimeError, match="Build"):
        create_deployment_app(api=FastAPI(), static_dir=tmp_path)
