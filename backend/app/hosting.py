"""Single-origin hosting with a server-side gate for one trusted group."""
import base64
import binascii
import os
import secrets
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse
from starlette.staticfiles import StaticFiles


class AccessGate:
    def __init__(self, app, username: str, password: str):
        self.app = app
        self.username = username.encode("utf-8")
        self.password = password.encode("utf-8")

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = dict(scope.get("headers", []))
        health = scope["path"] == "/healthz" and scope["method"] in ("GET", "HEAD")
        authenticated = False
        authorization = headers.get(b"authorization", b"")
        if len(authorization) <= 2048:
            try:
                scheme, encoded = authorization.split(b" ", 1)
                if scheme.lower() == b"basic":
                    user, password = base64.b64decode(encoded, validate=True).split(b":", 1)
                    user_ok = secrets.compare_digest(user, self.username)
                    password_ok = secrets.compare_digest(password, self.password)
                    authenticated = user_ok and password_ok
            except (ValueError, binascii.Error):
                pass

        async def secured_send(message):
            if message["type"] == "http.response.start":
                response_headers = list(message.get("headers", []))
                response_headers = [(k, v) for k, v in response_headers if k.lower() != b"cache-control"]
                response_headers.extend([
                    (b"cache-control", b"no-store"),
                    (b"x-content-type-options", b"nosniff"),
                    (b"x-frame-options", b"DENY"),
                    (b"referrer-policy", b"same-origin"),
                ])
                message = {**message, "headers": response_headers}
            await send(message)

        if not health and not authenticated:
            response = JSONResponse(
                {"detail": "Sign in to TonneTrace."}, status_code=401,
                headers={"WWW-Authenticate": 'Basic realm="TonneTrace", charset="UTF-8"'},
            )
            await response(scope, receive, secured_send)
            return
        # Browsers attach Origin to cross-site form posts, including with cached
        # Basic credentials. Reject them before uploads, training or AI calls.
        if not health and scope["method"] not in ("GET", "HEAD", "OPTIONS"):
            origin = headers.get(b"origin")
            if origin is not None:
                try:
                    parsed = urlsplit(origin.decode("ascii"))
                    same_origin = (
                        parsed.scheme in ("https", "http")
                        and parsed.netloc.lower() == headers.get(b"host", b"").decode("ascii").lower()
                        and not parsed.username and not parsed.password
                    )
                except (ValueError, UnicodeError):
                    same_origin = False
                if not same_origin:
                    await JSONResponse({"detail": "Cross-site requests are not allowed."}, status_code=403)(
                        scope, receive, secured_send)
                    return
        await self.app(scope, receive, secured_send)


class FrontendFiles(StaticFiles):
    async def get_response(self, path, scope):
        if path == "api" or path.startswith("api/"):
            raise HTTPException(status_code=404)
        try:
            return await super().get_response(path, scope)
        except HTTPException as exc:
            if exc.status_code != 404 or "." in Path(path).name:
                raise
            return await super().get_response("index.html", scope)


def create_deployment_app(api=None, static_dir=None):
    username = os.environ.get("TONNETRACE_AUTH_USER", "owner").strip()
    password = os.environ.get("TONNETRACE_AUTH_PASSWORD", "")
    if not username or ":" in username or len(password) < 16:
        raise RuntimeError("Deployment requires an auth username and a password of at least 16 characters.")
    directory = Path(static_dir or os.environ.get(
        "TONNETRACE_STATIC_DIR", str(Path(__file__).resolve().parents[2] / "frontend" / "dist")))
    if not (directory / "index.html").is_file():
        raise RuntimeError("Build the frontend before starting the deployment entry point.")
    if api is None:
        from .main import app as api

    @api.get("/healthz", include_in_schema=False)
    def health():
        return {"status": "ok"}

    api.mount("/", FrontendFiles(directory=str(directory), html=True), name="frontend")
    return AccessGate(api, username, password)
