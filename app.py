"""Review screen: run the agent, then read, edit, approve and download drafts. Nothing is ever sent."""

import csv
import io
import os
import tempfile
from dataclasses import replace
from pathlib import Path

import streamlit as st

from agent import pipeline
from agent.config import get_settings
from agent.cost import CONFIRM_OVER_LEADS, estimate_run_usd

SAMPLE_CSV = Path(__file__).resolve().parent / "sample_data" / "leads.csv"
MODELS = {"Haiku 5.5 (fast)": "claude-haiku-5-5", "Sonnet 5.5 (best writing)": "claude-sonnet-5-5"}
COLORS = {"high": "green", "medium": "orange", "low": "gray"}
EXPORT_FIELDS = ["name", "title", "company", "website", "email_subject", "email_body", "confidence"]

st.set_page_config(page_title="Lead follow-up agent", layout="wide")
settings = get_settings()
MODELS.setdefault(settings.model, settings.model)  # ANTHROPIC_MODEL is always one of the choices

with st.sidebar:
    st.header("Leads")
    upload = st.file_uploader("Upload a CSV", type="csv", help="Columns: name, title, company, website, last_contact_note")
    models = list(MODELS.values())
    label = st.selectbox(
        "Model",
        list(MODELS),
        index=models.index(settings.model) if settings.model in models else 0,
        disabled=settings.demo_mode,
        help="Demo mode replays the recorded run, whatever model is picked." if settings.demo_mode else None,
    )
    if settings.demo_mode:
        st.info("Demo mode: replays a recorded run. No API calls and no key needed.")
    else:
        st.success("Live mode: drafts with the Claude API using your key from .env.")

    if upload is None:
        csv_path = SAMPLE_CSV
        st.caption("No file uploaded: using the 15 sample leads.")
    else:
        if "upload_path" not in st.session_state:  # one temp file per browser session, rewritten on each rerun
            fd, st.session_state.upload_path = tempfile.mkstemp(suffix=".csv")
            os.close(fd)
        Path(st.session_state.upload_path).write_bytes(upload.getvalue())
        csv_path = st.session_state.upload_path
        if settings.demo_mode:
            st.warning("Demo mode only replays the sample leads. Set DEMO_MODE=false in .env to draft your own.")
    try:
        n_leads = len(pipeline.read_leads(csv_path))
    except (ValueError, UnicodeDecodeError) as err:
        n_leads = 0
        st.error(f"Can't read that CSV: {err}")
    needs_ok = not settings.demo_mode and n_leads > CONFIRM_OVER_LEADS
    if needs_ok:
        estimate = estimate_run_usd(MODELS[label], n_leads)
        shown = f"about ${estimate:.2f}" if estimate is not None else "unknown (model not in pricing.yaml)"
        st.warning(f"{n_leads} leads. Estimated cost on this model: {shown}.")
    confirmed = st.checkbox("Run anyway", value=False) if needs_ok else True
    run_clicked = st.button("Run", type="primary", use_container_width=True, disabled=not (n_leads and confirmed))

st.title("Lead follow-up agent")
st.caption("Reads each lead's website, writes a short research note and a personal follow-up email, and waits for your approval.")

if run_clicked:
    with st.status("Drafting follow-ups...", expanded=True) as status:
        bar = st.progress(0.0)
        try:
            result = pipeline.run(
                csv_path,
                progress_cb=lambda done, total, d: bar.progress(done / total, text=f"{done} of {total}: {d.company}"),
                settings=replace(settings, model=MODELS[label]),
            )
        except ValueError as err:
            status.update(label=str(err), state="error")
            st.stop()
        s = result.summary
        status.update(label=f"Done: {s['drafted']} of {s['leads']} leads drafted", state="complete", expanded=False)
    st.session_state.result = result
    st.session_state.run_id = st.session_state.get("run_id", 0) + 1  # fresh widget keys for every run

result = st.session_state.get("result")
summary = result.summary if result else None
tiles = st.columns(4)
tiles[0].metric("Leads", f"{summary['drafted']} of {summary['leads']}" if summary else "-", help="Drafted / in the file")
tiles[1].metric("Avg seconds per lead", pipeline._num(summary["avg_seconds_per_lead"], ".1f") if summary else "-")
tiles[2].metric("Total cost", pipeline._money(summary["total_cost_usd"], ".3f") if summary else "-")
tiles[3].metric(
    "Minutes saved (est.)",
    pipeline._num(summary["minutes_saved"], ".0f") if summary else "-",
    help=f"Estimate: leads drafted x {settings.minutes_per_lead_by_hand} minutes each by hand, minus this run's time. "
    "Leaves out the time you spend reviewing.",
)
if summary and summary["mode"] == "demo":
    st.caption("Demo replay: cost and timing come from the recorded live run. Nothing was spent now.")

if not result:
    st.info("Press Run to draft the sample leads, or upload your own CSV first.")
else:
    run_id = st.session_state.run_id
    approved = []
    for i, d in enumerate(result.drafts):
        status_text = f":{COLORS.get(d.confidence, 'gray')}[{d.confidence}]" if not d.error else ":red[not drafted]"
        with st.expander(f"**{d.company}**  ·  {d.name}, {d.title}  ·  {status_text}"):
            if d.error:
                st.error(d.error)
                continue
            st.badge(f"{d.confidence} confidence", color=COLORS.get(d.confidence, "gray"))
            st.markdown(f"**Summary.** {d.company_summary}")
            st.markdown(f"**Likely pain point.** {d.likely_pain_point}")
            subject = st.text_input("Subject", value=d.email_subject, key=f"subject_{run_id}_{i}")
            body = st.text_area("Email", value=d.email_body, height=230, key=f"body_{run_id}_{i}")
            st.markdown("**Facts used**")
            for fact in d.facts_used:
                st.markdown(f"- {fact}" + ("  :red[(not found on the site)]" if fact in d.unverified_facts else ""))
            for problem in [u for u in d.unverified_facts if u not in d.facts_used]:
                st.markdown(f":red[{problem}]")
            if st.checkbox("Approve", key=f"approve_{run_id}_{i}"):
                approved.append({**d.model_dump(include=set(EXPORT_FIELDS)), "email_subject": subject, "email_body": body})

    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=EXPORT_FIELDS)
    writer.writeheader()
    writer.writerows([{k: pipeline.csv_safe(v) for k, v in row.items()} for row in approved])
    st.download_button(
        f"Download approved drafts (CSV, {len(approved)})",
        buffer.getvalue().encode("utf-8"),
        file_name="approved_drafts.csv",
        mime="text/csv",
        disabled=not approved,
        type="primary",
    )

st.divider()
st.caption("Drafts only. Nothing is sent.")
