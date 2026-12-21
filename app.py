"""Review screen: run the agent, then read, edit, approve and download drafts. Nothing is ever sent."""

import csv
import io
import tempfile
from dataclasses import replace
from pathlib import Path

import streamlit as st

from agent import pipeline
from agent.config import get_settings

SAMPLE_CSV = Path(__file__).resolve().parent / "sample_data" / "leads.csv"
MODELS = {"Haiku 5.5 (fast)": "claude-haiku-5-5", "Sonnet 5.5 (best writing)": "claude-sonnet-5-5"}
COLORS = {"high": "green", "medium": "orange", "low": "gray"}
EXPORT_FIELDS = ["name", "title", "company", "website", "email_subject", "email_body", "confidence"]

st.set_page_config(page_title="Lead follow-up agent", layout="wide")
settings = get_settings()

with st.sidebar:
    st.header("Leads")
    upload = st.file_uploader("Upload a CSV", type="csv", help="Columns: name, title, company, website, last_contact_note")
    use_sample = st.checkbox("Use sample data", value=True)
    models = list(MODELS.values())
    label = st.selectbox("Model", list(MODELS), index=models.index(settings.model) if settings.model in models else 0)
    if settings.demo_mode:
        st.info("Demo mode: replays a recorded run. No API calls and no key needed.")
    else:
        st.success("Live mode: drafts with the Claude API using your key from .env.")
    run_clicked = st.button("Run", type="primary", use_container_width=True)

st.title("Lead follow-up agent")
st.caption("Reads each lead's website, writes a short research note and a personal follow-up email, and waits for your approval.")

if run_clicked:
    if use_sample or upload is None:
        csv_path = SAMPLE_CSV
    else:
        with tempfile.NamedTemporaryFile("wb", suffix=".csv", delete=False) as tmp:
            tmp.write(upload.getvalue())
        csv_path = tmp.name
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
tiles[1].metric("Avg seconds per lead", f"{summary['avg_seconds_per_lead']:.1f}" if summary else "-")
tiles[2].metric("Total cost", f"${summary['total_cost_usd']:.3f}" if summary else "-")
tiles[3].metric("Minutes saved", f"{summary['minutes_saved']:.0f}" if summary else "-", help="Leads drafted x minutes per lead by hand, minus this run's time")
if summary and summary["mode"] == "demo":
    st.caption("Demo replay: costs come from the recorded live run. Nothing was spent now.")

if not result:
    st.info("Choose the sample data or upload a CSV, then press Run.")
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
            if st.checkbox("Approve", key=f"approve_{run_id}_{i}"):
                approved.append({**d.model_dump(include=set(EXPORT_FIELDS)), "email_subject": subject, "email_body": body})

    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=EXPORT_FIELDS)
    writer.writeheader()
    writer.writerows(approved)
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
