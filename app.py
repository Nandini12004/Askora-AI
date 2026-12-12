import html
from hashlib import sha256
from queue import Empty, Queue
import re
from threading import Event
from string import Template

import streamlit as st

from utils.pdf_processor import (
    MAX_BATCH_SIZE_BYTES,
    MAX_FILE_SIZE_BYTES,
    MAX_FILE_SIZE_MB,
    MAX_PDF_PAGES,
    MAX_PROCESSING_SECONDS,
)
from utils.processing_jobs import submit_pdf_processing
from utils.retriever import TfidfRetriever
from utils.study_analyzer import analyze_document
from utils.text_chunker import chunk_documents


MAX_DOCUMENTS = 10
STUDY_ANALYSIS_VERSION = 3
NAV_ITEMS = [
    ("Dashboard", "⌂"),
    ("Upload documents", "⇧"),
    ("Chat with PDF", "◉"),
    ("Summarize", "▤"),
    ("Settings", "⚙"),
]


st.set_page_config(
    page_title="Askora AI",
    page_icon="📚",
    layout="wide",
    initial_sidebar_state="expanded",
)

if "documents" not in st.session_state:
    st.session_state.documents = []
if "questions_asked" not in st.session_state:
    st.session_state.questions_asked = 0
if "theme_mode" not in st.session_state:
    st.session_state.theme_mode = "Dark"
if "current_page" not in st.session_state:
    st.session_state.current_page = "Dashboard"
if st.session_state.current_page == "Key insights":
    st.session_state.current_page = "Summarize"
if "processed_documents_cache" not in st.session_state:
    st.session_state.processed_documents_cache = {}
if "study_analysis_cache" not in st.session_state:
    st.session_state.study_analysis_cache = {}
if st.session_state.get("study_analysis_version") != STUDY_ANALYSIS_VERSION:
    st.session_state.study_analysis_cache = {}
    st.session_state.study_analysis_version = STUDY_ANALYSIS_VERSION
if "processing_job" not in st.session_state:
    st.session_state.processing_job = None
if "document_notice_dismissed" not in st.session_state:
    st.session_state.document_notice_dismissed = False


@st.fragment(run_every=1)
def render_processing_job() -> None:
    job = st.session_state.processing_job
    if job is None:
        return

    while True:
        try:
            job["latest_progress"] = job["progress_queue"].get_nowait()
        except Empty:
            break

    progress = job["latest_progress"]
    if progress:
        file_label = (
            f"{progress['filename']} · file {progress['file_index']} "
            f"of {progress['file_count']}"
        )
        st.markdown(f"**{file_label}**")
        st.progress(
            progress["percent"],
            text=(
                f"{progress['stage']} · page {progress['page_number']} "
                f"of {progress['total_pages']}"
            ),
        )
        eta = progress["estimated_remaining_seconds"]
        if eta is not None:
            st.caption(
                f"Estimated remaining: about {max(1, round(eta))} seconds "
                "(based on completed pages)."
            )
        st.caption(
            f"Elapsed: {round(progress['elapsed_seconds'])} seconds · "
            f"processing limit: {MAX_PROCESSING_SECONDS // 60} minutes per file"
        )
    else:
        st.info("Starting document processing…")

    cancel_event = job["cancel_event"]
    if st.button(
        "Cancel processing",
        key=f"cancel_processing_{job['job_id']}",
        disabled=cancel_event.is_set(),
    ):
        cancel_event.set()
        st.warning("Cancellation requested; it will stop at the next page.")

    future = job["future"]
    if not future.done():
        return

    try:
        result = future.result()
        for document in result["documents"]:
            cache_document(document)
            if all(
                existing["id"] != document["id"]
                for existing in st.session_state.documents
            ):
                st.session_state.documents.append(document)

        st.session_state.processing_feedback = {
            "errors": result["errors"],
            "cancelled": result["cancelled"],
            "completed": [document["name"] for document in result["documents"]],
        }
    except Exception as error:
        st.session_state.processing_feedback = {
            "errors": [{"filename": "Processing", "message": str(error)}],
            "cancelled": False,
            "completed": [],
        }
    finally:
        st.session_state.processing_job = None
        st.rerun()


def launch_processing_job(files: list[tuple[str, bytes]]) -> None:
    progress_queue: Queue[dict] = Queue()
    cancel_event = Event()
    st.session_state.processing_job = {
        "job_id": id(cancel_event),
        "future": submit_pdf_processing(
            files,
            progress_queue,
            cancel_event,
        ),
        "progress_queue": progress_queue,
        "cancel_event": cancel_event,
        "latest_progress": None,
    }


def cache_document(document: dict) -> None:
    cache = st.session_state.processed_documents_cache
    cache[document["id"]] = document
    analyses = st.session_state.study_analysis_cache
    analyses[document["id"]] = analyze_document(document)
    while len(cache) > MAX_DOCUMENTS:
        oldest_document_id = next(iter(cache))
        del cache[oldest_document_id]
        analyses.pop(oldest_document_id, None)
    while len(analyses) > MAX_DOCUMENTS:
        del analyses[next(iter(analyses))]


def study_analysis_for(document: dict) -> dict:
    analyses = st.session_state.study_analysis_cache
    analysis = analyses.get(document["id"])
    if analysis is None:
        analysis = analyze_document(document)
        analyses[document["id"]] = analysis
    return analysis


_SEARCH_STOP_WORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "can", "do", "does",
    "for", "from", "how", "in", "is", "it", "of", "on", "or", "the", "to",
    "was", "what", "when", "where", "which", "who", "why", "with",
}


def highlight_search_terms(text: str, query: str) -> str:
    terms = list(
        dict.fromkeys(
            word
            for word in re.findall(r"\w+", query, flags=re.UNICODE)
            if word.casefold() not in _SEARCH_STOP_WORDS
        )
    )
    if not terms:
        return (
            '<div style="white-space:pre-wrap;overflow-wrap:anywhere">'
            + html.escape(text)
            + "</div>"
        )

    terms.sort(key=len, reverse=True)
    pattern = re.compile(
        r"(?<!\w)(?:" + "|".join(re.escape(term) for term in terms) + r")(?!\w)",
        re.IGNORECASE,
    )
    parts = []
    previous_end = 0
    for match in pattern.finditer(text):
        parts.append(html.escape(text[previous_end:match.start()]))
        parts.append(
            '<mark style="background:#EAC76B;color:#18150F;'
            'padding:0 2px;border-radius:3px;">'
            + html.escape(match.group())
            + "</mark>"
        )
        previous_end = match.end()
    parts.append(html.escape(text[previous_end:]))
    return (
        '<div style="white-space:pre-wrap;overflow-wrap:anywhere">'
        + "".join(parts)
        + "</div>"
    )


theme_palettes = {
    "Dark": {
        "color_scheme": "dark",
        "primary": "#D6B66F",
        "primary_contrast": "#17130A",
        "background": "#090909",
        "sidebar": "#101010",
        "surface": "#171715",
        "surface_alt": "#211E17",
        "text": "#EAE6DC",
        "heading": "#FAF6EB",
        "muted": "#A99F88",
        "border": "rgba(214, 182, 111, .19)",
        "hero_start": "#14130F",
        "hero_end": "#201B10",
        "glow": "rgba(214, 182, 111, .16)",
        "widget": "#121210",
        "shadow": "rgba(0, 0, 0, .38)",
        "logo_start": "#E7CA7A",
        "logo_end": "#75551D",
    },
    "Light": {
        "color_scheme": "light",
        "primary": "#89652A",
        "primary_contrast": "#FFFFFF",
        "background": "#FAF8F2",
        "sidebar": "#FFFFFF",
        "surface": "#FFFFFF",
        "surface_alt": "#F4EFE4",
        "text": "#302B22",
        "heading": "#211C14",
        "muted": "#716956",
        "border": "rgba(112, 82, 35, .18)",
        "hero_start": "#FFFFFF",
        "hero_end": "#F5F0E4",
        "glow": "rgba(180, 141, 63, .12)",
        "widget": "#FFFFFF",
        "shadow": "rgba(73, 57, 25, .09)",
        "logo_start": "#E7CA7A",
        "logo_end": "#9A702A",
    },
}
theme = theme_palettes[st.session_state.theme_mode]

st.markdown(
    Template(
        """
    <style>
    :root, body, [data-testid="stAppViewContainer"], .stApp {
        color-scheme: $color_scheme;
        --primary-color: $primary !important;
        --background-color: $background !important;
        --secondary-background-color: $surface !important;
        --text-color: $text !important;
        --app-bg: $background;
        --sidebar-bg: $sidebar;
        --surface-bg: $surface;
        --surface-alt: $surface_alt;
        --text-primary: $text;
        --text-heading: $heading;
        --text-muted: $muted;
        --app-border: $border;
        --hero-start: $hero_start;
        --hero-end: $hero_end;
        --app-glow: $glow;
        --widget-bg: $widget;
        --surface-shadow: $shadow;
        --primary-contrast: $primary_contrast;
        --logo-start: $logo_start;
        --logo-end: $logo_end;
    }
    html, body {
        background: var(--app-bg) !important;
        color: var(--text-primary) !important;
    }
    [data-testid="stAppViewContainer"],
    [data-testid="stMain"],
    [data-testid="stMainBlockContainer"] {
        background-color: var(--app-bg) !important;
        color: var(--text-primary) !important;
    }
    .stApp h1, .stApp h2, .stApp h3, .stApp h4 {
        color: var(--text-heading) !important;
    }
    .stApp p, .stApp label, .stApp li {
        color: var(--text-primary);
    }
    .free-use-announcement {
        box-sizing: border-box;
        display: flex;
        align-items: center;
        justify-content: center;
        width: 100%;
        min-height: 1.65rem;
        margin: 0 0 .45rem;
        padding: .25rem .65rem;
        border: 1px solid var(--app-border);
        border-radius: .55rem;
        background: linear-gradient(
            105deg,
            var(--hero-start),
            var(--hero-end),
            var(--hero-start)
        );
        box-shadow: 0 3px 14px var(--app-glow);
        color: var(--primary-color) !important;
        font-size: clamp(.75rem, 1.7vw, .78rem);
        font-weight: 650;
        letter-spacing: .075em;
        line-height: 1.25;
        text-align: center;
        animation: askora-free-bar-pulse 5.2s ease-in-out infinite;
    }
    @keyframes askora-free-bar-pulse {
        0%, 100% {
            opacity: .92;
            transform: translateY(0);
            box-shadow: 0 3px 12px var(--app-glow);
        }
        50% {
            opacity: 1;
            transform: translateY(-2px);
            box-shadow: 0 5px 16px var(--app-glow);
        }
    }
    @media (max-width: 520px) {
        .free-use-announcement {
            padding-right: .35rem;
            padding-left: .35rem;
            letter-spacing: .035em;
        }
    }
    @media (prefers-reduced-motion: reduce) {
        .free-use-announcement { animation: none; }
    }
    .stApp button {
        border-radius: .72rem;
        transition: transform .16s ease, box-shadow .16s ease, filter .16s ease;
    }
    .stApp button:hover:not(:disabled) {
        transform: translateY(-2px);
        filter: brightness(1.08);
        box-shadow: 0 8px 20px var(--surface-shadow);
    }
    .stApp button[kind="primary"]:hover:not(:disabled) {
        filter: brightness(1.12);
        box-shadow: 0 9px 24px var(--app-glow);
    }
    .stApp [data-testid="stBaseButton-primary"]:hover:not(:disabled) {
        filter: brightness(1.12);
        box-shadow: 0 9px 24px var(--app-glow);
    }
    [data-testid="stMain"] button[kind="secondary"],
    [data-testid="stMain"] [data-testid="stBaseButton-secondary"] {
        background: var(--surface-bg) !important;
        border: 1px solid var(--app-border) !important;
        color: var(--text-primary) !important;
    }
    [data-testid="stMain"] [data-testid="stVerticalBlockBorderWrapper"] {
        background: linear-gradient(145deg, var(--surface-bg), var(--surface-alt)) !important;
        border-color: var(--app-border) !important;
        border-radius: 1rem;
    }
    [data-testid="stStatusWidget"] {
        border: 1px solid var(--app-border);
        border-radius: .9rem;
        background: linear-gradient(120deg, var(--surface-bg), var(--surface-alt));
        box-shadow: 0 10px 24px var(--surface-shadow);
    }
    [data-testid="stStatusWidget"] svg,
    [data-testid="stSpinner"] svg {
        color: var(--primary-color) !important;
    }
    [data-testid="stSpinner"] {
        color: var(--text-primary) !important;
    }
    .stApp [data-testid="stCaptionContainer"],
    .stApp [data-testid="stCaptionContainer"] * {
        color: var(--text-muted);
    }
    .stApp {
        background:
            radial-gradient(ellipse at 68% 0%, var(--app-glow), transparent 34%),
            var(--app-bg) !important;
        color: var(--text-primary);
    }
    [data-testid="stMainBlockContainer"] {
        box-sizing: border-box;
        width: 100%;
        max-width: 1320px;
        padding-top: 4rem;
        padding-bottom: 4rem;
    }
    [data-testid="stMain"] {
        flex: 1 1 0%;
        min-width: 0;
        width: auto;
    }
    [data-testid="stHeader"], [data-testid="stToolbar"] {
        background: var(--app-bg) !important;
        border-bottom: 1px solid var(--app-border);
        color: var(--text-primary);
    }
    [data-testid="stSidebar"] {
        box-sizing: border-box;
        width: 17rem;
        min-width: 14rem;
        max-width: min(32rem, 42vw);
        height: calc(100vh - 1rem);
        min-height: 20rem;
        max-height: calc(100vh - 1rem);
        flex: 0 0 auto;
        resize: both;
        overflow: auto !important;
        scrollbar-gutter: stable;
        background: linear-gradient(180deg, var(--sidebar-bg), var(--app-bg));
        border-right: 1px solid var(--app-border);
        color: var(--text-primary) !important;
    }
    [data-testid="stSidebar"]::-webkit-resizer {
        border: 1px solid var(--app-border);
        background: var(--primary-color);
    }
    [data-testid="stSidebar"][data-collapsed="true"] {
        width: 0 !important;
        min-width: 0 !important;
        max-width: 0 !important;
        padding: 0 !important;
        border: 0 !important;
        overflow: hidden !important;
        resize: none !important;
    }
    [data-testid="stSidebar"] h1,
    [data-testid="stSidebar"] h2,
    [data-testid="stSidebar"] h3,
    [data-testid="stSidebar"] p,
    [data-testid="stSidebar"] label,
    [data-testid="stSidebar"] span {
        color: var(--text-primary);
    }
    [data-testid="stSidebar"] > div:first-child {
        padding-top: 1.4rem;
    }
    [data-testid="stSidebar"] .stButton {
        margin: 0;
    }
    [data-testid="stSidebar"] [data-testid="stVerticalBlock"] {
        gap: .3rem;
    }
    [data-testid="stSidebar"] .stButton button {
        min-height: 2.45rem;
        justify-content: flex-start;
        border-radius: .75rem;
        font-weight: 560;
        transition: background .16s ease, transform .16s ease;
    }
    [data-testid="stSidebar"] .stButton button:hover {
        transform: translateX(2px);
    }
    [data-testid="stSidebar"] .stButton button[kind="primary"] {
        box-shadow: 0 7px 20px var(--surface-shadow);
    }
    [data-testid="stSidebar"] .stButton button[kind="secondary"] {
        border-color: transparent;
        background: transparent;
    }
    [data-testid="stSidebar"] [data-testid="stBaseButton-secondary"] {
        border-color: transparent !important;
        background: transparent !important;
        color: var(--text-primary) !important;
    }
    [data-testid="stSidebar"] [data-testid="stBaseButton-primary"] {
        color: var(--primary-contrast) !important;
    }
    .brand {
        display: flex;
        align-items: center;
        gap: .75rem;
        padding: .8rem;
        margin: .15rem 0 .9rem;
        border: 1px solid var(--app-border);
        border-radius: 1rem;
        background: linear-gradient(135deg, var(--surface-bg), var(--surface-alt));
    }
    .brand-mark {
        position: relative;
        display: grid;
        place-items: center;
        width: 2.5rem;
        height: 2.5rem;
        border-radius: .85rem;
        color: #17130A;
        background: linear-gradient(140deg, var(--logo-start), var(--logo-end));
        box-shadow: 0 7px 24px var(--app-glow);
    }
    .brand-monogram {
        font-size: .83rem;
        font-weight: 780;
        letter-spacing: -.09em;
        transform: translateX(-.04rem);
    }
    .brand-sparkle {
        position: absolute;
        top: .22rem;
        right: .28rem;
        color: #FFF4CF;
        font-size: .68rem;
        line-height: 1;
    }
    .brand-name {
        color: var(--text-heading);
        font-size: 1.04rem;
        font-weight: 720;
        letter-spacing: -.025em;
    }
    .brand-caption, .eyebrow {
        color: var(--text-muted);
        font-size: .76rem;
        letter-spacing: .08em;
        text-transform: uppercase;
    }
    .eyebrow {
        position: relative;
        z-index: 2;
        margin-bottom: .35rem;
        line-height: 1.25;
    }
    .sidebar-workspace-label {
        padding-bottom: .65rem;
    }
    .brand-credit {
        color: var(--text-muted);
        font-size: .7rem;
        margin-top: .12rem;
    }
    .hero {
        padding: clamp(1.5rem, 4vw, 3rem);
        border: 1px solid var(--app-border);
        border-radius: 1.35rem;
        background:
            radial-gradient(ellipse at 92% 10%, var(--app-glow), transparent 40%),
            linear-gradient(120deg, var(--hero-start), var(--hero-end) 70%);
        margin: .4rem 0 1.5rem;
    }
    .hero-kicker {
        display: inline-flex;
        align-items: center;
        gap: .45rem;
        color: var(--text-muted);
        font-size: .76rem;
        font-weight: 650;
        letter-spacing: .1em;
        text-transform: uppercase;
    }
    .hero-badge {
        display: inline-flex;
        align-items: center;
        gap: .4rem;
        border: 1px solid var(--app-border);
        border-radius: 999px;
        background: var(--surface-bg);
        color: var(--text-muted);
        font-size: .78rem;
        padding: .48rem .75rem;
        margin-top: 1rem;
    }
    .snapshot-card {
        position: relative;
        height: auto;
        min-height: 18rem;
        overflow: hidden;
        border: 1px solid var(--app-border);
        border-radius: 1.15rem;
        background:
            radial-gradient(circle at 90% 15%, var(--app-glow), transparent 38%),
            linear-gradient(145deg, var(--surface-bg), var(--surface-alt));
        padding: 1.4rem;
        box-shadow: 0 16px 36px var(--surface-shadow);
    }
    .snapshot-topline {
        color: var(--text-muted);
        font-size: .72rem;
        font-weight: 680;
        letter-spacing: .1em;
    }
    .snapshot-orb {
        display: grid;
        place-items: center;
        width: 3.2rem;
        height: 3.2rem;
        margin: 1.6rem 0 1rem;
        border: 1px solid var(--app-border);
        border-radius: 1rem;
        background: linear-gradient(145deg, var(--logo-start), var(--logo-end));
        color: var(--primary-contrast);
        font-size: 1.4rem;
        box-shadow: 0 10px 24px var(--app-glow);
    }
    .snapshot-card h3 {
        color: var(--text-heading);
        font-size: 1.2rem;
        margin: 0 0 .45rem;
    }
    .snapshot-card p {
        color: var(--text-muted);
        font-size: .86rem;
        line-height: 1.55;
        margin: 0;
    }
    .snapshot-foot {
        display: flex;
        flex-wrap: wrap;
        gap: .45rem;
        margin-top: 1.2rem;
    }
    .snapshot-foot span {
        border: 1px solid var(--app-border);
        border-radius: 999px;
        color: var(--text-muted);
        font-size: .7rem;
        padding: .35rem .55rem;
    }
    .hero h1 {
        color: var(--text-heading);
        font-size: clamp(1.9rem, 2.8vw, 2.25rem);
        letter-spacing: -.055em;
        line-height: 1.08;
        margin: .65rem 0 .8rem;
    }
    .hero p {
        color: var(--text-muted);
        font-size: 1rem;
        max-width: 44rem;
        line-height: 1.7;
        margin-bottom: 0;
    }
    .section-heading {
        color: var(--text-heading);
        font-size: 1.12rem;
        font-weight: 650;
        letter-spacing: -.02em;
        margin: 1.6rem 0 .25rem;
    }
    .section-caption, .muted {
        color: var(--text-muted);
        font-size: .88rem;
    }
    .metric-card, .content-card {
        height: 100%;
        border: 1px solid var(--app-border);
        border-radius: 1rem;
        background: var(--surface-bg);
        padding: 1.15rem 1.25rem;
        box-shadow: 0 10px 28px var(--surface-shadow);
        transition: transform .18s ease, border-color .18s ease, box-shadow .18s ease;
    }
    .metric-card:hover, .content-card:hover {
        transform: translateY(-2px);
        border-color: var(--primary-color);
        box-shadow: 0 14px 34px var(--surface-shadow);
    }
    .metric-card {
        min-height: 7rem;
    }
    .quick-action-card {
        min-height: 17.25rem;
    }
    .metric-icon {
        display: inline-grid;
        place-items: center;
        width: 2rem;
        height: 2rem;
        border-radius: .7rem;
        background: var(--surface-alt);
        color: var(--primary-color);
        font-size: .95rem;
        margin-bottom: .75rem;
    }
    .metric-label {
        color: var(--text-muted);
        font-size: .86rem;
    }
    .metric-value {
        color: var(--text-heading);
        font-size: 1.8rem;
        font-weight: 680;
        letter-spacing: -.04em;
        margin-top: .35rem;
    }
    .content-card h3 {
        color: var(--text-heading);
        font-size: 1rem;
        margin: 0 0 .45rem;
    }
    .content-card p {
        color: var(--text-muted);
        font-size: .88rem;
        line-height: 1.55;
        margin: 0;
    }
    .empty-state {
        border: 1px dashed var(--app-border);
        border-radius: 1rem;
        background: var(--surface-bg);
        color: var(--text-muted);
        padding: 1.35rem;
        margin-top: .8rem;
        font-size: .9rem;
    }
    .workspace-note {
        border: 1px solid var(--app-border);
        border-radius: .9rem;
        background: var(--surface-bg);
        padding: .85rem .95rem;
        margin-top: 1.2rem;
    }
    .workspace-note strong {
        display: block;
        color: var(--text-heading);
        font-size: .82rem;
        margin-bottom: .2rem;
    }
    .workspace-note span {
        color: var(--text-muted);
        font-size: .75rem;
        line-height: 1.45;
    }
    .document-list-item {
        display: flex;
        justify-content: space-between;
        align-items: center;
        gap: 1rem;
        border-bottom: 1px solid var(--app-border);
        padding: .9rem .15rem;
    }
    .document-list-item:last-child {
        border-bottom: 0;
    }
    .document-list-item strong {
        color: var(--text-heading);
        font-size: .9rem;
    }
    .document-list-item span {
        color: var(--text-muted);
        font-size: .8rem;
    }
    .document-row {
        border: 1px solid var(--app-border);
        border-radius: .9rem;
        background: var(--surface-bg);
        padding: .8rem 1rem;
        margin: .55rem 0;
    }
    div[data-testid="stRadio"] label p {
        font-size: .94rem;
    }
    .stApp input:not([type="checkbox"]):not([type="radio"]),
    .stApp textarea,
    .stApp [data-baseweb="select"] > div {
        background-color: var(--widget-bg) !important;
        color: var(--text-primary) !important;
        border-color: var(--app-border) !important;
    }
    .stApp input::placeholder,
    .stApp textarea::placeholder {
        color: var(--text-muted) !important;
        opacity: 1 !important;
    }
    .stApp [data-testid="stMultiSelect"] > div > [role="group"] {
        background-color: var(--widget-bg) !important;
        border: 1px solid var(--app-border) !important;
        border-radius: .65rem !important;
    }
    .stApp [data-testid="stMultiSelect"] [data-tag] {
        background-color: var(--primary-color) !important;
        color: var(--primary-contrast) !important;
    }
    .stApp [data-testid="stMultiSelect"] [data-tag] * {
        color: var(--primary-contrast) !important;
    }
    .stApp [role="listbox"],
    .stApp [role="option"] {
        background-color: var(--surface-bg) !important;
        color: var(--text-primary) !important;
    }
    .stApp [role="option"][aria-selected="true"] {
        background-color: var(--surface-alt) !important;
    }
    .stApp [data-baseweb="popover"] > div,
    .stApp [data-baseweb="menu"] {
        background-color: var(--surface-bg) !important;
        color: var(--text-primary) !important;
    }
    .stApp [data-baseweb="menu"] [role="option"] {
        color: var(--text-primary) !important;
    }
    .stApp input[type="radio"], .stApp input[type="checkbox"] {
        accent-color: var(--primary-color);
    }
    .stApp [data-testid="stFileUploaderDropzone"] {
        background: var(--widget-bg);
        border-color: var(--app-border);
    }
    .stApp [data-testid="stAlert"] {
        background: linear-gradient(120deg, var(--surface-bg), var(--surface-alt)) !important;
        color: var(--text-primary) !important;
        border: 1px solid var(--app-border) !important;
    }
    .stApp [data-testid="stAlertContainer"] {
        background: linear-gradient(120deg, var(--surface-bg), var(--surface-alt)) !important;
        color: var(--text-primary) !important;
    }
    .stApp [data-testid="stAlert"] p,
    .stApp [data-testid="stAlert"] [data-testid="stMarkdownContainer"],
    .stApp [data-testid="stAlert"] [data-testid="stMarkdownContainer"] * {
        color: var(--text-primary) !important;
    }
    .stApp [data-testid="stAlert"] svg {
        color: var(--primary-color) !important;
    }
    .stApp [data-baseweb="input"] input,
    .stApp textarea {
        border-radius: .65rem;
    }
    .stApp button[kind="primary"],
    .stApp [data-testid^="stBaseButton-primary"] {
        background: var(--primary-color) !important;
        border-color: var(--primary-color) !important;
        color: var(--primary-contrast) !important;
    }
    .stApp button[kind="secondary"],
    .stApp [data-testid^="stBaseButton-secondary"] {
        background: var(--surface-bg) !important;
        border-color: var(--app-border) !important;
        color: var(--text-primary) !important;
    }
    .st-key-document_notice {
        box-sizing: border-box;
        max-width: 100%;
        margin: 0 0 1.25rem;
        padding: .45rem .8rem;
        border: 1px solid rgba(214, 182, 111, .34);
        border-radius: .9rem;
        background: linear-gradient(
            110deg,
            rgba(214, 182, 111, .14),
            var(--surface-bg) 78%
        );
        box-shadow: 0 8px 22px var(--surface-shadow);
        animation: askora-notice-float 8s ease-in-out infinite;
    }
    .st-key-document_notice [data-testid="stMarkdownContainer"] p {
        margin: 0;
        color: var(--text-primary);
        font-size: .9rem;
        line-height: 1.45;
    }
    .st-key-document_notice [data-testid="stMarkdownContainer"] {
        margin-bottom: 0 !important;
    }
    .document-notice-icon {
        display: grid;
        place-items: center;
        width: 2rem;
        height: 2rem;
        border-radius: 50%;
        background: rgba(214, 182, 111, .2);
        color: var(--primary-color);
        font-size: 1.2rem;
        font-weight: 750;
    }
    .st-key-document_notice [data-testid="stColumn"]:last-child button {
        min-width: 2.2rem;
        padding: 0 .35rem;
        font-size: 1.2rem;
        line-height: 1;
    }
    @keyframes askora-notice-float {
        0%, 100% { transform: translateY(0); }
        50% { transform: translateY(-4px); }
    }
    @media (prefers-reduced-motion: reduce) {
        .st-key-document_notice { animation: none; }
    }
    @media (max-width: 900px) {
        .st-key-document_notice {
            padding: .65rem;
        }
        .st-key-document_notice [data-testid="stHorizontalBlock"] {
            display: grid !important;
            grid-template-columns: 2.25rem minmax(0, 1fr) 2.5rem;
            grid-template-areas:
                "icon message message"
                "action action close";
            gap: .65rem;
            align-items: center;
        }
        .st-key-document_notice [data-testid="stColumn"] {
            min-width: 0 !important;
            width: auto !important;
            flex: none !important;
        }
        .st-key-document_notice [data-testid="stColumn"]:first-child {
            grid-area: icon;
        }
        .st-key-document_notice [data-testid="stColumn"]:nth-child(2) {
            grid-area: message;
        }
        .st-key-document_notice [data-testid="stColumn"]:nth-child(3) {
            grid-area: action;
        }
        .st-key-document_notice [data-testid="stColumn"]:last-child {
            grid-area: close;
            justify-self: end;
        }
    }
    @media (max-width: 700px) {
        [data-testid="stMainBlockContainer"] { padding: 4rem 1rem 3rem; }
        .hero { padding: 1.4rem; }
        .snapshot-card { min-height: unset; }
        [data-testid="stSidebar"] {
            width: 86vw !important;
            min-width: 14rem !important;
            max-width: 86vw !important;
            resize: none !important;
            height: 100vh !important;
        }
    }
    </style>
    """).substitute(theme),
    unsafe_allow_html=True,
)

st.markdown(
    '<div class="free-use-announcement" role="status">'
    "FREE TO USE &bull; NO SIGN-UP &bull; NO LOGIN REQUIRED"
    "</div>",
    unsafe_allow_html=True,
)

with st.sidebar:
    st.markdown(
        """
        <div class="brand">
            <div class="brand-mark">
                <span class="brand-monogram">AK</span>
                <span class="brand-sparkle" aria-hidden="true">✦</span>
            </div>
            <div>
                <div class="brand-name">Askora AI</div>
                <div class="brand-caption">Intelligent PDF workspace</div>
                <div class="brand-credit">By Nandini Srivastava</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.markdown(
        '<div class="eyebrow sidebar-workspace-label">Workspace</div>',
        unsafe_allow_html=True,
    )
    for label, icon in NAV_ITEMS:
        if st.button(
            f"{icon}   {label}",
            key=f"nav_{label.lower().replace(' ', '_')}",
            type=(
                "primary"
                if st.session_state.current_page == label
                else "secondary"
            ),
            use_container_width=True,
        ):
            st.session_state.current_page = label
            st.rerun()

    st.markdown(
        f'<div class="workspace-note"><strong>{len(st.session_state.documents)} '
        f'document{"s" if len(st.session_state.documents) != 1 else ""} in this session'
        '</strong><span>Files stay in your active workspace and are not saved to disk.</span></div>',
        unsafe_allow_html=True,
    )
    st.divider()
    st.markdown(
        '<div class="muted">Document search and summaries</div>',
        unsafe_allow_html=True,
    )

def navigate_to(page_name: str) -> None:
    st.session_state.current_page = page_name
    st.rerun()


def dismiss_document_notice() -> None:
    st.session_state.document_notice_dismissed = True


if not st.session_state.document_notice_dismissed:
    with st.container(key="document_notice"):
        icon, message, action, close = st.columns(
            [0.45, 7, 2.1, 0.45],
            gap="small",
            vertical_alignment="center",
        )
        with icon:
            st.markdown(
                '<div class="document-notice-icon" aria-hidden="true">ⓘ</div>',
                unsafe_allow_html=True,
            )
        with message:
            st.markdown(
                "**Important Notice:** Askora AI supports readable PDFs and Word "
                "documents only. Handwritten notes and scanned PDFs are not "
                "supported. Convert them into an editable document before uploading."
            )
        with action:
            st.link_button(
                "Convert notes →",
                "https://handwritingtoword.com",
                key="convert_notes_from_notice",
                type="primary",
                use_container_width=True,
            )
        with close:
            st.button(
                "×",
                key="dismiss_document_notice",
                type="secondary",
                help="Dismiss notice",
                use_container_width=True,
                on_click=dismiss_document_notice,
            )

page = st.session_state.current_page

if page == "Dashboard":
    hero_copy, workspace_snapshot = st.columns([1.8, 1], gap="large")
    with hero_copy:
        st.markdown(
            """
            <section class="hero">
                <div class="hero-kicker">✦ &nbsp; ASKORA DOCUMENT STUDIO</div>
                <h1>Read smarter.<br>Understand more.</h1>
                <p>
                    Search readable PDFs and Word files, then review concise
                    or page-by-page summaries.
                </p>
                <div class="hero-badge">● &nbsp; Your files stay in this session</div>
            </section>
            """,
            unsafe_allow_html=True,
        )
        if st.button(
            "＋  Add your first document" if not st.session_state.documents else "＋  Add documents",
            key="dashboard_upload",
            type="primary",
        ):
            navigate_to("Upload documents")
    with workspace_snapshot:
        st.markdown(
            f"""
            <div class="snapshot-card">
                <div class="snapshot-topline">WORKSPACE SNAPSHOT</div>
                <div class="snapshot-orb">✦</div>
                <h3>{len(st.session_state.documents)} documents ready</h3>
                <p>Upload a PDF or Word file to create a searchable study space.</p>
                <div class="snapshot-foot">
                    <span>{MAX_FILE_SIZE_BYTES // (1024 * 1024)} MB max / file</span>
                    <span>Source references</span>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    st.markdown('<div class="section-heading">Your workspace</div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="section-caption">A live snapshot of this session.</div>',
        unsafe_allow_html=True,
    )
    pages_indexed = sum(
        document["page_count"] for document in st.session_state.documents
    )
    metric_one, metric_two, metric_three = st.columns(3)
    with metric_one:
        st.markdown(
            '<div class="metric-card"><span class="metric-icon">▤</span>'
            '<div class="metric-label">Documents</div>'
            f'<div class="metric-value">{len(st.session_state.documents)}</div></div>',
            unsafe_allow_html=True,
        )
    with metric_two:
        st.markdown(
            '<div class="metric-card"><span class="metric-icon">⌗</span>'
            '<div class="metric-label">Pages / paragraphs</div>'
            f'<div class="metric-value">{pages_indexed}</div></div>',
            unsafe_allow_html=True,
        )
    with metric_three:
        st.markdown(
            '<div class="metric-card"><span class="metric-icon">◉</span>'
            '<div class="metric-label">Searches this session</div>'
            f'<div class="metric-value">{st.session_state.questions_asked}</div></div>',
            unsafe_allow_html=True,
        )

    st.markdown('<div class="section-heading">Choose your next step</div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="section-caption">Your tools, one focused workspace.</div>',
        unsafe_allow_html=True,
    )
    action_one, action_two, action_three = st.columns(3, gap="medium")
    with action_one:
        st.markdown(
            '<div class="content-card quick-action-card"><span class="metric-icon">⇧</span>'
            '<h3>Build your library</h3>'
            '<p>Add PDFs or Word files and prepare text for search and study.</p></div>',
            unsafe_allow_html=True,
        )
        if st.button("Upload files", key="quick_upload", use_container_width=True):
            navigate_to("Upload documents")
    with action_two:
        st.markdown(
            '<div class="content-card quick-action-card"><span class="metric-icon">⌕</span>'
            '<h3>Find a passage</h3>'
            '<p>Search across documents and jump to a source reference.</p></div>',
            unsafe_allow_html=True,
        )
        if st.button(
            "Search documents",
            key="quick_search",
            use_container_width=True,
            disabled=not st.session_state.documents,
        ):
            navigate_to("Chat with PDF")
    with action_three:
        st.markdown(
            '<div class="content-card quick-action-card"><span class="metric-icon">✦</span>'
            '<h3>Summarize a document</h3>'
            '<p>Read a concise overview or open a summary for each page.</p></div>',
            unsafe_allow_html=True,
        )
        if st.button(
            "Open summaries",
            key="quick_study",
            use_container_width=True,
            disabled=not st.session_state.documents,
        ):
            navigate_to("Summarize")

    st.markdown('<div class="section-heading">Recent documents</div>', unsafe_allow_html=True)
    if st.session_state.documents:
        for document in reversed(st.session_state.documents[-4:]):
            with st.container(border=True):
                document_name, document_details, study_action = st.columns([2, 2, 1])
                with document_name:
                    st.markdown(f"**{document['name']}**")
                with document_details:
                    st.caption(
                        f"{document['page_count']} "
                        f"{'paragraphs' if document['document_type'] == 'word' else 'pages'} · "
                        f"{document['size_bytes'] / (1024 * 1024):.1f} MB"
                    )
                with study_action:
                    if st.button("Summarize", key=f"study_{document['id']}"):
                        navigate_to("Summarize")
    else:
        st.info("Your library is empty. Add a PDF or Word file to start exploring.")
elif page == "Upload documents":
    upload_intro, upload_limits = st.columns([1.5, 1], gap="large")
    with upload_intro:
        st.markdown(
            """
            <section class="hero">
                <div class="hero-kicker">01 &nbsp; / &nbsp; BUILD YOUR LIBRARY</div>
                <h1>Bring your study material together.</h1>
                <p>
                    Upload readable PDFs or editable Word documents. Files
                    stay in this session.
                </p>
            </section>
            """,
            unsafe_allow_html=True,
        )
    with upload_limits:
        st.markdown(
            f"""
            <div class="snapshot-card">
                <div class="snapshot-topline">UPLOAD GUIDELINES</div>
                <div class="snapshot-orb">⇧</div>
                <h3>{MAX_DOCUMENTS - len(st.session_state.documents)} document slots</h3>
                <p>Selectable PDF text and Word documents are indexed directly. Scanned or handwritten pages are not supported.</p>
                <div class="snapshot-foot">
                    <span>{MAX_FILE_SIZE_MB} MB / PDF or Word</span>
                    <span>PDFs up to {MAX_PDF_PAGES} pages</span>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    st.markdown(
        '<div class="section-caption">Only selectable PDF text and editable Word text can be searched and summarized.</div>',
        unsafe_allow_html=True,
    )

    feedback = st.session_state.get("processing_feedback")
    if feedback:
        for error in feedback["errors"]:
            st.error(f"{error['filename']}: {error['message']}")
        if feedback["completed"]:
            st.success(
                "Processed: " + ", ".join(feedback["completed"])
            )
        if feedback["cancelled"]:
            st.warning("Processing cancelled. Completed files were kept.")

    job_active = st.session_state.processing_job is not None
    available_slots = MAX_DOCUMENTS - len(st.session_state.documents)
    if available_slots:
        selected_files = st.file_uploader(
            "Choose readable PDF or Word files",
            type=["pdf", "docx"],
            accept_multiple_files=True,
            max_upload_size=MAX_FILE_SIZE_MB,
            key="chat_pdf_uploader",
            help=(
                f"PDF or DOCX, up to {MAX_FILE_SIZE_MB} MB per file and "
                f"{MAX_BATCH_SIZE_BYTES // (1024 * 1024)} MB per batch."
            ),
        )
        st.caption(
            "PDFs must contain selectable digital text. Scanned or handwritten "
            "pages require conversion to editable text before upload."
        )
        if st.button(
            "Add selected files",
            type="primary",
            disabled=not selected_files or job_active,
            use_container_width=False,
        ):
            if len(selected_files) > available_slots:
                st.error(
                    f"You can add {available_slots} more document(s). "
                    f"Select no more than {available_slots} at a time."
                )
            elif sum(file.size for file in selected_files) > MAX_BATCH_SIZE_BYTES:
                st.error(
                    "The selected files exceed the batch upload limit of "
                    f"{MAX_BATCH_SIZE_BYTES // (1024 * 1024)} MB."
                )
            else:
                existing_ids = {
                    document["id"] for document in st.session_state.documents
                }
                files_to_process = []
                for uploaded_file in selected_files:
                    file_bytes = uploaded_file.getvalue()
                    digest = sha256(file_bytes).hexdigest()
                    if digest in existing_ids:
                        st.info(f"{uploaded_file.name} is already in your workspace.")
                    elif digest in st.session_state.processed_documents_cache:
                        document = st.session_state.processed_documents_cache[digest]
                        st.session_state.documents.append(document)
                        existing_ids.add(digest)
                        st.success(f"Reused extracted text for {uploaded_file.name}.")
                    else:
                        files_to_process.append((uploaded_file.name, file_bytes))
                if files_to_process:
                    st.session_state.processing_feedback = None
                    launch_processing_job(files_to_process)
                    st.rerun()
    else:
        st.info(f"Workspace limit reached ({MAX_DOCUMENTS} documents).")

    st.markdown(
        '<div class="section-heading">Your documents</div>',
        unsafe_allow_html=True,
    )
    if not st.session_state.documents:
        st.markdown(
            '<div class="empty-state">No documents added yet. Upload a readable PDF '
            'or editable Word file to get started.</div>',
            unsafe_allow_html=True,
        )
    else:
        for document in list(st.session_state.documents):
            details, remove = st.columns([8, 1])
            with details:
                size_mb = document["size_bytes"] / (1024 * 1024)
                st.markdown(
                    f"**{document['name']}**  \n"
                    f"{size_mb:.2f} MB · {document['page_count']} "
                    f"{'paragraphs' if document['document_type'] == 'word' else 'pages'} · "
                    f"{document['document_type']} · extracted text ready"
                )
                missing_pages = document.get("unreadable_page_numbers", [])
                if missing_pages:
                    st.warning(
                        "No selectable text on page(s) "
                        + ", ".join(str(number) for number in missing_pages)
                        + ". These scanned pages were skipped."
                    )
            with remove:
                if st.button("Remove", key=f"remove_{document['id']}"):
                    st.session_state.documents = [
                        item
                        for item in st.session_state.documents
                        if item["id"] != document["id"]
                    ]
                    st.rerun()
elif page == "Chat with PDF":
    st.markdown(
        '<section class="hero"><div class="hero-kicker">02 &nbsp; / &nbsp; FIND WITH EVIDENCE</div>'
        '<h1>Search your documents.</h1><p>Find relevant passages across PDFs and Word files with page or paragraph references.</p></section>',
        unsafe_allow_html=True,
    )
    if not st.session_state.documents:
        st.info("Add a PDF or Word document in Upload documents before searching.")
    else:
        documents_by_id = {
            document["id"]: document for document in st.session_state.documents
        }
        selected_ids = st.multiselect(
            "Search in",
            options=list(documents_by_id),
            default=list(documents_by_id),
            format_func=lambda document_id: documents_by_id[document_id]["name"],
        )
        scope_key = tuple(selected_ids)
        if st.session_state.get("last_search_scope") != scope_key:
            st.session_state.last_search_scope = scope_key
            st.session_state.last_search_results = None

        if not selected_ids:
            st.warning("Select at least one document to search.")
        else:
            if st.session_state.get("retrieval_scope") != scope_key:
                selected_documents = [
                    documents_by_id[document_id] for document_id in selected_ids
                ]
                with st.spinner("Preparing your document search..."):
                    chunks = chunk_documents(selected_documents)
                    st.session_state.retrieval_index = TfidfRetriever(chunks)
                st.session_state.retrieval_scope = scope_key
                st.session_state.retrieval_chunk_count = len(chunks)

            st.caption(
                f"Searching {len(selected_ids)} document(s) · "
                f"{st.session_state.retrieval_chunk_count} text chunks"
            )
            with st.form("document_search"):
                query = st.text_input(
                    "Ask a question or search for a topic",
                    placeholder="e.g. What are the main findings?",
                )
                submitted = st.form_submit_button(
                    "Find relevant passages",
                    type="primary",
                )

            if submitted:
                if not query.strip():
                    st.error("Enter a question or search term.")
                else:
                    st.session_state.questions_asked += 1
                    st.session_state.last_search_query = query
                    with st.spinner("Finding the most relevant passages..."):
                        st.session_state.last_search_results = (
                            st.session_state.retrieval_index.retrieve(query)
                        )

            results = st.session_state.get("last_search_results")
            if results is not None:
                st.markdown(
                    '<div class="section-heading">Relevant passages</div>',
                    unsafe_allow_html=True,
                )
                if not results:
                    st.warning(
                        "No sufficiently relevant passages found in the selected "
                        "documents."
                    )
                else:
                    for result in results:
                        with st.container(border=True):
                            st.markdown(f"**{result['document_name']}**")
                            st.caption(
                                f"{result.get('source_label', 'Page')} "
                                f"{result['page_number']} · "
                                f"Match {result['score']:.0%}"
                            )
                            source_document = documents_by_id.get(
                                result["document_id"]
                            )
                            source_page = (
                                next(
                                    (
                                        source_page
                                        for source_page in source_document["pages"]
                                        if source_page["page_number"]
                                        == result["page_number"]
                                    ),
                                    None,
                                )
                                if source_document
                                else None
                            )
                            can_open_source = (
                                source_page is not None
                                and bool(source_page["text"].strip())
                                and result.get("recognition_status")
                                not in {"blank", "unreadable", "no_selectable_text"}
                                and result.get("document_type") != "handwritten"
                            )
                            if can_open_source:
                                source_label = result.get("source_label", "Page")
                                with st.expander(
                                    f"Open extracted {source_label.lower()} "
                                    f"{result['page_number']}"
                                ):
                                    st.caption(
                                        "Extracted source text · "
                                        f"{result['document_name']}"
                                    )
                                    source_analysis = study_analysis_for(
                                        source_document
                                    )
                                    page_summary = next(
                                        (
                                            summary
                                            for summary in source_analysis[
                                                "page_summaries"
                                            ]
                                            if summary["page_number"]
                                            == result["page_number"]
                                        ),
                                        None,
                                    )
                                    if page_summary and page_summary["summary"]:
                                        st.markdown("**Page summary**")
                                        st.write(page_summary["summary"])
                                        if page_summary["keywords"]:
                                            st.caption(
                                                "Key terms: "
                                                + ", ".join(page_summary["keywords"])
                                            )
                                    elif page_summary and page_summary["status_message"]:
                                        st.info(page_summary["status_message"])
                                    st.markdown(
                                        highlight_search_terms(
                                            source_page["text"],
                                            st.session_state.get(
                                                "last_search_query", ""
                                            ),
                                        ),
                                        unsafe_allow_html=True,
                                    )
                st.caption(
                    "Readable sources open as extracted text with their original "
                    "page or paragraph number. Image-only pages are not processed."
                )
elif page == "Settings":
    st.markdown(
        '<div class="eyebrow">Personalize your workspace</div><h1>Settings</h1>',
        unsafe_allow_html=True,
    )
    st.markdown('<div class="section-heading">Appearance</div>', unsafe_allow_html=True)
    dark_option, light_option = st.columns(2)
    with dark_option:
        if st.button(
            "◐  Black & gold",
            key="theme_dark",
            type="primary" if st.session_state.theme_mode == "Dark" else "secondary",
            use_container_width=True,
        ):
            st.session_state.theme_mode = "Dark"
            st.rerun()
    with light_option:
        if st.button(
            "☼  Warm light",
            key="theme_light",
            type="primary" if st.session_state.theme_mode == "Light" else "secondary",
            use_container_width=True,
        ):
            st.session_state.theme_mode = "Light"
            st.rerun()
    st.caption("Your theme preference applies immediately for this session.")
elif page == "Summarize":
    st.markdown(
        '<div class="eyebrow">Read and review</div><h1>Document summaries</h1>',
        unsafe_allow_html=True,
    )
    if not st.session_state.documents:
        st.info("Upload a readable PDF or Word document to create a summary.")
    else:
        documents_by_id = {
            document["id"]: document for document in st.session_state.documents
        }
        selected_document_id = st.selectbox(
            "Choose a document",
            options=list(documents_by_id),
            format_func=lambda document_id: documents_by_id[document_id]["name"],
        )
        selected_document = documents_by_id[selected_document_id]
        analysis = study_analysis_for(selected_document)
        summary_style = st.radio(
            "Summary style",
            ("Concise", "Detailed"),
            horizontal=True,
            key=f"summary_style_{selected_document_id}",
        )

        st.caption(
            "Summaries use only selectable text from this document and include "
            "source locations."
        )
        if summary_style == "Concise":
            st.markdown(
                '<div class="section-heading">Concise summary</div>',
                unsafe_allow_html=True,
            )
            if analysis["overview"]:
                for item in analysis["overview"][:6]:
                    st.write(item["text"])
                    st.caption(
                        f"{item['source_label']} {item['page_number']} · "
                        f"{selected_document['name']}"
                    )
            else:
                st.info("There is not enough readable text to summarize this document.")
            if analysis["topic_summaries"]:
                st.markdown(
                    '<div class="section-heading">Topic-wise highlights</div>',
                    unsafe_allow_html=True,
                )
                for topic_summary in analysis["topic_summaries"][:12]:
                    with st.container(border=True):
                        st.markdown(f"**{topic_summary['topic']}**")
                        st.write(
                            " ".join(
                                point["text"]
                                for point in topic_summary["points"][:2]
                            )
                        )
                        pages = ", ".join(
                            str(number)
                            for number in topic_summary["page_numbers"]
                        )
                        st.caption(f"Pages {pages}")
        else:
            st.markdown(
                '<div class="section-heading">Topic-wise summary</div>',
                unsafe_allow_html=True,
            )
            st.caption(
                "Each topic groups several key sentences found in the document. "
                "Page references point to the source text."
            )
            if analysis["topic_summaries"]:
                for topic_summary in analysis["topic_summaries"]:
                    topic_pages = ", ".join(
                        str(number) for number in topic_summary["page_numbers"]
                    )
                    with st.expander(
                        f"{topic_summary['topic']} · "
                        f"{topic_summary['priority']} priority · "
                        f"Pages {topic_pages}"
                    ):
                        for point in topic_summary["points"]:
                            st.markdown(f"- {point['text']}")
                            st.caption(
                                f"{point['source_label']} {point['page_number']}"
                            )
            else:
                st.info(
                    "There is not enough readable text to group into topic summaries."
                )

            st.markdown(
                '<div class="section-heading">Page-by-page summary</div>',
                unsafe_allow_html=True,
            )
            page_summaries = analysis["page_summaries"]
            if not page_summaries:
                st.info("No page summaries are available.")
            else:
                selected_page_number = st.selectbox(
                    "Choose a page or paragraph",
                    options=[item["page_number"] for item in page_summaries],
                    format_func=lambda number: (
                        f"{next(item['source_label'] for item in page_summaries if item['page_number'] == number)} "
                        f"{number}"
                    ),
                    key=f"page_summary_select_{selected_document_id}",
                )
                page_summary = next(
                    item
                    for item in page_summaries
                    if item["page_number"] == selected_page_number
                )
                with st.expander(
                    f"Tap to read summary of "
                    f"{page_summary['source_label'].lower()} {selected_page_number}"
                ):
                    if page_summary["summary"]:
                        st.write(page_summary["summary"])
                    else:
                        st.info(page_summary["status_message"])
                    if page_summary["keywords"]:
                        st.caption(
                            "Key terms: " + ", ".join(page_summary["keywords"])
                        )
                    st.caption(
                        "Text status: "
                        + page_summary["recognition_status"].replace("_", " ")
                    )

if st.session_state.processing_job is not None:
    render_processing_job()
