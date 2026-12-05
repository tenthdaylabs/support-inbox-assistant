"""Record the demo clips with Playwright at a 1000 x 1400 viewport.

    python scripts/record_demo.py --out recordings

Starts its own server on an empty data folder, drives the app at a human pace with a
visible pointer (demo mode), and writes for each clip an h264 mp4 at 30 fps plus PNG
stills, and facts.json with the measured numbers behind each clip.

Needs: pip install -r requirements-dev.txt, python -m playwright install chromium, ffmpeg.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from support_inbox.evaluate import load_truths  # noqa: E402

W, H, FPS = 1000, 1400, 30


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def start_server(port: int, data: Path) -> subprocess.Popen:
    env = {**os.environ, "SIA_DATA": str(data)}
    env.pop("SIA_WORKSPACE", None)
    env.pop("SIA_CONFIG", None)
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "--factory", "support_inbox.main:create_app", "--port", str(port)],
                            cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(80):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/api/info", timeout=1)
            return proc
        except Exception:
            time.sleep(0.25)
    proc.kill()
    raise SystemExit("Server did not start.")


def get_json_post(url: str, data: dict):
    req = urllib.request.Request(url, data=json.dumps(data).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def get_json(url: str):
    with urllib.request.urlopen(url, timeout=30) as r:
        return json.loads(r.read())


class Recorder:
    """Collects CDP screencast frames and writes a constant 30 fps h264 file."""

    def __init__(self, page, cdp):
        self.page, self.cdp, self.frames = page, cdp, []
        cdp.on("Page.screencastFrame", self._on)

    def _on(self, ev):
        self.frames.append((ev["metadata"]["timestamp"], ev["data"]))
        asyncio.ensure_future(self.cdp.send("Page.screencastFrameAck", {"sessionId": ev["sessionId"]}))

    async def start(self):
        self.frames = []
        self.t0 = time.time()
        await self.cdp.send("Page.startScreencast", {"format": "jpeg", "quality": 92, "maxWidth": W, "maxHeight": H,
                                                     "everyNthFrame": 1})

    async def stop(self, out: Path):
        await self.page.wait_for_timeout(300)
        await self.cdp.send("Page.stopScreencast")
        self.t1 = time.time()
        import base64
        frames = sorted(self.frames)
        if not frames:
            raise SystemExit("No frames captured.")
        ff = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "image2pipe", "-framerate", str(FPS), "-c:v", "mjpeg",
                               "-i", "-", "-vf", f"scale={W}:{H}:flags=lanczos,format=yuv420p", "-c:v", "libx264",
                               "-preset", "medium", "-crf", "18", "-r", str(FPS), "-movflags", "+faststart", str(out)],
                              stdin=subprocess.PIPE)
        start, end = self.t0, self.t1
        n = int((end - start) * FPS)
        k = 0
        cur = base64.b64decode(frames[0][1])
        for i in range(n):
            t = start + i / FPS
            while k + 1 < len(frames) and frames[k + 1][0] <= t:
                k += 1
                cur = None
            if cur is None:
                cur = base64.b64decode(frames[k][1])
            ff.stdin.write(cur)
        ff.stdin.close()
        if ff.wait() != 0:
            raise SystemExit("ffmpeg failed")
        return round(n / FPS, 1)


class Human:
    def __init__(self, page):
        self.p = page
        self.x, self.y = W / 2, H / 2

    async def wait(self, ms):
        await self.p.wait_for_timeout(ms)

    async def move(self, x, y, ms=600):
        steps = max(8, int(ms / 16))
        await self.p.mouse.move(x, y, steps=steps)
        self.x, self.y = x, y

    async def to(self, sel, ms=600):
        loc = self.p.locator(sel).first
        await loc.scroll_into_view_if_needed()
        box = await loc.bounding_box()
        x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
        await self.move(x, y, ms)
        return loc

    async def click(self, sel, ms=600, after=350):
        await self.to(sel, ms)
        await self.wait(120)
        await self.p.mouse.down()
        await self.wait(90)
        await self.p.mouse.up()
        await self.wait(after)

    async def type(self, sel, text, delay=55, clear=True):
        await self.click(sel, after=150)
        if clear:
            await self.p.keyboard.press("Control+A")
            await self.p.keyboard.press("Backspace")
        await self.p.keyboard.type(text, delay=delay)
        await self.wait(250)

    async def scroll(self, dy, ms=900):
        steps = max(6, int(ms / 30))
        for _ in range(steps):
            await self.p.mouse.wheel(0, dy / steps)
            await self.p.wait_for_timeout(30)



EDIT_OLD = "A person from our team will read your message carefully and reply to you personally."
FIRST_TRY = "We will refund the full Rs 2,650 today."
EDIT_NEW = ("I have read your message myself, and I am sorry nobody answered your earlier emails. Please reply with two "
            "photos of the peeling finish. Our team lead will look at them and call you before 6 pm on Monday.")


def label(res: dict) -> dict:
    """Engine, model, prompt version and replay note behind a result."""
    u = res.get("usage") or {}
    return {"engine": res.get("engine"), "model": u.get("model"), "prompt_version": u.get("prompt_version"),
            "replay": res.get("replay")}


def open_checks(ck: dict) -> list[str]:
    return [f"{c['label']}: {c['message']}" for c in ck["checks"] if c["status"] in ("warn", "fail")]


async def run(out: Path, base: str, engine: str, only: str = "all", suffix: str = ""):
    from playwright.async_api import async_playwright

    truths = {t["id"]: t for t in load_truths()}
    facts = {"recorded_at": datetime.now().isoformat(timespec="seconds"), "engine_selected": engine,
             "model_cache": os.environ.get("SIA_MODEL_CACHE", "off"), "viewport": [W, H],
             "fps": FPS, "data": "invented sample emails, orders and policy only (Tamarind Lane Home is not a real shop)",
             "sent": "nothing: approved replies only go to data/outbox/", "clips": {}}
    stills = out / "stills"
    stills.mkdir(parents=True, exist_ok=True)

    async with async_playwright() as pw:
        browser = await pw.chromium.launch()
        ctx = await browser.new_context(viewport={"width": W, "height": H}, device_scale_factor=1)
        page = await ctx.new_page()
        cdp = await ctx.new_cdp_session(page)
        rec = Recorder(page, cdp)
        hu = Human(page)
        await page.goto(f"{base}/?demo=1#/")
        await page.evaluate(f"localStorage.setItem('sia_engine', '{engine}'); localStorage.removeItem('sia_who')")
        await page.reload()
        await page.wait_for_selector("#addsample")
        await page.evaluate("document.fonts.ready")

        async def still(name):
            await page.screenshot(path=str(stills / f"{name}.png"))

        def cur_id():
            return int(page.url.split("#/email/")[1].split("?")[0])

        clean = "e01"
        dur1 = dur2 = None
        if only == "batch":
            await page.goto(f"{base}/?demo=1#/batch")
        # ---------------------------------------------------------- clip 1: clean email
        if only == "all":
            await hu.move(500, 300, 10)
            await rec.start()
            await hu.wait(900)
            await hu.type("#who", "Pradeep", delay=90)
            await hu.wait(400)
            await hu.to("#sample")
            await page.select_option("#sample", clean)
            await hu.wait(800)
            await hu.click("#addsample", after=150)
            await page.wait_for_selector("#side .reading", timeout=10000)
            await still("01a_reading")
            await page.wait_for_selector("#checks .checksum", timeout=60000)
            await hu.move(300, 340, 700)
            await hu.wait(1600)
            await hu.move(720, 190, 700)
            await hu.wait(1400)
            await still("01b_drafted_checks_pass")
            await hu.move(720, 700, 700)
            await hu.wait(2200)
            await hu.click("#approve", ms=800, after=300)
            if await page.locator("#ackyes").count():
                await hu.wait(1500)
                await hu.click("#ackyes", after=300)
            await page.wait_for_selector("#done", timeout=10000)
            await hu.move(700, 260, 600)
            await hu.wait(2000)
            await still("01c_approved")
            await hu.click("#done a", ms=700, after=300)
            await page.wait_for_selector(".obitem", timeout=10000)
            await hu.move(560, 520, 700)
            await hu.wait(2600)
            await still("01d_outbox")
            dur1 = await rec.stop(out / "01_clean_email.mp4")
            ob = get_json(f"{base}/api/outbox")
            eid = ob["replies"][-1]["email_id"]
            d = get_json(f"{base}/api/emails/{eid}")
            res = d["result"]
            t = truths[clean]
            facts["clips"]["01_clean_email"] = {
                "file": "01_clean_email.mp4", "seconds": dur1, "sample": clean, "note": t["note"],
                **label(res), "processing_seconds": res["seconds"],
                "category": res["category"], "category_truth": t["category"], "urgency": res["urgency"],
                "urgency_truth": t["urgency"], "details": res["details"], "details_truth": t["details"],
                "order_used": res["order_id"], "checks_passed": [c["label"] for c in d["checks"]["checks"] if c["status"] == "pass"],
                "checks_open": open_checks(d["checks"]), "approved_by": d["decided_by"],
                "reply_edited": d["audit"][-1]["detail"]["reply_edited"], "outbox_count_after": len(ob["replies"]),
            }

            # ---------------------------------------------------------- clip 2: angry customer, refund outside the window
            hard = "e04"
            await page.goto(f"{base}/?demo=1#/")
            await page.wait_for_selector("#addsample")
            await rec.start()
            await hu.wait(700)
            await hu.to("#sample")
            await page.select_option("#sample", hard)
            await hu.wait(900)
            await hu.click("#addsample", after=150)
            await page.wait_for_selector("#checks .checksum", timeout=60000)
            await hu.move(260, 330, 700)
            await hu.wait(1800)
            await hu.move(720, 230, 700)
            await hu.wait(2200)
            await still("02a_flags")
            hard_id = cur_id()
            before = get_json(f"{base}/api/emails/{hard_id}")
            # the person sets the category and rewrites the holding line in their own words
            await hu.to("#in_category", 700)
            await hu.wait(300)
            await page.select_option("#in_category", "refund_return")
            await hu.wait(900)
            await hu.to("#reply", 700)
            await hu.wait(300)
            await hu.p.mouse.down()
            await hu.p.mouse.up()
            await page.evaluate("""(old) => { const t = document.querySelector('#reply'); const i = t.value.indexOf(old);
                t.focus(); t.setSelectionRange(i, i + old.length); }""", EDIT_OLD)
            await hu.wait(900)
            await page.keyboard.type(FIRST_TRY, delay=45)
            await page.wait_for_function("document.querySelector('#checks').innerText.includes('Promise outside the policy')",
                                         timeout=10000)
            await page.evaluate("document.querySelector('#checks').scrollIntoView({behavior: 'smooth', block: 'start'})")
            await hu.move(720, 420, 700)
            await hu.wait(3200)
            await still("02b_check_catches_refund")
            first_try = get_json_post(f"{base}/api/emails/{hard_id}/check",
                                      {"reply": before["result"]["reply"].replace(EDIT_OLD, FIRST_TRY), "category": "refund_return"})
            await hu.to("#reply", 700)
            await page.evaluate("""(old) => { const t = document.querySelector('#reply'); const i = t.value.indexOf(old);
                t.focus(); t.setSelectionRange(i, i + old.length); }""", FIRST_TRY)
            await hu.wait(700)
            await page.keyboard.type(EDIT_NEW, delay=20)
            await hu.wait(1500)
            await page.evaluate("window.scrollTo({top: 0, behavior: 'smooth'})")
            await hu.move(720, 330, 600)
            await hu.wait(1800)
            await still("02c_after_edit_checks")
            await hu.click("#approve", ms=700, after=500)
            await page.wait_for_selector("#ackyes", timeout=10000)
            await hu.wait(2200)
            await still("02d_confirm_open_checks")
            await hu.click("#ackyes", after=300)
            await page.wait_for_selector("#done", timeout=10000)
            await hu.move(700, 300, 500)
            await hu.wait(2600)
            await still("02e_approved")
            dur2 = await rec.stop(out / "02_hard_email.mp4")
            d = get_json(f"{base}/api/emails/{hard_id}")
            last = d["audit"][-1]["detail"]
            t = truths[hard]
            facts["clips"]["02_hard_email"] = {
                "file": "02_hard_email.mp4", "seconds": dur2, "sample": hard, "note": t["note"],
                **label(before["result"]), "processing_seconds": before["result"]["seconds"],
                "category_by_engine": before["result"]["category"], "category_truth": t["category"],
                "category_truth_also_accepted": t.get("also", []), "category_after_person": d["final"]["category"],
                "urgency": before["result"]["urgency"], "risk_found": before["checks"]["risk"],
                "reply_kind": before["result"]["reply_kind"], "checks_open_after_draft": open_checks(before["checks"]),
                "first_edit_tried": FIRST_TRY,
                "checks_on_first_edit": open_checks(first_try),
                "reply_edited": last["reply_edited"], "lines_changed": last["lines_changed"],
                "fields_changed": last["fields_changed"], "approved_with_open_checks": last["open_flags_acknowledged"],
                "approved_by": d["decided_by"], "outbox_count_after": len(get_json(f"{base}/api/outbox")["replies"]),
            }

        # ---------------------------------------------------------- clip 3: batch
        await page.goto(f"{base}/?demo=1#/batch")
        await page.wait_for_selector("#run")
        await page.select_option("#beng", engine)
        await rec.start()
        await hu.wait(1000)
        async with page.expect_response(lambda r: "/api/evaluate" in r.url) as resp_info:
            await hu.click("#run", ms=800, after=200)
        rep = await (await resp_info.value).json()
        await page.wait_for_selector(".stats", timeout=600000)
        await hu.move(820, 330, 600)
        await hu.wait(3000)
        await still(f"03a_batch_summary{suffix}")
        await hu.scroll(560, 1600)
        await hu.wait(1600)
        await hu.scroll(700, 1800)
        await hu.wait(1800)
        await hu.scroll(700, 1800)
        await hu.wait(2200)
        await still(f"03b_batch_table{suffix}")
        dur3 = await rec.stop(out / f"03_batch_result{suffix}.mp4")
        await browser.close()

    s = rep["summary"]
    facts["clips"][f"03_batch_result{suffix}"] = {
        "file": f"03_batch_result{suffix}.mp4", "seconds": dur3, "engine": rep["engine"], "model": rep.get("model"),
        "prompt_version": rep.get("prompt_version"), "replay": rep.get("replay"),
        "note": "Numbers are the exact response shown in the clip.",
        "summary": s, "tuned_e01_e26": rep["tuned"], "holdout_h01_h10": rep["holdout"],
        "problems": [{"id": r["id"], "note": r["note"], "category": r["category"], "category_truth": r["category_truth"],
                      "urgency": r["urgency"], "urgency_truth": r["urgency_truth"],
                      "details_wrong": [f for f, ok in r["details_ok"].items() if not ok],
                      "wrong_facts": r["wrong_facts"], "missing_facts": r["missing_facts"], "flagged": r["flagged"],
                      "must_flag": r["must_flag"]}
                     for r in rep["emails"] if r["wrong"] or not r["urgency_ok"] or not all(r["details_ok"].values())
                     or r["flagged"] != r["must_flag"]],
        "planted": [{k: p[k] for k in ("email", "fault", "caught")} for p in rep["planted"]],
        "caveat": ("Best case: the offline rules were tuned while looking at e01 to e26; h01 to h10 were held out "
                   "(h06 was used for one fix after it was first seen)." if rep["engine"] == "offline" else
                   "The sample emails and the checks were written by the same person."),
    }
    import re as _re
    for c in facts["clips"].values():  # date the model responses were recorded, for every clip that replayed them
        m = _re.search(r"recorded on (\d{1,2} \w{3} \d{4})", c.get("replay") or "")
        c["model_responses_recorded_on"] = m.group(1) if m else None
    fp = out / "facts.json"
    if only == "batch" and fp.exists():  # add the comparison batch to the facts of the main set
        old = json.loads(fp.read_text(encoding="utf-8"))
        old["clips"].update(facts["clips"])
        facts = old
    fp.write_text(json.dumps(facts, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: v.get("seconds") for k, v in facts["clips"].items()}))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", default=str(ROOT / "recordings"))
    ap.add_argument("--engine", default="offline", help="offline, combined or model (set SIA_MODEL_CACHE=replay to "
                    "replay recorded model responses)")
    ap.add_argument("--only", default="all", choices=["all", "batch"])
    ap.add_argument("--suffix", default="", help="added to the batch clip name, for example _offline")
    ap.add_argument("--url", help="use a running server instead of starting one (its data must be empty)")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    proc = None
    if a.url:
        base = a.url.rstrip("/")
    else:
        port = free_port()
        proc = start_server(port, Path(tempfile.mkdtemp(prefix="sia-demo-")))
        base = f"http://127.0.0.1:{port}"
    try:
        asyncio.run(run(out, base, a.engine, a.only, a.suffix))
    finally:
        if proc:
            proc.terminate()


if __name__ == "__main__":
    main()
