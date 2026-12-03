"""Label an objection or question with a category. This is Groq's only job (ADR-002).

Categories come from the pack (`pack.classifier`, schema v2). Two core categories live here and
always run first, whatever the pack says: `do_not_call` and `wrong_person`, so a pack can never
switch off a stop-calling request. Obvious phrasings are caught by keywords, so most objections
never wait on a model. Groq is asked only when no keyword matches; any failure or timeout returns
"other", never an exception.
"""

import json
import re
from collections.abc import Iterable, Sequence
from functools import lru_cache

import httpx
import structlog

from voice_orchestrator.contracts import Classifier

log = structlog.get_logger(__name__)

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"

# Core safety categories, checked before any pack category.
CORE_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("do_not_call", ("do not call", "don't call", "dont call", "stop calling", "remove me",
                     "take me off", "never call", "lose my number", "put me on your do not",
                     "unsubscribe")),
    ("wrong_person", ("wrong number", "wrong person", "no one by that name", "nobody by that name",
                      "doesn't live here", "does not live here", "doesn't work here",
                      "does not work here", "no longer works here")),
)  # fmt: skip

Patterns = tuple[tuple[str, re.Pattern[str]], ...]


def _compile(keywords: Iterable[tuple[str, Sequence[str]]]) -> Patterns:
    out = []
    for category, phrases in keywords:
        if phrases:
            alt = "|".join(rf"(?<![a-z]){re.escape(p.lower())}(?![a-z])" for p in phrases)
            out.append((category, re.compile(alt)))
    return tuple(out)


_CORE = _compile(CORE_KEYWORDS)


@lru_cache(maxsize=64)
def _pack_patterns(key: tuple[tuple[str, tuple[str, ...]], ...]) -> Patterns:
    return _compile(key)


def _key(classifier: Classifier) -> tuple[tuple[str, tuple[str, ...]], ...]:
    return tuple((c.id, tuple(c.phrases)) for c in classifier.categories)


_CURLY_APOSTROPHE = chr(0x2019)


def _normalise(utterance: str) -> str:
    return " ".join(utterance.lower().replace(_CURLY_APOSTROPHE, "'").split())


def keyword_category(utterance: str, classifier: Classifier | None = None) -> str | None:
    """Whole-word phrase match, so "fee" does not fire on "feel". Core categories first."""
    text = _normalise(utterance)
    if not text:
        return None
    patterns = _CORE if classifier is None else _CORE + _pack_patterns(_key(classifier))
    for category, pattern in patterns:
        if pattern.search(text):
            return category
    return None


def groq_prompt(classifier: Classifier) -> str:
    described = [
        f"{c.id} ({c.description})" if c.description else c.id for c in classifier.categories
    ]
    labels = ["do_not_call", "wrong_person", *described]
    return (
        f"You label what the person said on {classifier.context}. Reply with JSON "
        '{"category": "<one of the labels>"} and nothing else. Labels: '
        + ", ".join(labels)
        + '. Use "other" when none fit.'
    )


async def groq_category(
    utterance: str,
    *,
    classifier: Classifier,
    api_key: str,
    model: str,
    timeout_s: float,
    client: httpx.AsyncClient | None = None,
) -> str:
    body = {
        "model": model,
        "temperature": 0,
        "max_tokens": 20,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": groq_prompt(classifier)},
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
    return category if category in classifier.labels else "other"
