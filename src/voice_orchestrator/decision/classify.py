"""Label an objection or question with a category. This is Groq's only job (ADR-002).

Obvious phrasings are caught by keywords first, so most objections never wait on a model. Groq is
asked only when no keyword matches; any failure or timeout returns "other", never an exception.
"""

import json
import re
from collections.abc import Iterable

import httpx
import structlog

log = structlog.get_logger(__name__)

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"

# Categories from docs/specs/client-a-qualifier.md (Rebuttals TM) plus are_you_human.
CATEGORIES: tuple[str, ...] = (
    "who_are_you", "why_calling", "how_got_my_info", "is_this_a_scam", "cost_fees",
    "how_it_works", "credit_score", "card_closure", "cant_afford", "already_enrolled",
    "talk_to_bank_instead", "is_this_a_loan", "not_interested", "call_me_later",
    "send_in_writing", "do_not_call", "wrong_person", "dont_want_transfer", "are_you_human",
    "other",
)  # fmt: skip

# Order matters: the first match wins, so the stop-calling and wrong-person cases come first.
KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("do_not_call", ("do not call", "don't call", "dont call", "stop calling", "remove me",
                     "take me off", "never call", "lose my number", "put me on your do not")),
    ("wrong_person", ("wrong number", "wrong person", "no one by that name", "nobody by that name",
                      "doesn't live here", "does not live here")),
    ("are_you_human", ("are you a robot", "are you human", "are you a real", "are you real",
                       "is this a bot", "are you a bot", "a machine", "are you ai",
                       "are you an ai", "real person")),
    ("how_got_my_info", ("how did you get my", "where did you get my", "who gave you my",
                         "how do you have my", "how'd you get my")),
    ("is_this_a_scam", ("scam", "fraud", "legit", "is this real", "rip off", "ripoff")),
    ("is_this_a_loan", ("is this a loan", "is it a loan", "a loan?", "consolidation loan")),
    ("credit_score", ("credit score", "my credit", "credit rating", "credit report")),
    ("cost_fees", ("how much does it cost", "what does it cost", "fee", "fees", "charge me",
                   "what's the catch", "how much do you charge", "price")),
    ("card_closure", ("close my card", "close my cards", "keep my card", "keep my cards",
                      "close the cards", "closing my cards", "keep one card")),
    ("cant_afford", ("can't afford", "cannot afford", "too much", "too expensive",
                     "don't have the money", "can't pay that")),
    ("call_me_later", ("call me later", "call back", "call me back", "busy right now",
                       "another time", "not a good time", "bad time", "call tomorrow")),
    ("send_in_writing", ("send me", "in writing", "email me", "mail me")),
    ("talk_to_bank_instead", ("talk to my bank", "call my bank", "my bank", "creditors myself")),
    ("already_enrolled", ("already enrolled", "already in a program", "already working with",
                          "already have someone")),
    ("dont_want_transfer", ("don't transfer", "don't want to talk to", "no specialist")),
    ("how_it_works", ("how does it work", "how does this work", "how would that work",
                      "what do you do", "how it works")),
    ("why_calling", ("why are you calling", "what is this about", "what's this about",
                     "what is this regarding", "why did you call")),
    ("who_are_you", ("who is this", "who are you", "what company", "who's calling",
                     "who do you work for", "what's your name")),
    ("not_interested", ("not interested", "no thanks", "no thank you", "leave me alone")),
)  # fmt: skip


_PATTERNS = tuple(
    (category, re.compile("|".join(rf"(?<![a-z]){re.escape(p)}(?![a-z])" for p in phrases)))
    for category, phrases in KEYWORDS
)


def keyword_category(utterance: str) -> str | None:
    """Whole-word phrase match, so "fee" does not fire on "feel"."""
    text = " ".join(utterance.lower().replace("\u2019", "'").split())
    if not text:
        return None
    for category, pattern in _PATTERNS:
        if pattern.search(text):
            return category
    return None


def _prompt(categories: Iterable[str]) -> str:
    return (
        "You label what a consumer said on a debt-relief screening call. Reply with JSON "
        '{"category": "<one of the labels>"} and nothing else. Labels: '
        + ", ".join(categories)
        + '. Use "other" when none fit.'
    )


async def groq_category(
    utterance: str,
    *,
    api_key: str,
    model: str,
    timeout_s: float,
    categories: tuple[str, ...] = CATEGORIES,
    client: httpx.AsyncClient | None = None,
) -> str:
    body = {
        "model": model,
        "temperature": 0,
        "max_tokens": 20,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": _prompt(categories)},
            {"role": "user", "content": utterance[:500]},
        ],
    }
    headers = {"Authorization": f"Bearer {api_key}"}
    try:
        if client is None:
            async with httpx.AsyncClient(timeout=timeout_s) as c:
                resp = await c.post(GROQ_URL, json=body, headers=headers)
        else:
            resp = await client.post(GROQ_URL, json=body, headers=headers, timeout=timeout_s)
        resp.raise_for_status()
        content = resp.json()["choices"][0]["message"]["content"]
        category = str(json.loads(content).get("category", "other"))
    except (httpx.HTTPError, KeyError, IndexError, ValueError, TypeError) as exc:
        log.warning("groq_classify_failed", error=type(exc).__name__)
        return "other"
    return category if category in categories else "other"
