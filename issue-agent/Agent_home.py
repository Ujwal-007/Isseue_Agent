from pathlib import Path
import streamlit as st

from agent.runner import run_triage, split_output_and_diff

st.set_page_config(
    page_title="Issue Triage",
    page_icon="🛡️",
    layout="wide",
)

st.markdown(
    """
    <style>
      @import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500&family=Inter:wght@400;500;600&display=swap');

      html, body, .stApp {
        background: #111214;
        color: #e4e6eb;
        font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
      }
      .block-container {
        max-width: 860px;
        padding-top: 2.75rem;
        padding-bottom: 4rem;
      }

      /* Header */
      .triage-header {
        display: flex;
        align-items: baseline;
        justify-content: space-between;
        gap: 1rem;
        padding-bottom: 1rem;
        border-bottom: 1px solid #23262d;
        margin-bottom: 1.5rem;
      }
      .triage-title {
        font-size: 1.35rem;
        font-weight: 600;
        letter-spacing: -0.02em;
        color: #f4f5f7;
        margin: 0;
      }
      .triage-tag {
        font-family: 'IBM Plex Mono', monospace;
        font-size: 0.75rem;
        color: #7dd3a8;
        background: rgba(125, 211, 168, 0.08);
        border: 1px solid rgba(125, 211, 168, 0.22);
        padding: 0.2rem 0.55rem;
        border-radius: 999px;
        white-space: nowrap;
      }

      /* Form surface */
      [data-testid="stForm"] {
        background: #16181d;
        border: 1px solid #252932;
        border-radius: 12px;
        padding: 1.35rem 1.4rem 1.15rem;
      }
      [data-testid="stForm"] .stTextInput input {
        background: #101216 !important;
        border: 1px solid #2a2f3a !important;
        border-radius: 8px !important;
        color: #f0f2f5 !important;
        font-family: 'IBM Plex Mono', monospace;
        font-size: 0.85rem;
      }
      [data-testid="stForm"] .stTextInput input:focus {
        border-color: #7dd3a8 !important;
        box-shadow: none !important;
      }
      [data-testid="stFormSubmitButton"] button {
        background: #f0f2f5 !important;
        color: #111214 !important;
        border: none !important;
        border-radius: 8px !important;
        font-weight: 600 !important;
        padding: 0.5rem 1.15rem !important;
      }
      [data-testid="stFormSubmitButton"] button:hover {
        background: #ffffff !important;
      }

      /* Telemetry strip */
      .telemetry {
        display: flex;
        flex-wrap: wrap;
        gap: 0.5rem 1.5rem;
        padding: 0.9rem 0;
        margin: 1.5rem 0 1.25rem;
        border-top: 1px solid #23262d;
        border-bottom: 1px solid #23262d;
        font-family: 'IBM Plex Mono', monospace;
        font-size: 0.8rem;
        font-variant-numeric: tabular-nums;
      }
      .telemetry span { color: #8e95a2; }
      .telemetry strong { color: #eef0f4; font-weight: 500; }
      .telemetry .warn strong { color: #f2b866; }
      .telemetry .ok strong { color: #7dd3a8; }

      /* Reading measure */
      .report-prose {
        max-width: 68ch;
        line-height: 1.68;
      }
      .report-prose h2, .report-prose h3 {
        letter-spacing: -0.015em;
        margin-top: 1.5rem;
      }
    </style>
    """,
    unsafe_allow_html=True,
)

st.markdown(
    """
    <div class="triage-header">
      <h1 class="triage-title">Issue Triage</h1>
      <span class="triage-tag">read-only · local-first</span>
    </div>
    """,
    unsafe_allow_html=True,
)

with st.form("triage_form"):
    issue_url = st.text_input(
        "GitHub issue URL",
        placeholder="https://github.com/owner/repo/issues/123",
    )
    repo_input = st.text_input(
        "Local clone path (optional)",
        placeholder="Leave empty to use shallow clone cache",
    )
    c1, c2, c3 = st.columns([1, 1, 2])
    dry_run = c1.checkbox("Dry run", value=False)
    refresh_clone = c2.checkbox("Refresh cache", value=False)
    show_diff_default = c3.checkbox("Open patch tab when available", value=True)
    submitted = st.form_submit_button("Run triage")

if submitted:
    url = issue_url.strip()
    if not url:
        st.warning("Enter a GitHub issue URL to run triage.")
        st.stop()

    repo_path = Path(repo_input.strip()) if repo_input.strip() else None

    try:
        with st.spinner("Inspecting issue and local context..."):
            result = run_triage(
                url,
                repo_root=repo_path,
                dry_run=dry_run,
                refresh_clone=refresh_clone,
            )
    except Exception as exc:
        st.error(str(exc))
        st.stop()

    repo_source = "cache" if result.get("cloned_fallback") else "local"
    flags = int(result.get("injection_flags_count", 0) or 0)
    snippets = int(result.get("snippets_count", 0) or 0)
    diff_status = str(result.get("diff_status", "none"))
    targets = result.get("validated_targets") or []

    flag_cls = "warn" if flags > 0 else "ok"
    guard_cls = "warn" if diff_status.startswith("rejected") else "ok"

    st.markdown(
        f"""
        <div class="telemetry">
          <div><span>repo</span> <strong>{repo_source}</strong></div>
          <div class="{guard_cls}"><span>guard</span> <strong>{diff_status}</strong></div>
          <div><span>context</span> <strong>{snippets} snippets</strong></div>
          <div class="{flag_cls}"><span>flags</span> <strong>{flags}</strong></div>
          <div><span>targets</span> <strong>{", ".join(targets) if targets else "none"}</strong></div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    prose, diff_block = split_output_and_diff(result.get("output", ""))
    tab_report, tab_patch, tab_json = st.tabs(["Report", "Patch", "JSON"])

    with tab_report:
        st.markdown('<div class="report-prose">', unsafe_allow_html=True)
        st.markdown(prose or "_No report output returned._")
        st.markdown("</div>", unsafe_allow_html=True)

    with tab_patch:
        if diff_block:
            st.code(diff_block, language="diff")
        else:
            st.caption("No unified diff was included in this response.")

    with tab_json:
        st.json(result)

    if diff_block and show_diff_default:
        st.caption("Tip: switch to the **Patch** tab above to inspect the proposed diff.")