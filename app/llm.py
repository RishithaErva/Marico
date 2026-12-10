"""Provider-agnostic LLM client with automatic failover.

Gemini, Groq and OpenAI all expose an OpenAI-compatible API, so one client type works for all.
The primary provider is LLM_PROVIDER; every other provider whose API key is present in .env is
added as a backup. Models are tried in order: an overloaded (503), retired (404), rate-limited or
quota-exhausted (429) model is benched for a while and the next one answers instead, so a live
phone conversation doesn't drop on free tiers.
"""
from __future__ import annotations

import logging
import os
import re
import time
from dataclasses import dataclass

from dotenv import load_dotenv
from openai import NOT_GIVEN, APIConnectionError, APIStatusError, APITimeoutError, OpenAI

from .data import ROOT

load_dotenv(ROOT / ".env")
log = logging.getLogger("llm")

GEMINI_NO_NONE = {"gemini-3.5-flash-lite", "gemini-flash-lite-latest"}

PROVIDERS = {
    # Lite models answer in ~1-2s with good tool calling and no "thinking" delay: right for voice.
    # Each Gemini model has its own free daily quota, so several models = more headroom.
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai/", "GEMINI_API_KEY",
               # fastest first (measured 2026-12-10: 3.5-flash-lite / flash-lite-latest ~0.4-1 s; 3.1-flash-lite
               # 3.5 s and sometimes > 8 s; 3-flash-preview is often over its free quota)
               "gemini-3.5-flash-lite,gemini-flash-lite-latest,gemini-3.1-flash-lite,gemini-3-flash-preview"),
    # ~0.5s per call on Groq; gpt-oss-120b is the strongest at tool calling, the others are backups.
    "groq": ("https://api.groq.com/openai/v1", "GROQ_API_KEY", "openai/gpt-oss-120b,openai/gpt-oss-20b,qwen/qwen3.8-27b"),
    "openai": (None, "OPENAI_API_KEY", "gpt-4.1-mini"),
}


@dataclass
class Backend:
    provider: str
    model: str
    client: OpenAI
    extra: dict
    benched_until: float = 0.0


def _retry_after(err) -> float:
    """Seconds the provider asks us to wait (daily quotas can be many hours)."""
    text = str(err)
    hdr = getattr(getattr(err, "response", None), "headers", {}) or {}
    if hdr.get("retry-after"):
        try:
            return float(hdr["retry-after"])
        except ValueError:
            pass
    m = re.search(r"try again in (\d+(?:\.\d+)?)ms", text)  # Groq: "Please try again in 850ms"
    if m:
        return float(m.group(1)) / 1000
    m = (re.search(r"retryDelay'?:\s*'(\d+(?:\.\d+)?)s", text) or re.search(r"retry in (\d+(?:\.\d+)?)s", text)
         or re.search(r"try again in (\d+(?:\.\d+)?)s", text))
    if m:
        return float(m.group(1))
    m = re.search(r"retry in (?:(\d+)h)?(?:(\d+)m)?(\d+(?:\.\d+)?)s", text)
    if m:
        return int(m.group(1) or 0) * 3600 + int(m.group(2) or 0) * 60 + float(m.group(3))
    return 60.0


def _malformed(err) -> bool:
    """The model produced an invalid tool call (e.g. a tool name that isn't offered). Not the request's fault."""
    text = str(err)
    return getattr(err, "status_code", None) == 400 and ("tool_use_failed" in text or "tool call validation" in text)


def _tool_reminder(tools) -> dict:
    names = ", ".join(t["function"]["name"] for t in (tools or []) if t.get("function"))
    return {"role": "system", "content": "Your last reply called a tool that does not exist. Call only these "
                                         f"tools, with exactly these names: {names}. Or reply in plain text."}


class LLM:
    def __init__(self):
        primary = os.getenv("LLM_PROVIDER", "gemini").lower()
        if primary not in PROVIDERS:
            raise RuntimeError(f"LLM_PROVIDER must be one of {list(PROVIDERS)}")
        self.backends = []
        for prov in [primary] + [p for p in PROVIDERS if p != primary]:
            base_url, key_env, default_models = PROVIDERS[prov]
            key = os.getenv(key_env)
            if not key:
                continue
            env_models = os.getenv("LLM_MODEL") if prov == primary else os.getenv(f"{prov.upper()}_MODELS")
            client = OpenAI(api_key=key, base_url=base_url, max_retries=0)
            for m in [x.strip() for x in (env_models or default_models).split(",") if x.strip()]:
                # Fastest thinking setting each model accepts (measured): some Gemini models reject "none".
                extra = ({"reasoning_effort": "low" if m in GEMINI_NO_NONE else "none"} if prov == "gemini"
                         else {"reasoning_effort": "low"} if "gpt-oss" in m else {})
                self.backends.append(Backend(prov, m, client, extra))
        if not self.backends:
            raise RuntimeError(f"Missing {PROVIDERS[primary][1]} in .env (provider '{primary}'). See README.md.")
        self.last = None

    @property
    def model(self):
        b = self.last or self.backends[0]
        return f"{b.provider}:{b.model}"

    @staticmethod
    def _for_provider(provider: str, messages):
        """A call can move between providers mid-conversation. Gemini 3 requires a thought_signature on
        every past tool call (a documented placeholder is accepted for calls it didn't make); other
        providers reject that extra field. Adapt the history for whoever answers next."""
        out = []
        for m in messages:
            if m.get("role") == "assistant" and m.get("tool_calls"):
                m = dict(m)
                calls = []
                for c in m["tool_calls"]:
                    c = {k: v for k, v in c.items() if k in ("id", "type", "function", "extra_content")}
                    if provider == "gemini":
                        c.setdefault("extra_content", {"google": {"thought_signature": "skip_thought_signature_validator"}})
                    else:
                        c.pop("extra_content", None)
                    calls.append(c)
                m["tool_calls"] = calls
            elif m.get("role") == "tool" and provider != "gemini":
                m = {k: v for k, v in m.items() if k != "name"}
            out.append(m)
        return out

    def _call(self, b: Backend, messages, tools, timeout: float):
        client = b.client.with_options(timeout=timeout)
        messages = self._for_provider(b.provider, messages)
        try:
            tools = tools or NOT_GIVEN  # a turn may offer no tools (e.g. the greeting)
            return client.chat.completions.create(model=b.model, messages=messages, tools=tools,
                                                  temperature=0.3, **b.extra)
        except APIStatusError as e:
            if e.status_code == 400 and b.extra and not _malformed(e):  # parameter unsupported: drop it and retry
                b.extra = {}
                return client.chat.completions.create(model=b.model, messages=messages, tools=tools,
                                                      temperature=0.3)
            raise

    def chat(self, messages, tools):
        last_err = None
        fast = float(os.getenv("LLM_TIMEOUT", "8"))
        for attempt in range(2):  # pass 1: fail over fast; pass 2: when everything is slow, wait longer
            timeout = fast if attempt == 0 else max(fast, 20.0)
            now = time.time()
            ready = [b for b in self.backends if b.benched_until <= now] or self.backends
            if attempt == 0:
                # Groq's per-minute cap frees up within a second or two; a short wait for the fast primary
                # (~0.6s/answer) beats failing over to a slower provider (~2.5-3s/answer).
                primary = self.backends[0].provider
                if not any(b.provider == primary for b in ready if b.benched_until <= now):
                    soon = min((b.benched_until for b in self.backends if b.provider == primary), default=0) - now
                    if 0 < soon <= float(os.getenv("LLM_PRIMARY_WAIT", "2.5")):
                        time.sleep(soon + 0.1)
                        now = time.time()
                        ready = [b for b in self.backends if b.benched_until <= now] or self.backends
            if attempt == 1:  # don't spend the patient pass on models that are out of daily quota
                ready = [b for b in ready if b.benched_until - now < 600] or ready
            for b in ready:
                try:
                    resp = self._call(b, messages, tools, timeout)
                    self.last = b
                    return resp
                except APIStatusError as e:
                    last_err = e
                    code = e.status_code
                    if _malformed(e):
                        # The model called a tool that doesn't exist or sent broken arguments. Usually a one-off:
                        # retry once with a reminder of the real tool names, then let another model answer.
                        try:
                            resp = self._call(b, messages + [_tool_reminder(tools)], tools, timeout)
                            self.last = b
                            return resp
                        except Exception as e2:  # noqa: BLE001
                            last_err = e2
                        b.benched_until = time.time() + 5
                        log.warning("%s:%s produced a malformed tool call, trying next", b.provider, b.model)
                        continue
                    if code not in (404, 429, 500, 502, 503):
                        raise
                    wait = {404: 3600, 503: 20, 500: 10, 502: 10}.get(code) or _retry_after(e)
                    b.benched_until = time.time() + min(wait, 24 * 3600)
                    log.warning("%s:%s failed (%s), benched %ds, trying next", b.provider, b.model, code, wait)
                except (APITimeoutError, APIConnectionError) as e:
                    last_err = e
                    b.benched_until = time.time() + 15
                    log.warning("%s:%s %s, trying next", b.provider, b.model, type(e).__name__)
            time.sleep(1)
        # Everything is briefly rate-limited (per-minute caps; Gemini's free tier often asks for 20-40 s):
        # wait for the soonest model rather than fail the turn. The caller hears a filler meanwhile.
        soonest = min(self.backends, key=lambda b: b.benched_until)
        wait = soonest.benched_until - time.time()
        if 0 < wait <= float(os.getenv("LLM_MAX_WAIT", "30")):
            log.warning("all models briefly limited; waiting %.1fs for %s:%s", wait, soonest.provider, soonest.model)
            time.sleep(wait + 0.2)
            try:
                resp = self._call(soonest, messages, tools, 20.0)
                self.last = soonest
                return resp
            except Exception as e:  # noqa: BLE001
                last_err = e
        raise last_err


_llm = None


def get_llm() -> LLM:
    global _llm
    if _llm is None:
        _llm = LLM()
    return _llm
