# tracker/app.py
"""نقطة الدخول (Streamlit).

التشغيل من جذر المستودع:  python -m streamlit run tracker/app.py
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:  # Streamlit يشغّل الملف مباشرة، فنضيف جذر المستودع
    sys.path.insert(0, str(ROOT))

import streamlit as st  # noqa: E402

from tracker.analysis.classifier import Classifier, ClassifierError  # noqa: E402
from tracker.analysis.summarizer import Summarizer  # noqa: E402
from tracker.core import db  # noqa: E402
from tracker.core.config import Settings  # noqa: E402
from tracker.pipeline.cost import estimate_gemini_usd  # noqa: E402
from tracker.pipeline.jobs import analyze_job  # noqa: E402
from tracker.sources.file_import import ImportError_, import_files, read_items  # noqa: E402
from tracker.sources.normalize import normalize_items  # noqa: E402
from tracker.ui import texts as T  # noqa: E402
from tracker.ui.components import fmt_date, render_job  # noqa: E402
from tracker.ui.style import CSS  # noqa: E402

SAMPLE_FILE = ROOT / "sample_data" / "sample_x_hashtag.json"
JOB_TYPES = {T.JOB_TYPE_HASHTAG: "hashtag", T.JOB_TYPE_PAGE: "page"}


@st.cache_resource
def get_settings():
    return Settings.from_env()


@st.cache_resource
def get_conn(path):
    return db.connect(path)


def engines(settings):
    try:
        return Classifier.from_settings(settings), Summarizer.from_settings(settings)
    except ClassifierError:
        return None, None


def run_analysis(conn, settings, job_id, clf=None, summ=None):
    """يشغّل التحليل مع شريط تقدّم. يرجع True عند النجاح."""
    if clf is None:
        clf, summ = engines(settings)
    if clf is None:
        st.error(T.NO_KEY)
        return False
    bar = st.progress(0.0, text=T.STAGE_POSTS.format(done=0, total="…"))

    def progress(stage, done, total):
        if stage == "summary":
            bar.progress(1.0, text=T.STAGE_SUMMARY)
            return
        msg = T.STAGE_POSTS if stage == "posts" else T.STAGE_COMMENTS
        bar.progress(min(1.0, done / max(total, 1)), text=msg.format(done=done, total=total))

    try:
        analyze_job(conn, job_id, clf, summ, per_post=settings.max_comments_per_post,
                    progress=progress)
    except Exception as exc:  # تُعرض رسالة عربية ويبقى سجلّ الخطأ في المهمة
        st.error(T.FAILED.format(err=str(exc)[:200]))
        return False
    bar.empty()
    return True


# ------------------------------------------------------------------ الصفحات


def page_upload(conn, settings):
    st.caption(T.UPLOAD_HELP)
    files = st.file_uploader(T.UPLOAD_FIELD, type=["json", "jsonl", "csv"],
                             accept_multiple_files=True)
    use_sample = st.checkbox(T.TRY_SAMPLE)
    c1, c2 = st.columns(2)
    job_type = JOB_TYPES[c1.radio(T.JOB_TYPE, list(JOB_TYPES), horizontal=True)]
    title = c2.text_input(T.JOB_TITLE, help=T.JOB_TITLE_HELP)

    payload = [(f.name, f.getvalue()) for f in files or []]
    if use_sample:
        payload.append((SAMPLE_FILE.name, SAMPLE_FILE.read_bytes()))
    if payload:
        try:
            items = [i for name, data in payload for i in read_items(name, data)]
            norm = normalize_items(items)
            n_comments = sum(1 for c in norm.comments if c.is_direct)
            st.info(T.EST_COST.format(
                usd=estimate_gemini_usd(len(norm.posts), n_comments),
                posts=len(norm.posts), comments=n_comments))
        except ImportError_ as exc:
            st.error(T.READ_ERROR.format(err=exc))
            payload = []

    if st.button(T.START_ANALYSIS, type="primary"):
        if not payload:
            st.warning(T.NO_FILES)
            return
        clf, summ = engines(settings)
        if clf is None:  # نتحقق من المفتاح قبل حفظ أي شيء
            st.error(T.NO_KEY)
            return
        with st.status(T.STAGE_IMPORT, expanded=True) as status:
            try:
                job_id, report = import_files(
                    conn, payload, job_type, salt=settings.author_hash_salt,
                    params={"title": title.strip()})
            except ImportError_ as exc:
                status.update(label=T.READ_ERROR.format(err=exc), state="error")
                return
            st.write(T.IMPORT_REPORT.format(
                items=report["items"], posts=report["posts"], comments=report["comments"],
                skipped=report["skipped"], orphans=report["orphan_comments"]))
            ok = run_analysis(conn, settings, job_id, clf, summ)
            status.update(label=T.DONE if ok else T.FAILED.format(err=""),
                          state="complete" if ok else "error", expanded=not ok)
        st.session_state["upload_job"] = job_id

    if st.session_state.get("upload_job"):
        st.divider()
        render_job(conn, st.session_state["upload_job"], key="upload")


def page_history(conn, settings):
    jobs = db.list_jobs(conn)
    if not jobs:
        st.info(T.HISTORY_EMPTY)
        return

    def label(job):
        params = json.loads(job.get("params_json") or "{}")
        title = params.get("title") or params.get("query") or T.NONE
        return T.JOB_LABEL.format(id=job["id"], title=title,
                                  type=T.TYPE_AR.get(job["type"], job["type"]),
                                  created=fmt_date(job["created_at"]))

    job_id = st.selectbox(T.HISTORY_PICK, [j["id"] for j in jobs],
                          format_func=lambda i: label(next(j for j in jobs if j["id"] == i)))
    job = db.get_job(conn, job_id)
    if job and job["status"] != "done" and st.button(T.REANALYZE):
        if run_analysis(conn, settings, job_id):
            st.rerun()
    st.divider()
    render_job(conn, job_id, key="history")


def page_hashtag(conn, settings):
    st.info(T.FETCH_SOON)
    with st.form("hashtag_form"):
        c1, c2 = st.columns(2)
        c1.text_input(T.HASHTAG_FIELD, placeholder="#مثال")
        c2.text_input(T.KEYWORDS_FIELD)
        c1.date_input(T.DATE_FROM)
        c2.date_input(T.DATE_TO)
        c1.selectbox(T.COUNT_FIELD, [50, 100, 200, 500])
        c2.checkbox(T.WITH_COMMENTS, value=True)
        st.form_submit_button(T.START, disabled=True)


def page_page(conn, settings):
    st.info(T.FETCH_SOON)
    with st.form("page_form"):
        st.text_input(T.PAGE_URL_FIELD, placeholder="https://www.facebook.com/… أو https://x.com/…")
        c1, c2 = st.columns(2)
        c1.selectbox(T.COUNT_FIELD, [20, 50])
        c2.checkbox(T.WITH_COMMENTS, value=True)
        st.form_submit_button(T.START, disabled=True)


def page_demo(conn, settings):
    st.info(T.DEMO_MISSING)


PAGES = {T.PAGE_UPLOAD: page_upload, T.PAGE_HISTORY: page_history,
         T.PAGE_HASHTAG: page_hashtag, T.PAGE_PAGE: page_page, T.PAGE_DEMO: page_demo}


def main():
    st.set_page_config(page_title=T.APP_TITLE, page_icon="📊", layout="wide")
    st.markdown(CSS, unsafe_allow_html=True)
    settings = get_settings()
    conn = get_conn(settings.db_path)
    st.title(T.APP_TITLE)
    st.markdown(f'<div class="tr-subtitle">{T.APP_SUBTITLE}</div>', unsafe_allow_html=True)
    with st.sidebar:
        page = st.radio(T.NAV_LABEL, T.PAGES, key="page")
    PAGES[page](conn, settings)


main()
