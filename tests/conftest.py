import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pytest  # noqa: E402

from support_inbox import emails  # noqa: E402
from support_inbox.config import SAMPLES, load_config  # noqa: E402
from support_inbox.shop import make_shop  # noqa: E402


@pytest.fixture(scope="session")
def cfg():
    return load_config()


@pytest.fixture(scope="session")
def shop(cfg):
    return make_shop(cfg)


@pytest.fixture
def sample():
    def load(sid):
        for ext in ("eml", "json"):
            p = SAMPLES / "emails" / f"{sid}.{ext}"
            if p.exists():
                return emails.load(p)
        raise FileNotFoundError(sid)
    return load
