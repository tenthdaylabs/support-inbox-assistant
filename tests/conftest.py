import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pytest  # noqa: E402

from app import emails  # noqa: E402
from app.config import load_config, shop_paths  # noqa: E402
from app.shop import Shop  # noqa: E402


@pytest.fixture(scope="session")
def cfg():
    return load_config()


@pytest.fixture(scope="session")
def shop(cfg):
    return Shop(*shop_paths(cfg))


@pytest.fixture
def sample():
    def load(sid):
        for ext in ("eml", "json"):
            p = ROOT / "samples" / "emails" / f"{sid}.{ext}"
            if p.exists():
                return emails.load(p)
        raise FileNotFoundError(sid)
    return load
