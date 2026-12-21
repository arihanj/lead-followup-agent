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

# The spec said 600. Haiku 5.5 and Sonnet 5.5 think by default and thinking counts toward the cap,
# so 600 risks cut-off JSON. Low effort keeps actual output near the ~350-token estimate.
MAX_TOKENS = 1024
EFFORT = "low"
# No temperature: Haiku 5.5 and Sonnet 5.5 reject any non-default sampling value with a 400.
LEAD_FIELDS = ["name", "title", "company", "website", "last_contact_note"]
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

    @field_validator("email_subject")
    @classmethod
    def _subject_under_8_words(cls, v: str) -> str:
        if len(v.split()) >= 8:
            raise ValueError(f"email_subject must be under 8 words, got {len(v.split())}")
        return v

    @field_validator("email_body")
    @classmethod
    def _body_under_120_words(cls, v: str) -> str:
        if len(v.split()) > 120:
            raise ValueError(f"email_body must be under 120 words, got {len(v.split())}")
        return v

    @field_validator("email_subject", "email_body")
    @classmethod
    def _no_long_dashes(cls, v: str) -> str:
        if any(d in v for d in DASHES):
            raise ValueError("no em dashes or en dashes; use commas or full stops")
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
            row.error = f"API error: {type(e).__name__}"
            return row
        _add_usage(row, reply)
        if reply["stop_reason"] == "refusal":
            row.error = "The model declined to write this draft."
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

    row = row.model_copy(update=output.model_dump())
    # Facts may come from the site or from our own lead notes; anything else is treated as made up.
    known_text = "\n".join([fetch_result.text] + [row.company, row.last_contact_note])
    row.unverified_facts = unverified_facts(output.facts_used, known_text)
    if row.unverified_facts:
        row.confidence = "low"
    return row


def _respond(messages: list, settings: Settings, client: anthropic.Anthropic | None) -> dict:
    """Demo replay, else live cache, else a real API call. Returns the reply plus where it came from."""
    demo_key = cache.make_key(None, SYSTEM_PROMPT, messages)
    if settings.demo_mode:
        reply = cache.get(demo_key, cache.DEMO_DIR)
        if reply is None:
            raise NoDemoResponse
        return {**reply, "source": "demo"}

    key = cache.make_key(settings.model, SYSTEM_PROMPT, messages)
    reply, source = cache.get(key, cache.LIVE_DIR), "cache"
    if reply is None:
        client = client or anthropic.Anthropic(api_key=settings.api_key)
        response = client.messages.create(
            model=settings.model,
            max_tokens=MAX_TOKENS,
            system=SYSTEM_PROMPT,
            messages=messages,
            output_config={"effort": EFFORT, "format": {"type": "json_schema", "schema": OUTPUT_SCHEMA}},
        )
        reply, source = {
            "model": settings.model,
            "text": next((b.text for b in response.content if b.type == "text"), ""),
            "stop_reason": response.stop_reason,
            "input_tokens": response.usage.input_tokens,
            "output_tokens": response.usage.output_tokens,
        }, "live"
        if reply["stop_reason"] != "refusal":  # a refusal may be transient: do not pin it
            cache.put(key, reply, cache.LIVE_DIR)
    if settings.record_demo:
        cache.put(demo_key, reply, cache.DEMO_DIR)
    return {**reply, "source": source}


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


def _normalize(text: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text.lower()).split())


def _appears_in(fact: str, source: str) -> bool:
    if not fact:
        return False
    if f" {fact} " in f" {source} ":
        return True
    words = source.split()
    if not set(re.findall(r"\d+", fact)) <= set(words):  # a changed number is never a "small difference"
        return False
    n = len(fact.split())
    windows = (" ".join(words[i : i + n]) for i in range(max(1, len(words) - n + 1)))
    return any(SequenceMatcher(None, fact, w).ratio() >= FUZZY_MATCH for w in windows)
