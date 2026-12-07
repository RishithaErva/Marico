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
from openai import APIConnectionError, APIStatusError, APITimeoutError, OpenAI

from .data import ROOT

load_dotenv(ROOT / ".env")
log = logging.getLogger("llm")

PROVIDERS = {
    # Lite models answer in ~1-2s with good tool calling and no "thinking" delay: right for voice.
    # Each Gemini model has its own free daily quota, so several models = more headroom.
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai/", "GEMINI_API_KEY",
               "gemini-3.5-flash-lite,gemini-flash-lite-latest,gemini-3.1-flash-lite,gemini-3-flash-preview"),
    "groq": ("https://api.groq.com/openai/v1", "GROQ_API_KEY", "llama-3.3-70b-versatile"),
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
    m = re.search(r"retryDelay'?:\s*'(\d+(?:\.\d+)?)s", text) or re.search(r"retry in (\d+(?:\.\d+)?)s", text)
    if m:
        return float(m.group(1))
    m = re.search(r"retry in (?:(\d+)h)?(?:(\d+)m)?(\d+(?:\.\d+)?)s", text)
    if m:
        return int(m.group(1) or 0) * 3600 + int(m.group(2) or 0) * 60 + float(m.group(3))
    return 60.0


class LLM:
    def __init__(self):
        primary = os.getenv("LLM_PROVIDER", "gemini").lower()
        if primary not in PROVIDERS:
            raise RuntimeError(f"LLM_PROVIDER must be one of {list(PROVIDERS)}")
        timeout = float(os.getenv("LLM_TIMEOUT", "8"))
        self.backends = []
        for prov in [primary] + [p for p in PROVIDERS if p != primary]:
            base_url, key_env, default_models = PROVIDERS[prov]
            key = os.getenv(key_env)
            if not key:
                continue
            env_models = os.getenv("LLM_MODEL") if prov == primary else os.getenv(f"{prov.upper()}_MODELS")
            client = OpenAI(api_key=key, base_url=base_url, timeout=timeout, max_retries=0)
            for m in [x.strip() for x in (env_models or default_models).split(",") if x.strip()]:
                extra = {"reasoning_effort": "none"} if prov == "gemini" else {}
                self.backends.append(Backend(prov, m, client, extra))
        if not self.backends:
            raise RuntimeError(f"Missing {PROVIDERS[primary][1]} in .env (provider '{primary}'). See README.md.")
        self.last = None

    @property
    def model(self):
        b = self.last or self.backends[0]
        return f"{b.provider}:{b.model}"

    def _call(self, b: Backend, messages, tools):
        try:
            return b.client.chat.completions.create(model=b.model, messages=messages, tools=tools,
                                                    temperature=0.3, **b.extra)
        except APIStatusError as e:
            if e.status_code == 400 and b.extra:  # parameter unsupported by this model: drop it and retry
                b.extra = {}
                return b.client.chat.completions.create(model=b.model, messages=messages, tools=tools,
                                                        temperature=0.3)
            raise

    def chat(self, messages, tools):
        last_err = None
        for _ in range(2):  # two passes over the backends
            now = time.time()
            ready = [b for b in self.backends if b.benched_until <= now] or self.backends
            for b in ready:
                try:
                    resp = self._call(b, messages, tools)
                    self.last = b
                    return resp
                except APIStatusError as e:
                    last_err = e
                    code = e.status_code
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
        raise last_err


_llm = None


def get_llm() -> LLM:
    global _llm
    if _llm is None:
        _llm = LLM()
    return _llm
