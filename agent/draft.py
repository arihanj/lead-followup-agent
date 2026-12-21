"""One Claude call per lead: research note plus follow-up email, validated and fact-checked."""

import re
from difflib import SequenceMatcher
from typing import Literal

import anthropic
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from agent import cache
from agent.config import Settings, get_settings
from agent.cost import cost_usd
from agent.fetch import FetchResult
from agent.prompts import OUTPUT_SCHEMA, RETRY_TEMPLATE, SYSTEM_PROMPT, build_user_prompt

# Haiku 5.5 and Sonnet 5.5 think by default and thinking counts toward max_tokens, so a tight cap
# risks cut-off JSON (it happened at 1,024 in a live run). Low effort keeps a normal reply near 450 tokens.
MAX_TOKENS = 4096
EFFORT = "low"
# No temperature: Haiku 5.5 and Sonnet 5.5 reject any non-default sampling value with a 400.
LEAD_FIELDS = ["name", "title", "company", "website", "last_contact_note"]
LIVE_KEY_EXTRAS = {"max_tokens": MAX_TOKENS, "effort": EFFORT, "schema": OUTPUT_SCHEMA}  # change any, re-ask
STORED_FIELDS = ("model", "text", "stop_reason", "input_tokens", "output_tokens")
ALLOWED_NUMBERS = {"15"}  # the 15-minute call ask
DASHES = ("\u2014", "\u2013")  # em dash, en dash
FUZZY_MATCH = 0.88


class ClaudeOutput(BaseModel):
    """Exactly what the model must return. Validators enforce the prompt's hard rules."""

    model_config = ConfigDict(extra="forbid")

    company_summary: str = Field(min_length=1)
    likely_pain_point: str = Field(min_length=1)
    email_subject: str = Field(min_length=1)
    email_body: str = Field(min_length=1)
    facts_used: list[str] = Field(min_length=1, max_length=6)
    confidence: Literal["low", "medium", "high"]

    @field_validator("facts_used")
    @classmethod
    def _facts_are_phrases(cls, v: list[str]) -> list[str]:
        short = [f for f in v if len(f.split()) < 3]
        if short:
            raise ValueError(f"each fact must be a 3 to 12 word phrase copied from the website; too short: {short}")
        return v

    @field_validator("email_subject")
    @classmethod
    def _subject_under_8_words(cls, v: str) -> str:
        if len(v.split()) >= 8:
            raise ValueError(f"email_subject must be under 8 words, got {len(v.split())}")
        return v

    @field_validator("email_body")
    @classmethod
    def _body_under_120_words(cls, v: str) -> str:
        if len(v.split()) >= 120:
            raise ValueError(f"email_body must be under 120 words, got {len(v.split())}")
        if not v.lstrip().startswith("Hi "):
            raise ValueError('email_body must start with "Hi <first name>,"')
        if re.search(r"https?://|www\.", v, re.IGNORECASE):
            raise ValueError("no links in the email body")
        return v

    @field_validator("email_subject", "email_body")
    @classmethod
    def _no_long_dashes(cls, v: str) -> str:
        if any(d in v for d in DASHES):
            raise ValueError("no em dashes or en dashes; use commas or full stops")
        if "!" in v:
            raise ValueError("no exclamation marks")
        return v


class LeadDraft(BaseModel):
    """One output row: the lead, its draft (or the reason there is none), and what it cost."""

    name: str = ""
    title: str = ""
    company: str = ""
    website: str = ""
    last_contact_note: str = ""
    company_summary: str = ""
    likely_pain_point: str = ""
    email_subject: str = ""
    email_body: str = ""
    facts_used: list[str] = []
    unverified_facts: list[str] = []
    confidence: str = ""  # low / medium / high, after the fact check
    error: str | None = None
    model: str = ""
    source: str = ""  # live, cache (no spend) or demo (replayed recording)
    attempts: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float | None = 0.0
    seconds: float = 0.0  # set by the pipeline: fetch plus draft


class NoDemoResponse(Exception):
    pass


def draft_for_lead(
    lead: dict, fetch_result: FetchResult, settings: Settings | None = None, client: anthropic.Anthropic | None = None
) -> LeadDraft:
    """Draft one lead. Never raises for bad sites, bad output or API errors: the row's `error` says what went wrong."""
    settings = settings or get_settings()
    row = LeadDraft(**{k: (lead.get(k) or "").strip() for k in LEAD_FIELDS})
    if not fetch_result.ok:
        row.error = f"Website: {fetch_result.error}"
        return row

    messages = [{"role": "user", "content": build_user_prompt(lead, fetch_result.text)}]
    replies = []  # cached only once they lead to a valid draft, so failures are never replayed
    for attempt in (1, 2):
        row.attempts = attempt
        try:
            reply = _respond(messages, settings, client)
        except NoDemoResponse:
            row.error = (
                "No recorded demo response for this lead. Demo mode replays the sample leads only; "
                "set DEMO_MODE=false and add an API key to draft new leads."
            )
            return row
        except anthropic.AuthenticationError:
            row.error = "API key was rejected. Check ANTHROPIC_API_KEY in .env."
            return row
        except anthropic.APIError as e:
            detail = str(getattr(e, "message", "") or "")[:200]
            row.error = f"API error: {type(e).__name__}" + (f" ({detail})" if detail else "")
            return row
        _add_usage(row, reply)
        replies.append(reply)
        if reply["stop_reason"] == "refusal":
            row.error = "The model declined to write this draft."
            return row
        if reply["stop_reason"] == "max_tokens":
            row.error = f"The reply was cut off at {MAX_TOKENS} tokens."
            return row
        try:
            output = ClaudeOutput.model_validate_json(reply["text"])
            break
        except ValidationError as e:
            problem = _short_error(e)
            if attempt == 2:
                row.error = f"Invalid model output after one retry: {problem}"
                return row
            messages = messages + [
                {"role": "assistant", "content": reply["text"] or "(empty response)"},
                {"role": "user", "content": RETRY_TEMPLATE.format(error=problem)},
            ]

    _save(replies, settings)
    row = row.model_copy(update=output.model_dump())
    # Facts may come from the site or from our own lead notes; anything else is treated as made up.
    known_text = "\n".join([fetch_result.text, row.name, row.title, row.company, row.last_contact_note])
    row.unverified_facts = unverified_facts(output.facts_used, known_text) + unverified_numbers(
        [output.company_summary, output.likely_pain_point, output.email_subject, output.email_body], known_text
    )
    if row.unverified_facts:
        row.confidence = "low"
    return row


def _respond(messages: list, settings: Settings, client: anthropic.Anthropic | None) -> dict:
    """Demo replay, else live cache, else a real API call. Returns the reply, where it came from, and its cache keys."""
    demo_key = cache.make_key(None, SYSTEM_PROMPT, messages)
    if settings.demo_mode:
        reply = cache.get(demo_key, cache.DEMO_DIR)
        if reply is None:
            raise NoDemoResponse
        return {**reply, "source": "demo", "_key": None, "_demo_key": demo_key}

    key = cache.make_key(settings.model, SYSTEM_PROMPT, messages, LIVE_KEY_EXTRAS)
    reply = cache.get(key, cache.LIVE_DIR)
    if reply is not None:
        return {**reply, "source": "cache", "_key": key, "_demo_key": demo_key}

    client = client or anthropic.Anthropic(api_key=settings.api_key)
    response = client.messages.create(
        model=settings.model,
        max_tokens=MAX_TOKENS,
        system=SYSTEM_PROMPT,
        messages=messages,
        output_config={"effort": EFFORT, "format": {"type": "json_schema", "schema": OUTPUT_SCHEMA}},
    )
    return {
        "model": settings.model,
        "text": next((b.text for b in response.content if b.type == "text"), ""),
        "stop_reason": response.stop_reason,
        "input_tokens": response.usage.input_tokens,
        "output_tokens": response.usage.output_tokens,
        "source": "live",
        "_key": key,
        "_demo_key": demo_key,
    }


def _save(replies: list[dict], settings: Settings) -> None:
    """Cache the replies that produced a valid draft (both legs of a retry, so replays follow the same path)."""
    for reply in replies:
        stored = {k: reply[k] for k in STORED_FIELDS}
        if reply["source"] == "live":
            cache.put(reply["_key"], stored, cache.LIVE_DIR)
        if settings.record_demo:
            cache.put(reply["_demo_key"], stored, cache.DEMO_DIR)


def _add_usage(row: LeadDraft, reply: dict) -> None:
    row.model, row.source = reply["model"], reply["source"]
    row.input_tokens += reply["input_tokens"]
    row.output_tokens += reply["output_tokens"]
    spent = 0.0 if reply["source"] == "cache" else cost_usd(reply["model"], reply["input_tokens"], reply["output_tokens"])
    row.cost_usd = None if spent is None or row.cost_usd is None else row.cost_usd + spent


def _short_error(e: ValidationError) -> str:
    return "; ".join(f"{'.'.join(map(str, err['loc'])) or 'json'}: {err['msg']}" for err in e.errors())[:600]


def unverified_facts(facts: list[str], source_text: str) -> list[str]:
    """Return the facts that do not appear in source_text (case, punctuation and small wording differences ignored)."""
    source = _normalize(source_text)
    return [fact for fact in facts if not _appears_in(_normalize(fact), source)]


def unverified_numbers(texts: list[str], source_text: str) -> list[str]:
    """Numbers written in the draft that appear nowhere in source_text (the 15-minute ask is allowed)."""
    source = set(_normalize(source_text).split())
    found = []
    for text in texts:
        for token in _normalize(text).split():
            if any(c.isdigit() for c in token) and token not in source and token not in ALLOWED_NUMBERS:
                found.append(f'"{token}" in the draft is not on the website')
    return list(dict.fromkeys(found))


def _normalize(text: str) -> str:
    text = re.sub(r"(?<=\d),(?=\d)", "", text)  # 1,800 -> 1800, so "800" cannot match part of it
    text = re.sub(r"(?<=\d)\.(?=\d)", "p", text)  # 2.5 -> 2p5, same reason
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text.lower()).split())


def _stem(word: str) -> str:
    return word[:-1] if len(word) > 3 and word.endswith("s") else word


def _appears_in(fact: str, source: str) -> bool:
    if not fact:
        return False
    if f" {fact} " in f" {source} ":
        return True
    words = source.split()
    if not {_stem(w) for w in fact.split()} <= {_stem(w) for w in words}:
        return False  # every word (numbers and names included) must be on the page
    n = len(fact.split())  # fuzzy matching only forgives order, plurals and dropped words
    numbers = {t for t in fact.split() if any(c.isdigit() for c in t)}  # and never moves a number between sentences
    windows = (words[i : i + n] for i in range(max(1, len(words) - n + 1)))
    return any(numbers <= set(w) and SequenceMatcher(None, fact, " ".join(w)).ratio() >= FUZZY_MATCH for w in windows)
