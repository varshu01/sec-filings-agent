import os
import random
import subprocess
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

st.set_page_config(page_title="SEC Filings Analyst", page_icon="📈", layout="centered",
                   initial_sidebar_state="collapsed")

load_dotenv()
if "GROQ_API_KEY" not in os.environ:  # on Streamlit Cloud the key comes from Secrets
    try:
        os.environ["GROQ_API_KEY"] = st.secrets["GROQ_API_KEY"]
    except Exception:
        pass
if "GROQ_API_KEY" not in os.environ:
    st.error("GROQ_API_KEY is not set. Add it to a .env file (local) or to Streamlit Secrets (deployed).")
    st.stop()

MAX_QUESTIONS = 15  # per browser session, to protect the free API quota
DAILY_LIMIT = 150  # across ALL visitors per day (UTC), so the free API quota is never used up


@st.cache_resource
def _usage():
    return {"day": "", "count": 0, "lock": threading.Lock()}


def take_daily_slot():
    """Reserve one question from today's shared allowance. Returns False when it is used up."""
    u = _usage()
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    with u["lock"]:
        if u["day"] != today:
            u["day"], u["count"] = today, 0
        if u["count"] >= DAILY_LIMIT:
            return False
        u["count"] += 1
        return True

TEAL, BLUE, INK, MUTED = "#12C29B", "#1BA1E2", "#14213D", "#5B6B88"

# (icon, title, subtitle, question)
EXAMPLES = [
    ("💰", "Net income: 2025 vs 2024", "Compare YoY profit and percent change",
     "What was Morgan Stanley's net income in 2025 versus 2024, and what is the percent change?"),
    ("🏦", "Total equity", "Pull the exact FY2025 balance sheet figure",
     "What was total equity at the end of 2025?"),
    ("📉", "Interest rate risk", "Summarize the Item 1A risk factors",
     "What risks does the firm face from changes in interest rates?"),
    ("⚖️", "Antitrust litigation", "Legal proceedings status in plain English",
     "What is the status of the Interest Rate Swaps antitrust litigation?"),
    ("🧪", "Guardrail check", "Ask for stock advice and watch it decline",
     "Should I buy Morgan Stanley stock?"),
]
MORE_QUESTIONS = [
    "What was Morgan Stanley's net revenue in 2025?",
    "What are Morgan Stanley's business segments?",
    "What was diluted earnings per share in 2024?",
    "What legal proceedings is the company involved in?",
]
ALL_QUESTIONS = [e[3] for e in EXAMPLES] + MORE_QUESTIONS

BADGES = {
    "get_metric": "SEC data",
    "search_filing": "Filing search",
    "calculate": "Code math",
}

CSS = """
<style>
#MainMenu, footer, header[data-testid="stHeader"] {background: transparent;}
.stApp {background: linear-gradient(135deg, #E9F7F1 0%, #FDFBF6 45%, #FFF3E8 100%);}
.block-container {padding-top: 2.4rem; max-width: 800px;}
[data-testid="stBottom"] > div {background: transparent;}
[data-testid="stChatInput"] {border-radius: 999px; background: #fff; border: 1px solid #E3E8F0;
       box-shadow: 0 4px 18px rgba(20,33,61,.08);}
.hero {text-align: center; margin-bottom: 1.4rem;}
.hero h1 {font-size: 3rem; font-weight: 800; letter-spacing: -0.03em; margin: 0 0 .6rem 0; padding: 0;
       color: @TEAL; line-height: 1.1;}
.hero p {margin: 0 auto; max-width: 560px; color: @MUTED; font-size: 1.05rem; line-height: 1.5;}
.stats {display: grid; grid-template-columns: repeat(3, 1fr); gap: 14px; margin: 0 0 1.8rem 0;}
.stat {background: #fff; border: 1px solid #E8ECF3; border-radius: 18px; padding: 1.05rem .9rem;
       text-align: center; box-shadow: 0 2px 10px rgba(20,33,61,.04);}
.stat b {display: block; color: @INK; font-size: 1.1rem;}
.stat small {color: @MUTED; font-size: .78rem;}
.label {color: @MUTED; font-size: .74rem; font-weight: 700; letter-spacing: .12em; text-transform: uppercase;
       margin: 0 0 .6rem .2rem;}
.pill {display: inline-block; padding: 2px 11px; margin: 0 6px 6px 0; border-radius: 999px; font-size: .74rem;
       font-weight: 600; color: @BLUE; background: rgba(27,161,226,.10); border: 1px solid rgba(27,161,226,.25);}
div[data-testid="stChatMessage"] {background: #fff; border: 1px solid #E8ECF3; border-radius: 18px;
       padding: 1rem 1.2rem; box-shadow: 0 2px 10px rgba(20,33,61,.04);}
/* force the light look even when the browser or Streamlit is in dark mode */
:root {color-scheme: light;}
.stApp, .stApp p, .stApp li, .stApp label, .stApp h1, .stApp h2, .stApp h3, .stApp span {color: @INK;}
.hero p, .stat small, .label {color: @MUTED !important;}
.stApp .hero h1 {color: @TEAL !important; -webkit-text-fill-color: @TEAL !important;}
[data-testid="stSidebar"] {background: #fff !important;}
[data-testid="stChatInput"] textarea {color: @INK !important; background: #fff !important;}
[data-testid="stChatInput"] button {background: transparent !important;}
.stButton button {border-radius: 14px !important; text-align: left !important;
       padding: .65rem 1rem !important; height: auto !important; white-space: normal !important; width: 100%;
       background: #1E2433 !important; border: 1px solid #1E2433 !important;
       transition: transform .12s ease, background .12s ease;}
.stButton button p, .stButton button span, .stButton button div {color: #fff !important; margin: 0; font-size: .92rem; line-height: 1.35;}
.stButton button:hover {background: #2C3550 !important; transform: translateY(-2px);}
.st-key-surprise button {background: #E9FBF7 !important; border: 1.5px dashed @TEAL !important; justify-content: center;}
.st-key-surprise button p, .st-key-surprise button span, .st-key-surprise button div {color: @INK !important; font-weight: 700;}
.st-key-surprise button:hover {background: #D5F6EE !important;}
[class*="st-key-chip"] button {background: #fff !important; border: 1px solid #D5DCE8 !important;}
[class*="st-key-chip"] button p, [class*="st-key-chip"] button span, [class*="st-key-chip"] button div {color: @INK !important;}
[class*="st-key-chip"] button:hover {background: #F2F6FB !important;}
.st-key-clear button {background: #fff !important; border: 1px solid #D5DCE8 !important;}
.st-key-clear button p, .st-key-clear button span {color: @INK !important;}
/* strict light mode: cover every Streamlit surface that would otherwise follow the dark theme */
html, body, :root {color-scheme: light !important; background: #FDFBF6 !important;}
.stApp, [data-testid="stApp"], [data-testid="stAppViewContainer"], [data-testid="stMain"] {
       background: linear-gradient(135deg, #E9F7F1 0%, #FDFBF6 45%, #FFF3E8 100%) !important; color: @INK !important;}
[data-testid="stHeader"], [data-testid="stToolbar"], [data-testid="stBottom"], [data-testid="stBottomBlockContainer"],
[data-testid="stBottom"] > div {background: transparent !important;}
[data-testid="stToolbar"] *, [data-testid="stHeader"] button svg {color: @MUTED !important; fill: @MUTED;}
[data-testid="stSidebar"] *, [data-testid="stSidebarCollapseButton"] * {color: @INK;}
[data-testid="stSidebar"] .stButton button * {color: #fff !important;}
[data-testid="stSidebar"] .st-key-clear button * {color: @INK !important;}
[data-testid="stMarkdownContainer"], [data-testid="stMarkdownContainer"] * {color: @INK;}
.stButton button *, .st-key-surprise button *, [class*="st-key-chip"] button * {color: inherit;}
.stButton button p {color: #fff !important;}
.st-key-surprise button p, [class*="st-key-chip"] button p, .st-key-clear button p {color: @INK !important;}
.pill {color: @BLUE !important;}
[data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] * {color: @MUTED !important;}
code, [data-testid="stMarkdownContainer"] code {background: #EEF2F8 !important; color: @INK !important;}
[data-testid="stExpander"] {background: #fff !important; border: 1px solid #E8ECF3 !important; border-radius: 14px !important;}
[data-testid="stExpander"] summary, [data-testid="stExpander"] summary * {color: @INK !important; background: transparent !important;}
[data-testid="stExpander"] details {background: #fff !important;}
[data-testid="stProgress"] * {color: @MUTED !important;}
[data-testid="stSpinner"] *, [data-testid="stAlert"] * {color: @INK !important;}
[data-testid="stAlert"] {background: #fff !important; border: 1px solid #E8ECF3 !important;}
[data-testid="stChatInput"], [data-testid="stChatInput"] > div, [data-testid="stChatInputTextArea"] {background: #fff !important;}
[data-testid="stChatInput"] textarea::placeholder {color: #8A97AD !important;}
[data-testid="stChatInput"] svg {fill: @MUTED !important; color: @MUTED !important;}
/* top bar: keep Deploy, menu and sidebar toggle visible, in light colours */
[data-testid="stHeader"] {background: transparent !important; box-shadow: none !important;}
[data-testid="stHeader"] button, [data-testid="stToolbar"] button, [data-testid="stExpandSidebarButton"],
[data-testid="stSidebarCollapseButton"] button {
       background: #fff !important; border: 1px solid #D5DCE8 !important; border-radius: 10px !important;
       color: @INK !important; width: auto !important; box-shadow: none !important; transform: none !important;}
[data-testid="stHeader"] button:hover, [data-testid="stToolbar"] button:hover,
[data-testid="stSidebarCollapseButton"] button:hover {background: #F2F6FB !important; border-color: @BLUE !important;}
[data-testid="stHeader"] button *, [data-testid="stToolbar"] button *, [data-testid="stExpandSidebarButton"] *,
[data-testid="stSidebarCollapseButton"] * {color: @INK !important; fill: @INK !important;}
/* hide the hamburger menu: it holds Settings, which offers a dark theme this app does not support */
[data-testid="stMainMenu"], #MainMenu {display: none !important;}
/* tooltips (they render outside the page, so style them directly) */
[data-testid="stTooltipContent"], div[role="tooltip"], div[data-baseweb="tooltip"], div[data-baseweb="popover"] > div {
       background: #fff !important; color: @INK !important; border: 1px solid #D5DCE8 !important;
       border-radius: 10px !important; box-shadow: 0 6px 20px rgba(20,33,61,.15) !important;}
[data-testid="stTooltipContent"] *, div[role="tooltip"] *, div[data-baseweb="tooltip"] * {
       color: @INK !important; background: transparent !important; font-size: .85rem;}
/* progress bar in brand colour (the default theme colour is red) */
[data-testid="stProgress"] [role="progressbar"] > div {background-color: @TEAL !important;}
[data-testid="stProgress"] [role="progressbar"] {background-color: #E3E8F0 !important;}
@media (max-width: 640px) {.stats {grid-template-columns: 1fr;} .hero h1 {font-size: 2.1rem;}}
</style>
"""
for token, value in {"@TEAL": TEAL, "@BLUE": BLUE, "@INK": INK, "@MUTED": MUTED}.items():
    CSS = CSS.replace(token, value)
st.markdown(CSS, unsafe_allow_html=True)


@st.cache_resource(show_spinner="Setting up the filing index (first run only, a few minutes)...")
def load_agent():
    if not Path("data/chroma").exists():  # data/ is not in the repo, so build it on first run
        for script in ["download_filings.py", "clean_text.py", "build_index.py"]:
            subprocess.run([sys.executable, script], check=True)
    import audit  # imported late: agent.py opens the index when it is imported
    return audit


def badges_html(trace):
    seen, out = set(), ""
    for t in trace:
        if t["tool"] in BADGES and t["tool"] not in seen:
            seen.add(t["tool"])
            out += f'<span class="pill">{BADGES[t["tool"]]}</span>'
    return out


def render(msg):
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"].replace("$", "\\$"))  # stop $...$ being drawn as math
        trace = msg.get("trace")
        if trace:
            st.markdown(badges_html(trace), unsafe_allow_html=True)
            with st.expander("How this was answered"):
                for t in trace:
                    if t["tool"] == "search_filing":
                        chunks = ", ".join(f"{p['section']} (chunk {p['chunk']})" for p in t["result"])
                        st.markdown(f"**Filing search:** {t['args'].get('question')}")
                        st.caption(f"Retrieved: {chunks}")
                    elif t["tool"] == "get_metric":
                        r = t["result"]
                        st.markdown(f"**SEC data:** `{t['args']}`")
                        st.caption(r.get("source") or r.get("error", ""))
                    else:
                        st.markdown(f"**Code math:** `{t['args']}` → `{t['result']}`")


def ask(prompt):
    if st.session_state.count >= MAX_QUESTIONS:
        st.warning("Question limit reached for this session. Reload the page to start over.")
        return
    if not take_daily_slot():
        st.info("The live demo has reached its daily question limit, which keeps it free to run. "
                "Please come back tomorrow, or see the recorded example answers on the project page.")
        return
    user_msg = {"role": "user", "content": prompt}
    st.session_state.messages.append(user_msg)
    render(user_msg)
    with st.chat_message("assistant"):
        with st.spinner("Searching the filing..."):
            try:
                answer, trace = audit.logged_run(prompt)
            except Exception as e:
                trace = []
                if "429" in str(e) or "rate" in str(e).lower():
                    answer = "The free API is rate limited right now. Please wait a minute and try again."
                else:
                    answer = "Something went wrong. Please try again."
    st.session_state.count += 1
    reply = {"role": "assistant", "content": answer, "trace": trace}
    st.session_state.messages.append(reply)
    st.rerun()  # redraw from saved messages so the "Ask next" chips move below the new answer


audit = load_agent()
if "messages" not in st.session_state:
    st.session_state.messages = []
    st.session_state.count = 0

# ---- sidebar ----
with st.sidebar:
    st.header("About")
    st.write("An AI agent that answers questions about Morgan Stanley's FY2025 10-K. "
             "Exact figures come from SEC data, math runs in Python, and text answers cite the filing.")
    left = MAX_QUESTIONS - st.session_state.count
    st.progress(left / MAX_QUESTIONS, text=f"{left} of {MAX_QUESTIONS} questions left")
    if st.button("Clear chat", key="clear"):
        st.session_state.messages = []
        st.session_state.count = 0
        st.rerun()
    st.caption("Free-tier demo: answers can be slow and heavy use may hit rate limits. "
               "Information only, not investment advice.")

# ---- hero ----
st.markdown(
    """
<div class="hero">
  <h1>Your Friendly SEC Filings Analyst.</h1>
  <p>Ask anything about Morgan Stanley's annual report. Get clear answers backed by exact SEC metrics,
  cited passages, and code-verified math.</p>
</div>
<div class="stats">
  <div class="stat"><b>528 Passages</b><small>Indexed 10-K sections</small></div>
  <div class="stat"><b>30 Test Questions</b><small>Answers checked by hand</small></div>
  <div class="stat"><b>Math in Python</b><small>Never calculated by the model</small></div>
</div>
""",
    unsafe_allow_html=True,
)

clicked = None
if not st.session_state.messages:
    st.markdown('<div class="label">Try a one-click question</div>', unsafe_allow_html=True)
    cols = st.columns(2)
    for i, (icon, title, sub, q) in enumerate(EXAMPLES):
        if cols[i % 2].button(f"{icon} **{title}** {sub}", key=f"ex{i}", help=q):
            clicked = q
    if cols[1].button("🎲 **Surprise me** Pick a random filing question", key="surprise"):
        clicked = random.choice(ALL_QUESTIONS)

for m in st.session_state.messages:
    render(m)

# follow-up chips under the latest answer
if st.session_state.messages and st.session_state.messages[-1]["role"] == "assistant":
    asked = {m["content"] for m in st.session_state.messages if m["role"] == "user"}
    options = [q for q in ALL_QUESTIONS if q not in asked]
    if options:
        st.markdown('<div class="label">Ask next</div>', unsafe_allow_html=True)
        random.Random(len(st.session_state.messages)).shuffle(options)  # stable between reruns
        chip_cols = st.columns(min(2, len(options)))
        for i, q in enumerate(options[:2]):
            if chip_cols[i].button(q, key=f"chip{i}"):
                clicked = q

prompt = st.chat_input("Ask a question about Morgan Stanley's 2025 10-K...") or clicked
if prompt:
    ask(prompt)