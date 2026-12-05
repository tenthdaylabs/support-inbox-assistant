"""Find and load the settings file, the shop files and the optional .env file. Keys are never logged.

Where the settings come from, first match wins:
  1. the SIA_CONFIG environment variable (a settings.yaml path)
  2. settings.yaml in the workspace folder (SIA_WORKSPACE, or the folder given to `support-inbox serve`)
  3. the built-in demo settings, which use the invented sample shop

Relative paths in a settings file are read from the folder that holds that settings file.
"""
from __future__ import annotations

import os
from pathlib import Path

import yaml

PKG = Path(__file__).resolve().parent
ROOT = PKG.parent                      # the repository folder when run from source
DEFAULTS = PKG / "defaults"
SAMPLES = PKG / "samples"


def workspace() -> Path | None:
    w = os.environ.get("SIA_WORKSPACE")
    return Path(w).expanduser().resolve() if w else None


def config_path() -> Path:
    if os.environ.get("SIA_CONFIG"):
        return Path(os.environ["SIA_CONFIG"]).expanduser().resolve()
    w = workspace()
    if w and (w / "settings.yaml").exists():
        return w / "settings.yaml"
    return DEFAULTS / "settings.yaml"


def load_config(path: Path | None = None) -> dict:
    p = Path(path) if path else config_path()
    with open(p, encoding="utf-8") as f:
        cfg = yaml.safe_load(f) or {}
    cfg["_base"] = str(p.parent)
    cfg["_demo"] = p.parent == DEFAULTS
    return cfg


def resolve(cfg: dict, rel: str | None) -> Path | None:
    if not rel:
        return None
    p = Path(rel).expanduser()
    return p if p.is_absolute() else (Path(cfg.get("_base", DEFAULTS)) / p).resolve()


def shop_paths(cfg: dict) -> tuple[Path, Path]:
    s = cfg.get("shop", {})
    return resolve(cfg, s.get("policy_file")), resolve(cfg, s.get("orders_file"))


def data_dir(cfg: dict | None = None) -> Path:
    if os.environ.get("SIA_DATA"):
        d = Path(os.environ["SIA_DATA"]).expanduser()
    elif cfg and cfg.get("data_dir"):
        d = resolve(cfg, cfg["data_dir"])
    else:
        d = Path.home() / ".support-inbox" / "demo-data"
    d.mkdir(parents=True, exist_ok=True)
    return d


def clean_secret(v: str | None) -> str:
    """Strip spaces, Windows line endings and quotes that sneak into keys copied from files."""
    return (v or "").replace("\r", "").replace("\n", "").strip().strip('"').strip("'").strip()


def load_dotenv(path: Path | None = None) -> None:
    """Read KEY=value lines from .env into the environment, without overriding what is set.
    Looks in the workspace folder, then the current folder, then the repository folder."""
    cands = [path] if path else [p for p in ((workspace() or Path("/nonexistent")) / ".env", Path.cwd() / ".env",
                                             ROOT / ".env")]
    for p in cands:
        if not p or not p.exists():
            continue
        for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip().lstrip("﻿")
            if line.startswith("export "):
                line = line[7:]
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), clean_secret(v))
        return


def secret(name: str) -> str:
    """A credential from the environment (or .env), else from the system keyring if it is installed."""
    load_dotenv()
    v = clean_secret(os.environ.get(name))
    if v:
        return v
    try:
        import keyring  # optional
        return clean_secret(keyring.get_password("support-inbox", name))
    except Exception:
        return ""
