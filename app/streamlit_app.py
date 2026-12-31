"""Streamlit demo for the Contract & Agreement Risk Analyzer.

Run:  streamlit run app/streamlit_app.py
"""

from __future__ import annotations

import html
import json
import os
import sys
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from contract_risk import analyze_text  # noqa: E402
from contract_risk.classifier import CLAUSE_LABELS  # noqa: E402
from contract_risk.clause_model import TERMS  # noqa: E402
from contract_risk.llm import llm_available  # noqa: E402
from contract_risk.parser import ScannedPDFError, load_text  # noqa: E402
from contract_risk.redline import redline_docx  # noqa: E402
from contract_risk.report import to_markdown  # noqa: E402
from contract_risk.rules import CATEGORIES, KIND_LABELS  # noqa: E402

SAMPLES = ROOT / "data" / "samples"
SEVERITY_COLORS = {
    "critical": "#B42318", "high": "#E8590C", "medium": "#D9A400", "low": "#2E6FD8", "info": "#8A8F98",
}
LEVEL_COLORS = {"Critical": "#B42318", "High": "#E8590C", "Moderate": "#D9A400", "Low": "#2F9E44"}

st.set_page_config(page_title="Contract Risk Analyzer", page_icon="📄", layout="wide")
st.markdown(
    """
    <style>
      .block-container {padding-top: 2rem; max-width: 1250px;}
      .badge {display:inline-block; padding:2px 10px; border-radius:999px; color:white;
              font-size:0.75rem; font-weight:600; text-transform:uppercase; letter-spacing:.03em;}
      .finding {border:1px solid rgba(128,128,128,.25); border-left-width:6px; border-radius:8px;
                padding:14px 16px; margin-bottom:12px;}
      .finding h4 {margin:6px 0 2px 0; font-size:1.05rem;}
      .muted {color:#6b7280; font-size:.85rem;}
      .evidence {border-left:3px solid rgba(128,128,128,.4); padding:4px 10px; margin:8px 0;
                 font-style:italic;}
      mark {padding:0 2px; border-radius:3px;}
      .clause-text {line-height:1.6; font-size:.95rem;}
    </style>
    """,
    unsafe_allow_html=True,
)


def badge(severity: str) -> str:
    return f'<span class="badge" style="background:{SEVERITY_COLORS[severity]}">{severity}</span>'


def highlight(text: str, findings) -> str:
    """Escape clause text and wrap each finding's evidence sentence in <mark>."""
    out = html.escape(text)
    for f in sorted(findings, key=lambda f: f.severity.rank):
        if f.evidence:
            ev = html.escape(f.evidence)
            color = SEVERITY_COLORS[f.severity.value] + "33"
            out = out.replace(ev, f'<mark style="background:{color}" title="{html.escape(f.title)}">{ev}</mark>', 1)
    return out.replace("\n", "<br>")


def gauge(score: int, level: str) -> alt.LayerChart:
    data = pd.DataFrame({"part": ["score", "rest"], "value": [score, 100 - score]})
    arc = (
        alt.Chart(data)
        .mark_arc(innerRadius=62, outerRadius=88, cornerRadius=4)
        .encode(
            theta=alt.Theta("value:Q", stack=True),
            color=alt.Color("part:N", scale=alt.Scale(domain=["score", "rest"],
                            range=[LEVEL_COLORS[level], "#E5E7EB"]), legend=None),
            order=alt.Order("part:N", sort="descending"),
            tooltip=alt.value(None),
        )
    )
    label = alt.Chart(pd.DataFrame({"t": [str(score)]})).mark_text(
        fontSize=40, fontWeight="bold", dy=-6, color=LEVEL_COLORS[level]).encode(text="t:N")
    sub = alt.Chart(pd.DataFrame({"t": [f"{level} risk"]})).mark_text(
        fontSize=14, dy=24, color="#6b7280").encode(text="t:N")
    return (arc + label + sub).properties(width=200, height=200)


@st.cache_data(show_spinner="Reading the file (scanned pages take a few seconds each)...")
def read_upload(data: bytes, filename: str) -> str:
    return load_text(data, filename=filename)


# --- sidebar: input -------------------------------------------------------------------
with st.sidebar:
    st.header("📄 Contract input")
    source = st.radio("Source", ["Sample contract", "Upload file", "Paste text"], label_visibility="collapsed")
    text, name, original_docx = "", "", None
    if source == "Sample contract":
        options = {
            p.stem.replace("_", " ").title().replace("Saas", "SaaS").replace("Nda", "NDA").replace("Cnet", "CNET"): p
            for p in sorted(SAMPLES.glob("*.txt"))
        }
        default = list(options).index("Freelance Web Dev Risky") if "Freelance Web Dev Risky" in options else 0
        choice = st.selectbox("Choose a sample", list(options), index=default)
        text, name = load_text(options[choice]), choice
        if options[choice].stem.startswith("real_"):
            st.caption("Real 1998 contract from SEC filings, via the CUAD dataset (CC BY 4.0).")
        else:
            st.caption("Synthetic contract written for this demo.")
    elif source == "Upload file":
        upload = st.file_uploader("PDF, DOCX or TXT", type=["pdf", "docx", "txt", "md"])
        if upload:
            try:
                text, name = read_upload(upload.getvalue(), upload.name), upload.name
            except ScannedPDFError as exc:
                st.error(str(exc))
            if upload.name.lower().endswith(".docx"):
                original_docx = upload.getvalue()
    else:
        text = st.text_area("Paste contract text", height=260)
        name = "Pasted contract"

    st.divider()
    st.header("⚙️ Settings")
    jurisdiction = st.text_input("Your jurisdiction", "India",
                                 help="Contracts governed by another country's law are flagged. Leave empty to skip.")
    try:  # Streamlit Community Cloud: set ANTHROPIC_API_KEY under App settings > Secrets
        if "ANTHROPIC_API_KEY" in st.secrets and not os.getenv("ANTHROPIC_API_KEY"):
            os.environ["ANTHROPIC_API_KEY"] = st.secrets["ANTHROPIC_API_KEY"]
    except Exception:  # no secrets file configured
        pass
    api_key = st.text_input("Anthropic API key (optional)", type="password",
                            help="Enables the Claude review. Used only for this session.")
    if api_key:
        os.environ["ANTHROPIC_API_KEY"] = api_key
    use_llm = st.toggle("AI review with Claude", value=llm_available(), disabled=not llm_available())
    if not llm_available():
        st.caption("No API key found: using the offline rule-based summary.")

# --- main -----------------------------------------------------------------------------
st.title("Contract & Agreement Risk Analyzer")
st.caption("Explainable clause-by-clause risk review for freelancers, consultants and small businesses. "
           "Not legal advice.")

if not text.strip():
    st.info("Choose a sample, upload a contract or paste text in the sidebar to start.")
    st.stop()


@st.cache_data(show_spinner=False)
def run_analysis(text: str, jurisdiction: str, use_llm: bool):
    return analyze_text(text, use_llm=use_llm, home_jurisdiction=jurisdiction or None)


with st.spinner("Analyzing contract..." + (" (asking Claude)" if use_llm else "")):
    report = run_analysis(text, jurisdiction, use_llm)

score, e = report.score, report.entities
col_gauge, col_meta = st.columns([1, 3], vertical_alignment="center")
with col_gauge:
    st.altair_chart(gauge(score.score, score.level), use_container_width=False)
with col_meta:
    st.subheader(report.title.title() if report.title.isupper() else report.title)
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Issues found", len(report.findings))
    m2.metric("Critical + high", score.severity_counts["critical"] + score.severity_counts["high"])
    m3.metric("Payment window", f"{e.payment_days} days" if e.payment_days else "n/a")
    m4.metric("Governing law", e.governing_law or "n/a")
    st.markdown(
        f"**Type:** {KIND_LABELS.get(report.contract_kind, report.contract_kind)} &nbsp;·&nbsp; "
        f"**Parties:** {' / '.join(e.parties) or 'not detected'} &nbsp;·&nbsp; "
        f"**Date:** {e.effective_date or 'n/a'} &nbsp;·&nbsp; **Amounts:** {', '.join(e.amounts) or 'n/a'}"
    )
    if report.review:
        st.markdown(f"> {report.review.executive_summary}")
        if report.review.error:
            st.warning(f"AI review unavailable, showing rule-based summary: {report.review.error}")
        elif report.review.source != "rules":
            st.caption(f"AI summary by {report.review.source}")

tab_findings, tab_terms, tab_clauses, tab_chart, tab_negotiate, tab_export = st.tabs(
    ["🚩 Findings", "🔎 Key terms", "📑 Clause explorer", "📊 Risk breakdown", "🤝 Negotiation", "⬇️ Export"]
)

with tab_findings:
    severities = ["critical", "high", "medium", "low"]
    chosen = st.multiselect("Severity", severities, default=severities)
    shown = [f for f in report.findings if f.severity.value in chosen]
    if not shown:
        st.success("No issues at the selected severity levels.")
    for f in shown:
        redline = (f'<div class="muted" style="margin-top:6px"><b>Suggested wording:</b> '
                   f'{html.escape(f.suggested_redline)}</div>') if f.suggested_redline else ""
        evidence = f'<div class="evidence">"{html.escape(f.evidence)}"</div>' if f.evidence else ""
        st.markdown(
            f'<div class="finding" style="border-left-color:{SEVERITY_COLORS[f.severity.value]}">'
            f'{badge(f.severity.value)} <span class="muted">&nbsp;{html.escape(f.clause_label or "")} · '
            f'{CATEGORIES.get(f.category, f.category)}</span>'
            f"<h4>{html.escape(f.title)}</h4>{evidence}"
            f"<div><b>Why it matters:</b> {html.escape(f.explanation)}</div>"
            f'<div style="margin-top:4px"><b>What to ask for:</b> {html.escape(f.recommendation)}</div>'
            f"{redline}</div>",
            unsafe_allow_html=True,
        )

with tab_terms:
    located = {}
    for t in report.key_terms:
        located.setdefault(t.key, []).append(t)
    st.caption(f"A model trained on 408 real contracts looked for {len(TERMS)} terms and located {len(located)}. "
               "A located term isn't necessarily bad: use the question to check it.")
    for group in dict.fromkeys(t.group for t in TERMS):
        present = [t for t in TERMS if t.group == group and t.key in located]
        absent = [t.label for t in TERMS if t.group == group and t.key not in located]
        st.markdown(f"##### {group}")
        for term in present:
            hits = sorted(located[term.key], key=lambda t: -t.confidence)
            with st.expander(f"**{term.label}**  ·  {hits[0].clause_label}"
                             + (f"  ·  +{len(hits) - 1} more" if len(hits) > 1 else "")):
                st.markdown(f"**Check:** {term.question}")
                for hit in hits[:3]:
                    st.markdown(f'<div class="evidence">{html.escape(hit.passage)}</div>'
                                f'<div class="muted">{html.escape(hit.clause_label)} · '
                                f"{hit.confidence:.0%} confidence</div>", unsafe_allow_html=True)
        if absent:
            st.markdown(f'<div class="muted">Not found: {", ".join(absent)}</div>', unsafe_allow_html=True)

with tab_clauses:
    st.caption("Each clause is classified by type; sentences that triggered a rule are highlighted.")
    for clause in report.clauses:
        found = report.findings_for(clause.index)
        worst = max(found, key=lambda f: f.severity.rank).severity.value if found else None
        icon = {"critical": "🔴", "high": "🟠", "medium": "🟡", "low": "🔵"}.get(worst, "🟢")
        label = f"{icon} {clause.label}  ·  {CLAUSE_LABELS.get(clause.clause_type, clause.clause_type)}"
        with st.expander(label, expanded=bool(found) and worst in ("critical", "high")):
            st.markdown(f'<div class="clause-text">{highlight(clause.text, found)}</div>', unsafe_allow_html=True)
            if found:
                st.markdown(" ".join(badge(f.severity.value) + f" {html.escape(f.title)}" for f in found),
                            unsafe_allow_html=True)
            st.caption(f"Type confidence: {clause.type_confidence:.0%}")

with tab_chart:
    left, right = st.columns(2)
    cat_df = pd.DataFrame(
        [{"Category": CATEGORIES[k], "Points": v} for k, v in score.by_category.items() if v]
    )
    with left:
        st.markdown("**Risk points by category**")
        if cat_df.empty:
            st.success("No risk points.")
        else:
            st.altair_chart(
                alt.Chart(cat_df).mark_bar(cornerRadiusEnd=4, color="#E8590C").encode(
                    x=alt.X("Points:Q"), y=alt.Y("Category:N", sort="-x", title=None, axis=alt.Axis(labelLimit=220)),
                    tooltip=["Category", "Points"]).properties(height=280),
                use_container_width=True,
            )
    with right:
        st.markdown("**Findings by severity**")
        sev_df = pd.DataFrame([{"Severity": k, "Count": v} for k, v in score.severity_counts.items()
                               if k != "info"])
        st.altair_chart(
            alt.Chart(sev_df).mark_bar(cornerRadiusEnd=4).encode(
                x=alt.X("Severity:N", sort=["critical", "high", "medium", "low"], title=None),
                y="Count:Q",
                color=alt.Color("Severity:N", scale=alt.Scale(domain=list(SEVERITY_COLORS),
                                range=list(SEVERITY_COLORS.values())), legend=None),
                tooltip=["Severity", "Count"]).properties(height=280),
            use_container_width=True,
        )
    st.markdown("**Risk points per clause**")
    clause_df = pd.DataFrame([
        {"Clause": c.label, "Type": CLAUSE_LABELS.get(c.clause_type, c.clause_type),
         "Points": sum(f.severity.weight for f in report.findings_for(c.index)), "Order": c.index}
        for c in report.clauses
    ])
    st.altair_chart(
        alt.Chart(clause_df).mark_bar(cornerRadiusEnd=4, color="#2E6FD8").encode(
            x="Points:Q", y=alt.Y("Clause:N", sort=alt.SortField("Order"), title=None,
                                           axis=alt.Axis(labelLimit=320)),
            tooltip=["Clause", "Type", "Points"]).properties(height=max(200, 26 * len(clause_df))),
        use_container_width=True,
    )

with tab_negotiate:
    review = report.review
    if review and review.negotiation_points:
        st.markdown("Send these points to the other side, most important first:")
        for i, p in enumerate(review.negotiation_points, 1):
            st.markdown(f"**{i}. {p['point']}**")
            st.code(p["suggested_wording"], language=None, wrap_lines=True)
    else:
        st.success("Nothing to negotiate: no one-sided terms were found.")
    if review and review.additional_risks:
        st.markdown("#### Additional risks spotted by Claude")
        for r in review.additional_risks:
            st.markdown(f"{badge(r['severity'])} **{html.escape(r['issue'])}** ({html.escape(r['clause'])})",
                        unsafe_allow_html=True)
            st.caption(f'"{r["evidence"]}"')

with tab_export:
    st.markdown("Download the full report to share with a client, lawyer or teammate.")
    stem = Path(name).stem.replace(" ", "_").lower() or "contract"
    redlined, counts = redline_docx(report, original_docx)
    st.download_button("Word file with tracked changes (.docx)", redlined, type="primary",
                       file_name=f"{stem}_redline.docx", use_container_width=True,
                       mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    st.caption(f"{counts['replaced']} risky sentence(s) replaced and {counts['added'] + counts['unplaced']} "
               "proposed term(s) added, all as tracked changes the other side can accept or reject. "
               + ("Edits are made in your original file." if original_docx else
                  "Upload a .docx to get the edits inside your original file."))
    c1, c2 = st.columns(2)
    c1.download_button("Markdown report", to_markdown(report), file_name=f"{stem}_risk_report.md",
                       mime="text/markdown", use_container_width=True)
    c2.download_button("JSON (for pipelines)", json.dumps(report.to_dict(), indent=2, ensure_ascii=False),
                       file_name=f"{stem}_risk_report.json", mime="application/json",
                       use_container_width=True)
    with st.expander("Preview Markdown"):
        st.markdown(to_markdown(report))
