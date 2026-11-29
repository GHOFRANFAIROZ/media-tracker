# tracker/app.py
"""نقطة الدخول (Streamlit).

التشغيل من جذر المستودع:  python -m streamlit run tracker/app.py
"""
import json
import sys
from datetime import date, timedelta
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
from tracker.pipeline import demo, jobs  # noqa: E402
from tracker.pipeline.jobs import analyze_job  # noqa: E402
from tracker.sources.apify_runner import ApifyRunner  # noqa: E402
from tracker.sources.base import FetchError  # noqa: E402
from tracker.sources.file_import import ImportError_, import_files, read_items  # noqa: E402
from tracker.sources.normalize import normalize_items  # noqa: E402
from tracker.ui import texts as T  # noqa: E402
from tracker.ui.components import fmt_date, render_job  # noqa: E402
from tracker.ui.opinion_view import page_opinion  # noqa: E402
from tracker.ui.style import CSS  # noqa: E402

SAMPLE_FILE = ROOT / "sample_data" / "sample_x_hashtag.json"
JOB_TYPES = {T.JOB_TYPE_HASHTAG: "hashtag", T.JOB_TYPE_PAGE: "page"}


def get_settings():
    return Settings.from_env()  # بلا تخزين مؤقت: القراءة رخيصة، وتسهّل الاختبارات


@st.cache_resource
def get_conn(path):
    return db.connect(path)


def engines(settings):
    try:
        return Classifier.from_settings(settings), Summarizer.from_settings(settings)
    except ClassifierError:
        return None, None


def make_progress(bar):
    """دالة تقدّم واحدة لكل المراحل: الجلب ثم التصنيف ثم الملخص."""
    def progress(stage, done, total):
        if stage == "fetch_posts":
            bar.progress(0.05, text=T.STAGE_FETCH_POSTS)
        elif stage == "fetch_comments":
            bar.progress(0.15, text=T.STAGE_FETCH_COMMENTS)
        elif stage == "summary":
            bar.progress(1.0, text=T.STAGE_SUMMARY)
        else:
            msg = T.STAGE_POSTS if stage == "posts" else T.STAGE_COMMENTS
            bar.progress(min(1.0, done / max(total, 1)),
                         text=msg.format(done=done, total=total))
    return progress


def run_analysis(conn, settings, job_id, clf=None, summ=None):
    """يشغّل التحليل مع شريط تقدّم. يرجع True عند النجاح."""
    if clf is None:
        clf, summ = engines(settings)
    if clf is None:
        st.error(T.NO_KEY)
        return False
    bar = st.progress(0.0, text=T.STAGE_POSTS.format(done=0, total="…"))
    progress = make_progress(bar)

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
    if job and job["status"] == "done" and job["source"] != "demo":
        if st.button(T.DEMO_SAVE, key=f"demo_save_{job_id}"):
            st.success(T.DEMO_SAVED.format(path=demo.save_demo(conn, job_id)))
    st.divider()
    render_job(conn, job_id, key="history")


def fetch_controls(spec, settings):
    """الكلفة التقديرية والتنبيهات. يرجع True إن كان التشغيل مسموحاً."""
    if not settings.apify_token:
        st.warning(T.NO_APIFY)
        return False
    if spec is None:
        return False
    est = jobs.estimate(spec, settings)
    st.info(T.EST_FETCH.format(**est))
    st.caption(T.CAP_NOTE.format(cap=settings.max_usd_per_job))
    if est["total"] > settings.max_usd_per_job:
        st.error(jobs.MSG_TOO_COSTLY.format(usd=est["total"], cap=settings.max_usd_per_job))
        return False
    return True


def start_fetch(conn, settings, spec, refresh, key):
    clf, summ = engines(settings)
    if clf is None:
        st.error(T.NO_KEY)
        return
    with st.status(T.STAGE_FETCH_POSTS, expanded=True) as status:
        bar = st.progress(0.0, text=T.STAGE_FETCH_POSTS)
        try:
            runner = ApifyRunner(settings.apify_token, max_usd=settings.max_usd_per_job)
            job_id, cached = jobs.run_fetch_job(conn, settings, spec, runner, clf, summ,
                                                refresh=refresh, progress=make_progress(bar))
        except FetchError as exc:
            bar.empty()
            status.update(label=str(exc), state="error")
            return
        except Exception as exc:  # التحليل بعد الجلب
            bar.empty()
            status.update(label=T.FAILED.format(err=str(exc)[:200]), state="error")
            return
        bar.empty()
        status.update(label=T.FETCH_DONE, state="complete", expanded=False)
    st.session_state[key] = (job_id, cached)


def show_fetch_result(conn, key):
    if not st.session_state.get(key):
        return
    job_id, cached = st.session_state[key]
    st.divider()
    if cached:
        st.info(T.CACHED)
    job = db.get_job(conn, job_id)
    got, wanted = (job or {}).get("params", {}).get("fetched_posts"), (job or {}).get(
        "params", {}).get("count")
    if got is not None and wanted and got < wanted:
        st.info(T.FEWER_THAN_REQUESTED.format(got=got, wanted=wanted))
    if job and job["params"].get("comments_error"):
        st.warning(T.COMMENTS_FAILED.format(err=job["params"]["comments_error"]))
    render_job(conn, job_id, key=key)


def comment_controls(settings, key):
    """خانة التعليقات، ومعها عدد المنشورات وعدد التعليقات لكل منشور."""
    with_comments = st.checkbox(T.WITH_COMMENTS, value=True, key=f"{key}_wc")
    top_n = per_post = None
    if with_comments:
        st.caption(T.COMMENTS_HELP)
        c1, c2 = st.columns(2)
        tops = sorted({3, 5, 10, 20, settings.top_posts_for_comments})
        pers = sorted({5, 10, 20, 30, 50, 100, 200, settings.max_comments_per_post})
        top_n = c1.selectbox(T.TOP_N_FIELD, tops,
                             index=tops.index(settings.top_posts_for_comments), key=f"{key}_top")
        per_post = c2.selectbox(T.PER_POST_FIELD, pers,
                                index=pers.index(settings.max_comments_per_post),
                                key=f"{key}_per")
    return with_comments, top_n, per_post


def page_hashtag(conn, settings):
    st.caption(T.HASHTAG_HELP)
    st.caption(T.X_FREE_NOTE + " " + T.FB_HASHTAG_NOTE)
    c1, c2 = st.columns(2)
    tag = c1.text_input(T.HASHTAG_FIELD, placeholder="#مثال")
    keywords = c2.text_input(T.KEYWORDS_FIELD)
    today = date.today()
    d_from = c1.date_input(T.DATE_FROM, value=today - timedelta(days=7), max_value=today)
    d_to = c2.date_input(T.DATE_TO, value=today, max_value=today)
    count = c1.selectbox(T.COUNT_FIELD, [50, 100, 200, 500])
    title = c2.text_input(T.JOB_TITLE, help=T.JOB_TITLE_HELP)
    with_comments, top_n, per_post = comment_controls(settings, "hashtag")
    refresh = st.checkbox(T.REFRESH)
    spec, problem = None, None
    if tag.strip():
        try:
            spec = jobs.hashtag_spec(tag, keywords, d_from, d_to, count, with_comments, title,
                                     top_n, per_post)
        except FetchError as exc:
            problem = str(exc)
    if problem:
        st.error(problem)
    allowed = fetch_controls(spec, settings)
    if st.button(T.START, type="primary", disabled=not allowed, key="hashtag_start"):
        start_fetch(conn, settings, spec, refresh, "hashtag_job")
    show_fetch_result(conn, "hashtag_job")


def page_page(conn, settings):
    st.caption(T.PAGE_HELP)
    url = st.text_input(T.PAGE_URL_FIELD,
                        placeholder="https://www.facebook.com/… أو https://x.com/… أو ‎@اسم")
    c1, c2 = st.columns(2)
    count = c1.selectbox(T.COUNT_FIELD, [20, 50])
    title = c2.text_input(T.JOB_TITLE, help=T.JOB_TITLE_HELP)
    with_comments, top_n, per_post = comment_controls(settings, "page")
    refresh = st.checkbox(T.REFRESH)
    spec = None
    if url.strip():
        try:
            spec = jobs.page_spec(url, count, with_comments, title, top_n, per_post)
            st.caption(T.DETECTED.format(platform=T.PLATFORM_NAMES[spec.platform]))
            if spec.platform == "x":
                st.caption(T.X_FREE_NOTE)
        except FetchError as exc:
            st.error(str(exc))
    allowed = fetch_controls(spec, settings)
    if st.button(T.START, type="primary", disabled=not allowed, key="page_start"):
        start_fetch(conn, settings, spec, refresh, "page_job")
    show_fetch_result(conn, "page_job")


def page_demo(conn, settings):
    st.caption(T.DEMO_HELP)
    other = st.file_uploader(T.DEMO_OTHER, type=["json"], key="demo_upload")
    try:
        if other is not None:
            job_id = demo.load_demo_file(conn, data=json.loads(other.getvalue() or b"{}"))
        else:
            job_id = demo.load_demo_file(conn)
    except (demo.DemoError, ValueError) as exc:
        st.error(str(exc))
        return
    if not job_id:
        st.info(T.DEMO_MISSING)
        return
    params = db.get_job(conn, job_id)["params"]
    st.success(T.DEMO_LOADED.format(
        source=T.SOURCE_AR.get(params.get("original_source"), T.NONE),
        date=fmt_date(params.get("original_created_at"))))
    st.divider()
    render_job(conn, job_id, key="demo")


PAGES = {T.PAGE_UPLOAD: page_upload, T.PAGE_HISTORY: page_history,
         T.PAGE_HASHTAG: page_hashtag, T.PAGE_PAGE: page_page,
         T.PAGE_OPINION: page_opinion, T.PAGE_DEMO: page_demo}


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
