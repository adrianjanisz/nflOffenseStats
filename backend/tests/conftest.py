import os
import tempfile

# Isolate tests from the real database and never refresh (download) on startup.
# (Must run before any `app` import, since config reads these at import time.)
os.environ["NFL_DATA_DIR"] = tempfile.mkdtemp(prefix="nfl_test_")
os.environ["NFL_STARTUP_REFRESH"] = "0"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from tests import factories  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def seeded_db():
    factories.seed()


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c
