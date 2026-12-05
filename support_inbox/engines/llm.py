"""Language model engine: send the email, the policy notes and the order record that the code looked
up to a hosted model through an OpenAI compatible API, and get the result back as JSON.

The model never looks up orders itself and never sees other customers' orders. Provider, model,
prices and timeout come from config/settings.yaml. The key is read at run time from the
environment variable named there (or the .env file). It is never logged or returned.
"""
from __future__ import annotations

import json
import os
import re
import time

import httpx
import yaml

from app.config import load_dotenv
from app.emails import Email
from app.engines.base import CATEGORIES, DETAIL_FIELDS, RISKS, URGENCIES, Engine, Result, match_order

SYSTEM_PROMPT = (
    "You help a small online shop answer customer emails. For the email you are given: sort it into one category, "
    "set the urgency, pull out the details, and draft a reply for a person to approve. "
    "Rules for the reply: use ONLY facts from the policy notes and the order record given to you. Never invent an "
    "order number, amount, date, delivery promise, refund, discount or compensation. Never guarantee a delivery date. "
    "If the policy does not allow what the customer asks, say so politely. Write plain, warm, short English. "
    "Write money as 'Rs 1,450' and dates as '8 Dec 2026'. Sign off as the shop's support team. "
    "Risk: set risk to the kinds that apply: legal (a legal threat), safety (injury, shock, fire or any danger), "
    "angry (a very angry customer), over_limit (a refund on an order above the refund limit). If any risk applies, "
    "write only a short holding reply that says a person will reply, with no promises, and set reply_kind to "
    "'holding'. For spam, set reply to an empty string and reply_kind to 'none'. "
    "Details: copy what the email itself says (null when it does not say it); dates as YYYY-MM-DD; amount as a "
    "number. Give a confidence from 0 to 1 for category, urgency, details and reply."
)


class ModelEngineError(RuntimeError):
    pass


def result_schema() -> dict:
    s_or_null = {"type": ["string", "null"]}
    return {
        "type": "object", "additionalProperties": False,
        "required": ["category", "secondary", "urgency", "details", "risk", "reply_kind", "reply", "confidence"],
        "properties": {
            "category": {"type": "string", "enum": CATEGORIES},
            "secondary": {"type": ["string", "null"], "enum": CATEGORIES + [None]},
            "urgency": {"type": "string", "enum": URGENCIES},
            "details": {"type": "object", "additionalProperties": False, "required": DETAIL_FIELDS,
                        "properties": {"customer_name": s_or_null, "order_number": s_or_null, "product": s_or_null,
                                       "amount": {"type": ["number", "null"]}, "date": s_or_null}},
            "risk": {"type": "array", "items": {"type": "string", "enum": list(RISKS)}},
            "reply_kind": {"type": "string", "enum": ["draft", "holding", "none"]},
            "reply": {"type": "string"},
            "confidence": {"type": "object", "additionalProperties": False,
                           "required": ["category", "urgency", "details", "reply"],
                           "properties": {k: {"type": "number"} for k in ("category", "urgency", "details", "reply")}},
        },
    }


class ModelEngine(Engine):
    name = "model"

    def __init__(self, shop, config: dict, model_key: str | None = None, transport: httpx.BaseTransport | None = None,
                 api_key: str | None = None):
        super().__init__(shop, config)
        me = config.get("model_engine", {})
        self.model_key = model_key or me.get("model")
        models = config.get("models", {})
        if self.model_key not in models:
            raise ModelEngineError(f"Model '{self.model_key}' is not listed under 'models' in config/settings.yaml.")
        self.model = models[self.model_key]
        pname = self.model.get("provider") or me.get("provider")
        self.provider = config.get("providers", {}).get(pname)
        if not self.provider:
            raise ModelEngineError(f"Provider '{pname}' is not listed under 'providers' in config/settings.yaml.")
        self.timeout = float(me.get("timeout_seconds", 45))
        self.temperature = float(me.get("temperature", 0))
        self.transport = transport
        self._api_key = api_key
        self.label = f"model ({self.model_key})"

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
        load_dotenv()
        env = self.provider.get("api_key_env", "")
        key = os.environ.get(env, "")
        if not key:
            raise ModelEngineError(f"No API key. Set {env} in the environment or in a .env file next to run.sh.")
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
        prods = [{k: p[k] for k in ("name", "price", "size", "care", "in_stock", "sale")} for p in self.shop.products]
        user = (f"Today's date (the day the email arrived): {email.date}\nRefund limit: Rs {limit}\n\n"
                f"Policy notes:\n{yaml.safe_dump(self.shop.policy, sort_keys=False, allow_unicode=True)}\n"
                f"Products:\n{json.dumps(prods, ensure_ascii=False)}\n\n{order_txt}\n\n"
                f"Email from: {email.from_name} <{email.from_addr}>\nSubject: {email.subject}\n\n{email.body}")
        body = {
            "model": self.model["id"], "temperature": self.temperature,
            "messages": [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user}],
            "response_format": {"type": "json_schema",
                                "json_schema": {"name": "support_result", "strict": True, "schema": result_schema()}},
        }
        body.update(self.provider.get("extra_body", {}) or {})
        return body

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

    def process(self, email: Email) -> Result:
        t0 = time.perf_counter()
        order, how, _ = match_order(email, self.shop)
        resp = self._post(self.build_request(email, order, how))
        try:
            content = resp["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            raise ModelEngineError("Response has no message content.") from None
        if isinstance(content, list):
            content = "".join(p.get("text", "") for p in content if isinstance(p, dict))
        raw = self.parse_content(content or "")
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
        risk = sorted({r for r in (raw.get("risk") or []) if r in RISKS})
        kind = raw.get("reply_kind") if raw.get("reply_kind") in ("draft", "holding", "none") else "draft"
        conf = {}
        for k in ("category", "urgency", "details", "reply"):
            try:
                conf[k] = max(0.0, min(1.0, float((raw.get("confidence") or {}).get(k, 0.5))))
            except (TypeError, ValueError):
                conf[k] = 0.5
        u = resp.get("usage") or {}
        tin, tout = int(u.get("prompt_tokens", 0) or 0), int(u.get("completion_tokens", 0) or 0)
        cost = tin / 1e6 * float(self.model.get("usd_per_million_input", 0)) + \
            tout / 1e6 * float(self.model.get("usd_per_million_output", 0))
        usage = {"tokens_in": tin, "tokens_out": tout, "cost_usd": round(cost, 6), "model": self.model["id"]}
        if isinstance(u.get("cost"), (int, float)):  # the provider's own figure wins over the config prices
            usage["config_cost_usd"] = usage["cost_usd"]
            usage["cost_usd"] = round(float(u["cost"]), 6)
            usage["cost_source"] = "provider"
        else:
            usage["cost_source"] = "config prices"
        return Result(category=cat, urgency=urg, details=details, reply=str(raw.get("reply") or ""), reply_kind=kind,
                      engine=self.label, secondary=sec, risk=risk, confidence=conf,
                      order_id=order["id"] if order else None, order_match=how, notes=notes,
                      seconds=time.perf_counter() - t0, usage=usage)
