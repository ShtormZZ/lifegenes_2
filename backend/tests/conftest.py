import os
from contextlib import contextmanager

from fastapi.testclient import TestClient

from lifegenes.api import app

ADMIN_PASSWORD = "test-password"


@contextmanager
def admin_client():
    """The app with a running engine and hub, and a client signed in as admin."""
    old = os.environ.get("LIFEGENES_ADMIN_PASSWORD")
    os.environ["LIFEGENES_ADMIN_PASSWORD"] = ADMIN_PASSWORD
    try:
        with TestClient(app) as c:  # runs the lifespan: starts the engine and the hub
            assert c.app.state.engine.wait_ready(timeout=300), c.app.state.engine.error
            assert c.post("/api/login", json={"password": ADMIN_PASSWORD}).status_code == 200
            yield c
    finally:
        if old is None:
            os.environ.pop("LIFEGENES_ADMIN_PASSWORD", None)
        else:
            os.environ["LIFEGENES_ADMIN_PASSWORD"] = old
