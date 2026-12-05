"""Language model engines, through an OpenAI compatible API.

- ModelEngine ("model"): the model sorts the email and writes the whole reply. Kept for comparison.
- CombinedEngine ("combined", the default when a key is set): the model sorts the email, pulls out the
  details, spots risk and writes one opening sentence. Every fact in the reply (order status, dates,
  amounts, policy rules) is filled in by code from the order data and the policy file, so the reply
  cannot leave a fact out or make one up.

The code, not the model, looks up the order, and the model never sees other customers' orders.
Provider, model, prices and timeout come from settings.yaml. The key is read at run time from the
environment variable named there (or a .env file, or the system keyring). It is never logged.

Responses can be saved (cache "record") and served again without a call (cache "replay"), keyed by
email, model and prompt version. Replayed results say so on screen.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from datetime import datetime
from pathlib import Path

import httpx
import yaml

from support_inbox import facts
from support_inbox.config import data_dir, secret
from support_inbox.emails import Email
from support_inbox.engines.base import CATEGORIES, DETAIL_FIELDS, RISKS, URGENCIES, Engine, Result, match_order
from support_inbox.risk import scan

DETAIL_RULES = (
    "Details: copy only what the email itself says, never from the order record (null when the email does not say "
    "it). customer_name is the full name on the From line, or the name in the signature when the From line has none. "
    "order_number exactly as written in the email. product: the product the email names, using the name from the "
    "product list. amount: a money amount written in the email (the one the email is about), as a number. date: a "
    "date written in the email as YYYY-MM-DD; resolve 'yesterday', 'on Monday' or 'two weeks ago' from the day the "
    "email arrived; vague phrases such as 'last week' are null. "
    "Urgency: high for a legal threat, a safety issue, a very angry customer, money taken wrongly, a delivery that "
    "is late, or a near deadline the customer states; low for spam, thanks, general product questions and other "
    "enquiries; normal otherwise. "
)
RISK_RULES = (
    "Risk: list the kinds that apply: legal (a legal threat), safety (injury, shock, fire or any danger), angry (a very "
    "angry customer, including sarcasm), over_limit (a refund on an order above the refund limit). "
)

MODEL_PROMPT_VERSION = "model-2"
MODEL_PROMPT = (
    "You help a small online shop answer customer emails. For the email you are given: sort it into one category, "
    "set the urgency, pull out the details, and draft a reply for a person to approve. "
    "Rules for the reply: use ONLY facts from the policy notes and the order record given to you. Never invent an "
    "order number, amount, date, delivery promise, refund, discount or compensation. Never guarantee a delivery date. "
    "Say every fact the customer needs: the order status with its date and tracking number, the last day to return "
    "and the refund amount, and so on. If the policy does not allow what the customer asks, say so politely. "
    "Write plain, warm, short English. Write money as 'Rs 1,450' and dates as '8 Dec 2026'. Sign off as the shop's "
    "support team. " + RISK_RULES + "If any risk applies, write only a short holding reply that says a person will "
    "reply, with no promises, and set reply_kind to 'holding'. For spam, set reply to an empty string and reply_kind "
    "to 'none'. " + DETAIL_RULES + "Give a confidence from 0 to 1 for category, urgency, details and reply."
)

COMBINED_PROMPT_VERSION = "combined-1"
COMBINED_PROMPT = (
    "You help a small online shop sort customer emails. For the email you are given: sort it into one category "
    "(and a second category only if the email clearly asks a second, different question), set the urgency, pull out "
    "the details, list any risk, and write one opening sentence for the reply. "
    "The opening sentence acknowledges what the customer wrote, warmly and plainly, in under 30 words. It must NOT "
    "contain any number, date, amount, order number, promise, refund, apology for something the data does not show, "
    "or instruction: the facts are added after it by the shop's own system. "
    "Categories: order_status (where is my order, when will it arrive, change before dispatch), refund_return "
    "(refund, return, exchange, cancel, damaged or wrong item), complaint (unhappy about service or quality, no "
    "specific request), billing (charges, invoices, payment methods), product_question (about a product before "
    "buying), other (thanks, bulk orders, stores, anything else), spam. " + RISK_RULES + DETAIL_RULES +
    "Give a confidence from 0 to 1 for category, urgency and details."
)


class ModelEngineError(RuntimeError):
    pass


def _details_schema() -> dict:
    s_or_null = {"type": ["string", "null"]}
    return {"type": "object", "additionalProperties": False, "required": DETAIL_FIELDS,
            "properties": {"customer_name": s_or_null, "order_number": s_or_null, "product": s_or_null,
                           "amount": {"type": ["number", "null"]}, "date": s_or_null}}


def result_schema() -> dict:
    return {
        "type": "object", "additionalProperties": False,
        "required": ["category", "secondary", "urgency", "details", "risk", "reply_kind", "reply", "confidence"],
        "properties": {
            "category": {"type": "string", "enum": CATEGORIES},
            "secondary": {"type": ["string", "null"], "enum": CATEGORIES + [None]},
            "urgency": {"type": "string", "enum": URGENCIES},
            "details": _details_schema(),
            "risk": {"type": "array", "items": {"type": "string", "enum": list(RISKS)}},
            "reply_kind": {"type": "string", "enum": ["draft", "holding", "none"]},
            "reply": {"type": "string"},
            "confidence": {"type": "object", "additionalProperties": False,
                           "required": ["category", "urgency", "details", "reply"],
                           "properties": {k: {"type": "number"} for k in ("category", "urgency", "details", "reply")}},
        },
    }


def combined_schema() -> dict:
    return {
        "type": "object", "additionalProperties": False,
        "required": ["category", "secondary", "urgency", "details", "risk", "opening", "confidence"],
        "properties": {
            "category": {"type": "string", "enum": CATEGORIES},
            "secondary": {"type": ["string", "null"], "enum": CATEGORIES + [None]},
            "urgency": {"type": "string", "enum": URGENCIES},
            "details": _details_schema(),
            "risk": {"type": "array", "items": {"type": "string", "enum": list(RISKS)}},
            "opening": {"type": "string"},
            "confidence": {"type": "object", "additionalProperties": False,
                           "required": ["category", "urgency", "details"],
                           "properties": {k: {"type": "number"} for k in ("category", "urgency", "details")}},
        },
    }


def email_key(email: Email) -> str:
    raw = "\n".join([email.from_addr, email.subject, email.sent_at or email.date, email.body])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:20]


class ResponseCache:
    """Saved provider responses, one JSON file per email, model and prompt version."""

    def __init__(self, folder: Path, mode: str):
        self.dir, self.mode = Path(folder), mode
        if mode == "record":
            self.dir.mkdir(parents=True, exist_ok=True)

    def path(self, ekey: str, model_key: str, version: str) -> Path:
        safe = re.sub(r"[^A-Za-z0-9_.-]+", "-", f"{ekey}_{model_key}_{version}")
        return self.dir / f"{safe}.json"

    def save(self, ekey, model_key, model_id, version, body, resp, email_id_hint=""):
        rec = {"email_key": ekey, "email": email_id_hint, "model_key": model_key, "model_id": model_id,
               "prompt_version": version, "recorded_at": datetime.now().astimezone().isoformat(timespec="seconds"),
               "request_sha": hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()[:16],
               "response": resp}
        self.path(ekey, model_key, version).write_text(json.dumps(rec, indent=1, ensure_ascii=False), encoding="utf-8")

    def load(self, ekey, model_key, version) -> dict | None:
        p = self.path(ekey, model_key, version)
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


class ModelEngine(Engine):
    name = "model"
    prompt = MODEL_PROMPT
    prompt_version = MODEL_PROMPT_VERSION
    schema_name = "support_result"

    def __init__(self, shop, config: dict, model_key: str | None = None, transport: httpx.BaseTransport | None = None,
                 api_key: str | None = None, cache_mode: str | None = None, cache_dir: Path | None = None):
        super().__init__(shop, config)
        me = config.get("model_engine", {})
        self.model_key = model_key or me.get("model")
        models = config.get("models", {})
        if self.model_key not in models:
            raise ModelEngineError(f"Model '{self.model_key}' is not listed under 'models' in settings.yaml.")
        self.model = models[self.model_key]
        pname = self.model.get("provider") or me.get("provider")
        self.provider = config.get("providers", {}).get(pname)
        if not self.provider:
            raise ModelEngineError(f"Provider '{pname}' is not listed under 'providers' in settings.yaml.")
        self.timeout = float(me.get("timeout_seconds", 45))
        self.temperature = float(me.get("temperature", 0))
        self.transport = transport
        self._api_key = api_key
        mode = cache_mode or os.environ.get("SIA_MODEL_CACHE") or me.get("cache") or "off"
        mode = "off" if mode is False else str(mode).lower()
        folder = cache_dir or (Path(os.environ["SIA_MODEL_CACHE_DIR"]) if os.environ.get("SIA_MODEL_CACHE_DIR")
                               else data_dir(config) / "model_cache")
        self.cache = ResponseCache(folder, mode) if mode in ("record", "replay") else None
        self.label = f"{self.name} ({self.model_key})"
        if self.cache and self.cache.mode == "replay":
            self.label += ", replayed"

    def schema(self) -> dict:
        return result_schema()

    def estimate(self, email: Email) -> dict:
        """Rough cost of one call before it is made: about 4 characters per input token."""
        order, how, _ = match_order(email, self.shop)
        body = self.build_request(email, order, how)
        tin = len(json.dumps(body, ensure_ascii=False)) // 4
        tout = int(self.config.get("model_engine", {}).get("est_output_tokens", 350))
        usd = tin / 1e6 * float(self.model.get("usd_per_million_input", 0)) + \
            tout / 1e6 * float(self.model.get("usd_per_million_output", 0))
        return {"tokens_in": tin, "tokens_out": tout, "usd": usd}

    def _key(self) -> str:
        if self._api_key:
            return self._api_key
        env = self.provider.get("api_key_env", "")
        key = secret(env)
        if not key:
            raise ModelEngineError(f"No API key. Set {env} in the environment, in a .env file, or in the system keyring.")
        return key

    def build_request(self, email: Email, order: dict | None, how: str) -> dict:
        limit = self.config.get("checks", {}).get("refund_limit", 5000)
        if order and order["email"].lower() != (email.from_addr or "").lower():
            order_txt = (f"Order {order['id']} exists but belongs to a different email address. Do not share any of "
                         f"its details. Ask the customer to write from the address used for the order.")
        elif order:
            order_note = ("Order record (found by the order number in the email):" if how == "number" else
                          "Order record (found by the sender's address only; the email has no valid order number):")
            order_txt = order_note + "\n" + json.dumps(order, indent=1, ensure_ascii=False)
        else:
            order_txt = "No order was found for this email."
        prods = [{k: p.get(k) for k in ("name", "price", "size", "care", "in_stock", "sale")} for p in self.shop.products]
        user = (f"Today's date (the day the email arrived): {email.date}\nRefund limit: Rs {limit}\n\n"
                f"Policy notes:\n{yaml.safe_dump(self.shop.policy, sort_keys=False, allow_unicode=True)}\n"
                f"Products:\n{json.dumps(prods, ensure_ascii=False)}\n\n{order_txt}\n\n"
                f"Email from: {email.from_name} <{email.from_addr}>\nSubject: {email.subject}\n\n{email.body}")
        body = {
            "model": self.model["id"], "temperature": self.temperature,
            "messages": [{"role": "system", "content": self.prompt}, {"role": "user", "content": user}],
            "response_format": {"type": "json_schema",
                                "json_schema": {"name": self.schema_name, "strict": True, "schema": self.schema()}},
        }
        body.update(self.provider.get("extra_body", {}) or {})
        return body

    def _call(self, email: Email, body: dict) -> tuple[dict, str | None]:
        """The provider's response, from the cache in replay mode. Returns (response, replay note)."""
        ekey = email_key(email)
        if self.cache and self.cache.mode == "replay":
            rec = self.cache.load(ekey, self.model_key, self.prompt_version)
            if not rec:
                raise ModelEngineError("Replay mode: no recorded model response for this email "
                                       f"({self.model_key}, {self.prompt_version}).")
            day = rec["recorded_at"][:10]
            note = f"Model responses recorded on {facts.fmt_date(day)}, replayed"
            sha = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()[:16]
            if sha != rec.get("request_sha"):
                note += " (the request has changed since the recording)"
            return rec["response"], note
        resp = self._post(body)
        if self.cache and self.cache.mode == "record":
            self.cache.save(ekey, self.model_key, self.model["id"], self.prompt_version, body, resp)
        return resp, None

    def _post(self, body: dict) -> dict:
        headers = {"Authorization": f"Bearer {self._key()}", "Content-Type": "application/json"}
        headers.update(self.provider.get("extra_headers", {}) or {})
        url = self.provider["base_url"].rstrip("/") + "/chat/completions"
        last = None
        with httpx.Client(transport=self.transport, timeout=self.timeout) as client:
            for attempt in range(2):
                try:
                    r = client.post(url, headers=headers, json=body)
                except httpx.TimeoutException:
                    last = f"timed out after {self.timeout:g} s"
                    continue
                except httpx.HTTPError as exc:
                    last = f"network error ({type(exc).__name__})"
                    continue
                if r.status_code in (429, 500, 502, 503, 504) and attempt == 0:
                    last = f"HTTP {r.status_code}"
                    time.sleep(1.5)
                    continue
                if r.status_code >= 400:
                    try:
                        msg = r.json().get("error", {}).get("message", "")
                    except Exception:
                        msg = r.text[:200]
                    raise ModelEngineError(f"Provider returned HTTP {r.status_code}: {msg}")
                return r.json()
        raise ModelEngineError(f"Model call failed: {last}")

    @staticmethod
    def parse_content(content: str) -> dict:
        c = content.strip()
        m = re.search(r"```(?:json)?\s*(.*?)```", c, re.S)
        if m:
            c = m.group(1)
        try:
            j = json.loads(c)
        except json.JSONDecodeError as exc:
            raise ModelEngineError(f"Model did not return valid JSON ({exc.msg}).") from None
        if not isinstance(j, dict):
            raise ModelEngineError("Model did not return a JSON object.")
        return j

    def _usage(self, resp: dict, replay: str | None) -> dict:
        u = resp.get("usage") or {}
        tin, tout = int(u.get("prompt_tokens", 0) or 0), int(u.get("completion_tokens", 0) or 0)
        cost = tin / 1e6 * float(self.model.get("usd_per_million_input", 0)) + \
            tout / 1e6 * float(self.model.get("usd_per_million_output", 0))
        usage = {"tokens_in": tin, "tokens_out": tout, "cost_usd": round(cost, 6), "model": self.model["id"],
                 "prompt_version": self.prompt_version}
        if isinstance(u.get("cost"), (int, float)):  # the provider's own figure wins over the config prices
            usage["config_cost_usd"] = usage["cost_usd"]
            usage["cost_usd"] = round(float(u["cost"]), 6)
            usage["cost_source"] = "provider"
        else:
            usage["cost_source"] = "config prices"
        if replay:
            usage["replayed"] = True  # cost was paid once, at recording time
        return usage

    def _read(self, email: Email) -> tuple[dict, dict | None, str, list, dict, str | None, float]:
        t0 = time.perf_counter()
        order, how, nums = match_order(email, self.shop)
        resp, replay = self._call(email, self.build_request(email, order, how))
        try:
            content = resp["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            raise ModelEngineError("Response has no message content.") from None
        if isinstance(content, list):
            content = "".join(p.get("text", "") for p in content if isinstance(p, dict))
        return self.parse_content(content or ""), order, how, nums, resp, replay, t0

    @staticmethod
    def _common(raw: dict, keys: tuple) -> tuple:
        notes = []
        cat = raw.get("category") if raw.get("category") in CATEGORIES else "other"
        if cat != raw.get("category"):
            notes.append(f"Model gave an unknown category '{raw.get('category')}', used 'other'.")
        sec = raw.get("secondary") if raw.get("secondary") in CATEGORIES and raw.get("secondary") != cat else None
        urg = raw.get("urgency") if raw.get("urgency") in URGENCIES else "normal"
        det_raw = raw.get("details") or {}
        details = {f: det_raw.get(f) for f in DETAIL_FIELDS}
        if details["amount"] is not None:
            try:
                details["amount"] = float(details["amount"])
            except (TypeError, ValueError):
                details["amount"] = None
        if details["order_number"]:
            n = facts.order_numbers(str(details["order_number"]))
            details["order_number"] = n[0] if n else details["order_number"]
        risk = sorted({r for r in (raw.get("risk") or []) if r in RISKS})
        conf = {}
        for k in keys:
            try:
                conf[k] = max(0.0, min(1.0, float((raw.get("confidence") or {}).get(k, 0.5))))
            except (TypeError, ValueError):
                conf[k] = 0.5
        return cat, sec, urg, details, risk, conf, notes

    def process(self, email: Email) -> Result:
        raw, order, how, _, resp, replay, t0 = self._read(email)
        cat, sec, urg, details, risk, conf, notes = self._common(raw, ("category", "urgency", "details", "reply"))
        kind = raw.get("reply_kind") if raw.get("reply_kind") in ("draft", "holding", "none") else "draft"
        if replay:
            notes.insert(0, replay)
        return Result(category=cat, urgency=urg, details=details, reply=str(raw.get("reply") or ""), reply_kind=kind,
                      engine=self.label, secondary=sec, risk=risk, confidence=conf,
                      order_id=order["id"] if order else None, order_match=how, notes=notes,
                      seconds=time.perf_counter() - t0, usage=self._usage(resp, replay), replay=replay)


class CombinedEngine(ModelEngine):
    name = "combined"
    prompt = COMBINED_PROMPT
    prompt_version = COMBINED_PROMPT_VERSION
    schema_name = "support_sorting"

    def schema(self) -> dict:
        return combined_schema()

    @staticmethod
    def safe_opening(text: str) -> tuple[str | None, str | None]:
        """Keep the model's opening only if it carries no facts or promises. Returns (opening, why dropped)."""
        t = " ".join((text or "").split())
        if not t:
            return None, None
        if len(t) > 240:
            return None, "opening too long"
        if re.search(r"\d", t):
            return None, "opening had a number in it"
        if facts.promises(t):
            return None, "opening made a promise"
        if re.search(r"\b(refund|replace|guarantee|discount|voucher|deliver(?:ed|y)? (?:on|by))\b", t, re.I):
            return None, "opening talked about refunds or delivery"
        return t, None

    def process(self, email: Email) -> Result:
        from support_inbox.engines.offline import OfflineEngine

        raw, order, how, nums, resp, replay, t0 = self._read(email)
        cat, sec, urg, details, risk, conf, notes = self._common(raw, ("category", "urgency", "details"))
        if replay:
            notes.insert(0, replay)
        if sec == "spam" or (sec and sec == cat):
            sec = None
        ck = self.config.get("checks", {})
        own = scan(email.subject, email.body, order, float(ck.get("refund_limit", 5000)), int(ck.get("angry_signals", 3)))
        risk = sorted(set(risk) | set(own))
        opening, why = self.safe_opening(raw.get("opening", ""))
        if why:
            notes.append(f"Dropped the model's opening sentence: {why}.")
        writer = OfflineEngine(self.shop, self.config)
        prod = self.shop.find_product(details.get("product") or "") or self.shop.find_product(email.text)
        if not details.get("customer_name"):
            from support_inbox.engines.offline import customer_name
            details["customer_name"] = customer_name(email)
        if cat == "spam":
            kind, reply, rconf = "none", "", 0.9
        elif risk:
            kind = "holding"
            reply = writer.holding_reply(email, details, {k: "" for k in risk}, prod, opening=opening)
            rconf = 0.9
        else:
            kind = "draft"
            reply, rconf, rnotes = writer.draft(email, cat, sec, order, how, nums, prod, details, opening=opening)
            notes += rnotes
        conf["reply"] = round(rconf, 2)
        return Result(category=cat, urgency=urg, details=details, reply=reply, reply_kind=kind, engine=self.label,
                      secondary=sec, risk=risk, confidence=conf, order_id=order["id"] if order else None,
                      order_match=how, notes=notes, seconds=time.perf_counter() - t0, usage=self._usage(resp, replay),
                      replay=replay)
