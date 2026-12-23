"""The bundled frontend reuses its connections to this API."""
import re

import uvicorn
from fastapi import FastAPI
from fastapi.responses import PlainTextResponse
from fastapi.testclient import TestClient

from app.middleware.keep_alive import KeepAliveHintMiddleware


def test_clients_let_go_of_an_idle_connection_before_the_server_does():
    """Reusing one in the instant it is closed fails, and the page shows a 500."""
    from app.main import app

    header = TestClient(app).get("/healthz").headers["keep-alive"]

    promised = int(re.fullmatch(r"timeout=(\d+)", header).group(1))
    # At least a second apart: both ends measure from a slightly different moment.
    assert 1 <= promised <= uvicorn.Config(app).timeout_keep_alive - 1


def test_a_response_that_ends_its_connection_is_left_alone():
    """Promising to keep a connection that is about to close would mislead."""
    app = FastAPI()

    @app.get("/last")
    def last():
        return PlainTextResponse("bye", headers={"Connection": "close"})

    app.add_middleware(KeepAliveHintMiddleware)

    assert "keep-alive" not in TestClient(app).get("/last").headers
