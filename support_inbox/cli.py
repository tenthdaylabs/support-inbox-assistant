"""Command line: support-inbox demo | init | serve | doctor | eval.

    support-inbox demo                 run on the invented sample shop, no setup
    support-inbox init my-shop         make a workspace folder for your own shop
    support-inbox serve my-shop        run on your workspace
    support-inbox doctor my-shop       check the workspace files, keys and mailbox settings
    support-inbox eval                 measure an engine on the 36 sample emails
"""
from __future__ import annotations

import argparse
import os
import re
import sys
import threading
import webbrowser
from pathlib import Path

from support_inbox import __version__
from support_inbox.config import DEFAULTS


def _serve(host: str, port: int, open_browser: bool):
    import uvicorn
    url = f"http://{'127.0.0.1' if host in ('0.0.0.0', '::') else host}:{port}"
    print(f"Support inbox assistant {__version__}: open {url}  (Ctrl+C to stop)")
    if open_browser:
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    uvicorn.run("support_inbox.main:create_app", factory=True, host=host, port=port, log_level="warning")


def workspace_settings_text() -> str:
    """The workspace settings file: the built-in settings with the shop block pointed at the workspace files."""
    s = (DEFAULTS / "settings.yaml").read_text(encoding="utf-8")
    s = s.replace("# Support inbox assistant settings (built-in demo: the invented sample shop).\n"
                  "# `support-inbox init` writes a commented copy of this file into your own workspace folder.\n",
                  "# Support inbox assistant settings for this workspace.\n"
                  "# Relative paths are read from this folder. Keys and passwords do NOT go in this file: use .env.\n")
    shop_block = re.search(r"shop:\n(?:  .*\n)+", s).group(0)
    new = ("shop:\n"
           "  policy_file: policy.yaml\n"
           "  orders_file: orders.csv                     # one row per order line; see the column list below\n"
           "  products_file: products.csv\n"
           "  order_prefix: EX-                           # your order numbers, for example EX-1001 or #1001 (use \"#\")\n"
           "  # Map your export's column names to the ones the assistant expects (only the ones that differ):\n"
           "  orders_columns:\n"
           "    # order_id: Name\n"
           "    # customer_email: Email\n"
           "    # product: Lineitem name\n"
           "    # quantity: Lineitem quantity\n"
           "    # unit_price: Lineitem price\n"
           "  # Columns: " + ", ".join(__import__("support_inbox.shop", fromlist=["ORDER_COLUMNS"]).ORDER_COLUMNS) + "\n"
           "\n# Inbox database, outbox files and saved model responses\ndata_dir: data\n")
    return s.replace(shop_block, new)


def cmd_init(a) -> int:
    ws = Path(a.folder).expanduser().resolve()
    ws.mkdir(parents=True, exist_ok=True)
    files = {"settings.yaml": workspace_settings_text(),
             "policy.yaml": (DEFAULTS / "policy_template.yaml").read_text(encoding="utf-8"),
             "orders.csv": (DEFAULTS / "orders_template.csv").read_text(encoding="utf-8"),
             "products.csv": (DEFAULTS / "products_template.csv").read_text(encoding="utf-8"),
             ".env.example": (DEFAULTS / "env_template").read_text(encoding="utf-8")}
    for name, text in files.items():
        p = ws / name
        if p.exists() and not a.force:
            print(f"  kept     {p} (already there)")
            continue
        p.write_text(text, encoding="utf-8")
        print(f"  created  {p}")
    (ws / "data").mkdir(exist_ok=True)
    print(f"\nNext:\n  1. Edit policy.yaml, and replace orders.csv and products.csv with your own data (keep the headers,\n"
          f"     or map your column names in settings.yaml).\n  2. Optional: copy .env.example to .env and add a model key or "
          f"mailbox details.\n  3. Run: support-inbox serve \"{ws}\"")
    return 0


def _use_workspace(folder: str | None) -> Path | None:
    if not folder:
        return None
    ws = Path(folder).expanduser().resolve()
    if not (ws / "settings.yaml").exists():
        print(f"No settings.yaml in {ws}. Make one with: support-inbox init \"{ws}\"")
        raise SystemExit(2)
    os.environ["SIA_WORKSPACE"] = str(ws)
    return ws


def cmd_serve(a) -> int:
    _use_workspace(a.folder)
    _serve(a.host, a.port, not a.no_browser)
    return 0


def cmd_demo(a) -> int:
    os.environ.pop("SIA_WORKSPACE", None)
    os.environ.pop("SIA_CONFIG", None)
    _serve(a.host, a.port, not a.no_browser)
    return 0


def cmd_doctor(a) -> int:
    _use_workspace(a.folder)
    from support_inbox import mailbox
    from support_inbox.config import config_path, data_dir, load_config, secret
    from support_inbox.engines.base import resolve_engine_name
    from support_inbox.shop import make_shop
    ok = True
    cfg = load_config()
    print(f"Settings:  {config_path()}" + ("  (built-in demo)" if cfg.get("_demo") else ""))
    try:
        shop = make_shop(cfg)
        print(f"Shop:      {shop.name}: {len(shop.orders)} orders, {len(shop.products)} products")
        for need in ("returns", "delivery", "shop"):
            if need not in shop.policy:
                print(f"  PROBLEM: policy.yaml has no '{need}' section")
                ok = False
        bad = [o["id"] for o in shop.orders.values() if not o.get("email")]
        if bad:
            print(f"  PROBLEM: {len(bad)} orders have no customer email (first: {bad[0]})")
            ok = False
    except Exception as exc:
        print(f"  PROBLEM reading the shop files: {exc}")
        ok = False
    print(f"Data:      {data_dir(cfg)}")
    engine = resolve_engine_name(None, cfg)
    print(f"Engine:    {engine}" + ("" if engine != "offline" else "  (no model key found: nothing leaves this machine)"))
    m = mailbox.settings(cfg)
    if m["enabled"]:
        have = {k: bool(secret(m[k])) for k in ("host_env", "user_env", "password_env")}
        print(f"Mailbox:   on, folder {m['folder']}, {'read only' if not m['mark_as_read'] else 'marks mail as read'}, "
              f"drafts {'on' if m['save_drafts'] else 'off'}; credentials set: "
              + ", ".join(f"{m[k]}={'yes' if v else 'NO'}" for k, v in have.items()))
        ok = ok and all(have.values())
    else:
        print("Mailbox:   off (add emails as files, or turn it on in settings.yaml)")
    print("All good." if ok else "Fix the problems above.")
    return 0 if ok else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="support-inbox", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version=__version__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def web(p):
        p.add_argument("--host", default="127.0.0.1")
        p.add_argument("--port", type=int, default=int(os.environ.get("PORT", 8000)))
        p.add_argument("--no-browser", action="store_true")

    p = sub.add_parser("demo", help="run on the invented sample shop")
    web(p)
    p.set_defaults(fn=cmd_demo)
    p = sub.add_parser("init", help="make a workspace folder for your own shop")
    p.add_argument("folder", nargs="?", default="support-inbox-workspace")
    p.add_argument("--force", action="store_true", help="overwrite files that are already there")
    p.set_defaults(fn=cmd_init)
    p = sub.add_parser("serve", help="run on a workspace folder")
    p.add_argument("folder", nargs="?", default=os.environ.get("SIA_WORKSPACE"))
    web(p)
    p.set_defaults(fn=cmd_serve)
    p = sub.add_parser("doctor", help="check a workspace")
    p.add_argument("folder", nargs="?", default=os.environ.get("SIA_WORKSPACE"))
    p.set_defaults(fn=cmd_doctor)
    p = sub.add_parser("eval", help="measure an engine on the sample emails")
    p.add_argument("--engine", default="offline", help="offline, combined or model")
    p.add_argument("--out", default="reports")
    p.set_defaults(fn=lambda a: __import__("support_inbox.evaluate", fromlist=["cli"]).cli(a.engine, a.out))
    a = ap.parse_args(argv)
    return a.fn(a) or 0


if __name__ == "__main__":
    sys.exit(main())
