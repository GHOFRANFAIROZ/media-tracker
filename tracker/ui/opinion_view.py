# tracker/ui/opinion_view.py
"""صفحة «آراء الجمهور»: تحليل جديد من نتائج الجلب، وعرض التقرير، وتنزيل ورقة PDF."""
import json
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from tracker.analysis.classifier import ClassifierError
from tracker.core import db
from tracker.opinion import pipeline, report_pdf, store, topic, vocab
from tracker.opinion.engine import TEMPLATE_MODEL, OpinionEngine
from tracker.pipeline import jobs
from tracker.sources import apify_runner
from tracker.sources.base import FetchError
from tracker.ui import texts as T
from tracker.ui.components import _card, e, fmt_date, pct
from tracker.ui.style import FONT

COLORS = {"POSITIVE": "#0f766e", "NEGATIVE": "#b45309", "NEUTRAL": "#94a3b8",
          "SUPPORT": "#0f766e", "OPPOSE": "#b45309", "NONE": "#94a3b8"}
_LAYOUT = dict(font=dict(family=FONT, size=13), margin=dict(l=10, r=10, t=30, b=10),
               plot_bgcolor="#ffffff", paper_bgcolor="#ffffff")
KEY = "opinion_report"


def job_label(job):
    params = json.loads(job.get("params_json") or "{}")
    title = params.get("title") or params.get("query") or T.NONE
    return T.JOB_LABEL.format(id=job["id"], title=title,
                              type=T.TYPE_AR.get(job["type"], job["type"]),
                              created=fmt_date(job["created_at"]))


def engine(settings):
    try:
        return OpinionEngine.from_settings(settings)
    except ClassifierError:
        return None


# ------------------------------------------------------------------ تحليل جديد


def _progress(bar):
    def progress(stage, done, total):
        if stage == "fetch_posts":
            bar.progress(0.03, text=T.STAGE_FETCH_POSTS)
        elif stage == "fetch_comments":
            bar.progress(0.08, text=T.STAGE_FETCH_COMMENTS)
        elif stage == "frame":
            bar.progress(0.1, text=T.OP_STAGE_FRAME)
        elif stage == "brief":
            bar.progress(1.0, text=T.OP_STAGE_BRIEF)
        elif stage == "extract":
            bar.progress(min(1.0, done / max(total, 1)),
                         text=T.OP_STAGE_EXTRACT.format(done=done, total=total))
    return progress


def _run(label, fn):
    """يشغّل fn(progress) داخل مربع حالة. يرجع ناتجها، أو None عند الفشل."""
    with st.status(label, expanded=True) as status:
        bar = st.progress(0.0, text=label)
        try:
            out = fn(_progress(bar))
        except (pipeline.OpinionError, FetchError) as exc:
            bar.empty()
            status.update(label=str(exc), state="error")
            return None
        except Exception as exc:  # تُعرض رسالة عربية بدل تفاصيل تقنية
            bar.empty()
            status.update(label=T.FAILED.format(err=str(exc)[:200]), state="error")
            return None
        bar.empty()
        status.update(label=T.OP_DONE, state="complete", expanded=False)
    return out


def comment_choices(settings, key):
    with_comments = st.checkbox(T.WITH_COMMENTS, value=True, key=f"{key}_wc")
    top_n = per_post = None
    if with_comments:
        c1, c2 = st.columns(2)
        tops = sorted({3, 5, 10, 20, settings.top_posts_for_comments})
        pers = sorted({5, 10, 20, 30, 50, 100, 200, settings.max_comments_per_post})
        top_n = c1.selectbox(T.TOP_N_FIELD, tops,
                             index=tops.index(settings.top_posts_for_comments), key=f"{key}_top")
        per_post = c2.selectbox(T.PER_POST_FIELD, pers,
                                index=pers.index(settings.max_comments_per_post),
                                key=f"{key}_per")
    return with_comments, top_n, per_post


def _pages_file(settings):
    return Path(settings.db_path).parent / "fb_pages.txt"


def saved_pages(settings):
    """قائمة صفحات فيسبوك الثابتة (تُكتب مرة واحدة، وتُحفظ على الجهاز خارج git)."""
    try:
        return _pages_file(settings).read_text(encoding="utf-8")
    except OSError:
        return ""


def save_pages(settings, pages):
    try:
        f = _pages_file(settings)
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("\n".join(pages), encoding="utf-8")
    except OSError:
        pass


def topic_analysis(conn, settings):
    """موضوع جديد: الكلمات والنطاق والفترة، ثم جلب وقراءة آراء بزر واحد."""
    st.caption(T.OP_TOPIC_HELP)
    event = st.text_input(T.OP_EVENT, placeholder=T.OP_EVENT_PH2, key="tp_event")
    names = st.multiselect(T.OP_PLATFORMS_FIELD, list(T.OP_PLATFORMS), default=[T.OP_YT],
                           help=T.OP_PLATFORMS_HELP, key="tp_platforms")
    platforms = [T.OP_PLATFORMS[n] for n in names]
    words, pages, require_place = "", [], False
    words = st.text_input(T.OP_WORDS, placeholder=T.OP_WORDS_PH, help=T.OP_WORDS_HELP,
                          key="tp_words")
    if "facebook" in platforms:
        pages = topic.parse_pages(st.text_area(T.OP_PAGES, value=saved_pages(settings),
                                               placeholder=T.OP_PAGES_PH,
                                               help=T.OP_PAGES_HELP, key="tp_pages"))
        if st.checkbox(T.OP_SAVE_PAGES, key="tp_save_pages") and pages:
            save_pages(settings, pages)
        st.caption(T.OP_FB_NOTE.format(n=topic.FB_POSTS_FILTERED, max=topic.MAX_FB_PAGES,
                                       posts=topic.MAX_FB_POST_LINKS))
    c1, c2, c3 = st.columns(3)
    country = c1.text_input(T.OP_COUNTRY, value="سوريا", key="tp_country")
    region = c2.text_input(T.OP_REGION, placeholder=T.OP_REGION_PH, key="tp_region")
    group = c3.text_input(T.OP_GROUP, placeholder=T.OP_GROUP_PH, help=T.OP_GROUP_HELP,
                          key="tp_group")
    today = date.today()
    c1, c2 = st.columns(2)
    d_from = c1.date_input(T.DATE_FROM, value=today - timedelta(days=7), max_value=today,
                           key="tp_from")
    d_to = c2.date_input(T.DATE_TO, value=today, max_value=today, key="tp_to")
    yt_videos, yt_per = topic.YT_VIDEOS, topic.YT_PER_VIDEO
    if "youtube" in platforms:
        c1, c2 = st.columns(2)
        yt_videos = c1.selectbox(T.OP_YT_VIDEOS, [20, 40, 60, 80], index=1, key="tp_ytv")
        yt_per = c2.selectbox(T.OP_YT_PER, [30, 50, 100], index=1, key="tp_ytp")
        st.caption(T.OP_YT_NOTE)
        if not settings.youtube_api_key:
            st.warning(T.OP_NO_YT_KEY)
    count = 50
    if "x" in platforms:
        require_place = st.checkbox(T.OP_REQUIRE_PLACE, help=T.OP_REQUIRE_PLACE_HELP,
                                    key="tp_place")
        count = st.selectbox(T.COUNT_FIELD, [50, 100, 200, 500], key="tp_count")
        st.caption(T.X_FREE_NOTE)
    with_comments, top_n, per_post = True, None, None
    if {"facebook", "x"} & set(platforms):
        with_comments, top_n, per_post = comment_choices(settings, "tp")

    spec = topic.TopicSpec(event=event, platform=(platforms or ["youtube"])[0],
                           platforms=platforms, words=words, pages=pages,
                           country=country, region=region, group=group,
                           require_place=require_place, date_from=d_from, date_to=d_to,
                           count=count, with_comments=with_comments, top_n=top_n,
                           per_post=per_post, yt_videos=yt_videos, yt_per_video=yt_per)
    allowed = False
    needs_apify = bool({"facebook", "x"} & set(platforms))
    if needs_apify and not settings.apify_token:
        st.warning(T.NO_APIFY)
    elif event.strip() and platforms and (words.strip() or pages):
        try:
            est = topic.estimate(spec, settings)
            st.info(T.EST_FETCH.format(**est))
            st.caption(T.CAP_NOTE.format(cap=settings.max_usd_per_job))
            allowed = est["total"] <= settings.max_usd_per_job
            if not allowed:
                st.error(jobs.MSG_TOO_COSTLY.format(usd=est["total"],
                                                    cap=settings.max_usd_per_job))
        except FetchError as exc:
            st.error(str(exc))
    if not st.button(T.OP_TOPIC_START, type="primary", disabled=not allowed, key="tp_start"):
        return
    eng = engine(settings)
    if eng is None:
        st.error(T.NO_KEY)
        return
    runner = (apify_runner.ApifyRunner(settings.apify_token, max_usd=settings.max_usd_per_job)
              if needs_apify else None)
    out = _run(T.STAGE_FETCH_POSTS,
               lambda progress: topic.run_topic(conn, settings, spec, runner, eng,
                                                progress=progress))
    if out:
        report_id, _, errors = out
        for err in errors:
            st.warning(T.OP_SOURCE_FAILED.format(err=err))
        st.session_state[KEY] = report_id


def saved_analysis(conn, settings):
    jobs_ = [j for j in db.list_jobs(conn) if j["status"] in ("done", "pending")]
    if not jobs_:
        st.info(T.OP_NO_JOBS)
        return
    event = st.text_input(T.OP_EVENT, placeholder=T.OP_EVENT_PH, key="op_event")
    by_id = {j["id"]: j for j in jobs_}
    chosen = st.multiselect(T.OP_JOBS, list(by_id), format_func=lambda i: job_label(by_id[i]),
                            help=T.OP_JOBS_HELP, key="op_jobs")
    c1, c2, c3 = st.columns(3)
    scope = {"country": c1.text_input(T.OP_COUNTRY, value="سوريا", key="op_country"),
             "region": c2.text_input(T.OP_REGION, placeholder=T.OP_REGION_PH, key="op_region"),
             "group": c3.text_input(T.OP_GROUP, placeholder=T.OP_GROUP_PH, key="op_group")}
    if chosen:
        items = pipeline.gather_items(conn, chosen)
        posts = sum(1 for i in items if i["item_type"] == "post")
        st.info(T.OP_EST.format(n=len(items), posts=posts, comments=len(items) - posts,
                                usd=pipeline.estimate_usd(len(items))))
        if len(items) >= pipeline.MAX_ITEMS:
            st.caption(T.OP_CAPPED.format(cap=pipeline.MAX_ITEMS))
    ready = bool(event.strip() and chosen)
    if not st.button(T.OP_START, type="primary", disabled=not ready, key="op_start"):
        return
    eng = engine(settings)
    if eng is None:
        st.error(T.NO_KEY)
        return
    report_id = _run(T.OP_STAGE_FRAME, lambda progress: pipeline.run_opinion(
        conn, chosen, event, eng, progress=progress, scope=scope))
    if report_id:
        st.session_state[KEY] = report_id


def new_analysis(conn, settings):
    st.markdown(f"#### {T.OP_NEW}")
    mode = st.radio(T.OP_MODE, [T.OP_MODE_TOPIC, T.OP_MODE_SAVED], horizontal=True,
                    key="op_mode")
    if mode == T.OP_MODE_TOPIC:
        topic_analysis(conn, settings)
    else:
        saved_analysis(conn, settings)


# ------------------------------------------------------------------ عرض التقرير


def _bar(rows, color="#1e3a5f"):
    rows = list(reversed(rows))  # الأفقي يرسم من الأسفل
    fig = go.Figure(go.Bar(y=[r["name"] for r in rows], x=[r["count"] for r in rows],
                           orientation="h", marker_color=color, cliponaxis=False,
                           text=[f"{r['count']} ({pct(r['pct'])})" for r in rows],
                           textposition="outside", hovertemplate="%{y}: %{x}<extra></extra>"))
    top = max([r["count"] for r in rows] + [1])
    fig.update_layout(**{**_LAYOUT, "margin": dict(l=230, r=20, t=10, b=10)},
                      height=60 + 34 * len(rows))
    fig.update_xaxes(gridcolor="#f1f5f9", range=[0, top * 1.3])
    fig.update_yaxes(ticksuffix="  ")
    return fig


def _stacked(groups, keys, names):
    """groups: [(الاسم، التوزيع)] → أشرطة أفقية مكدّسة بالنِّسب."""
    fig = go.Figure()
    for k in keys:
        fig.add_trace(go.Bar(
            y=[g for g, _ in groups], x=[{d["key"]: d for d in dist}[k]["pct"] * 100
                                         for _, dist in groups],
            name=names[k], orientation="h", marker_color=COLORS[k],
            text=[pct({d["key"]: d for d in dist}[k]["pct"]) for _, dist in groups],
            textposition="inside", hovertemplate="%{y}: %{x:.0f}%<extra></extra>"))
    fig.update_layout(barmode="stack", height=110 + 45 * len(groups),
                      legend=dict(orientation="h", y=-0.35, x=1, xanchor="right"),
                      **{**_LAYOUT, "margin": dict(l=120, r=10, t=10, b=10)})
    fig.update_xaxes(range=[0, 100], ticksuffix="%", gridcolor="#f1f5f9")
    fig.update_yaxes(ticksuffix="  ")
    return fig


def _timeline(days):
    fig = go.Figure()
    for k in ("NEGATIVE", "NEUTRAL", "POSITIVE"):
        fig.add_trace(go.Bar(x=[d["day"] for d in days], y=[d[k] for d in days],
                             name=vocab.sentiment_ar(k), marker_color=COLORS[k]))
    fig.update_layout(barmode="stack", height=320, legend=dict(orientation="h", y=-0.25),
                      **_LAYOUT)
    fig.update_xaxes(type="date", tickformat="%Y-%m-%d")
    fig.update_yaxes(gridcolor="#f1f5f9")
    return fig


def export_csv(rows):
    out = []
    for r in rows:
        out.append({**{k: r.get(k) for k in T.OP_CSV_COLS},
                    "item_type": T.OP_KIND_AR.get(r.get("item_type"), ""),
                    "relevant": T.YES if r.get("relevant") else T.NO,
                    "sentiment": vocab.sentiment_ar(r.get("sentiment")),
                    "stance": vocab.stance_ar(r.get("stance")),
                    "confidence": r.get("confidence")})
    df = pd.DataFrame(out, columns=list(T.OP_CSV_COLS)).rename(columns=T.OP_CSV_COLS)
    return df.to_csv(index=False).encode("utf-8-sig")


def render_report(conn, report_id):
    rep = store.get_report(conn, report_id)
    if not rep:
        return
    s = rep["stats"]
    st.subheader(rep["event"])
    st.caption(T.OP_SAMPLE_LINE.format(posts=s["n_posts"], comments=s["n_comments"],
                                       rel=s["n_relevant"], irr=s["n_irrelevant"],
                                       unc=s["n_uncertain"]))
    if rep["meta"].get("synthetic"):
        st.warning(T.OP_SYNTHETIC)
    if s.get("small_sample"):
        st.info(T.OP_SMALL)
    if rep["frame"].get("fallback"):
        st.caption(T.OP_FRAME_FALLBACK)
    errors = rep["meta"].get("engine_errors") or []
    if errors and s.get("n_uncertain"):
        st.error(T.OP_ENGINE_FAILED.format(n=s["n_uncertain"], total=s["n_items"]))
        with st.expander(T.OP_ENGINE_DETAILS):
            st.code("\n".join(errors), language=None)

    c1, c2 = st.columns(2)
    pdf = report_pdf.build_pdf(rep)
    c1.download_button(T.OP_PDF, pdf, file_name=report_pdf.file_name(rep),
                       mime="application/pdf", type="primary", key=f"op_pdf_{report_id}")
    c2.download_button(T.OP_CSV, export_csv(store.report_rows(conn, report_id)),
                       file_name=f"opinion_{report_id}.csv", mime="text/csv",
                       key=f"op_csv_{report_id}")

    note = f" {T.OP_TEMPLATE_NOTE}" if rep.get("brief_model") == TEMPLATE_MODEL else ""
    st.markdown(f"#### {T.OP_OVERVIEW}")
    st.markdown(f'<div class="tr-summary">{e(rep.get("overview_ar"))}</div>'
                f'<div class="tr-disclaimer">{T.DISCLAIMER}{e(note)}</div>',
                unsafe_allow_html=True)
    if not s.get("n_relevant"):
        return
    st.write("")
    sent = {d["key"]: d for d in s["sentiment"]}
    cols = st.columns(4)
    sub = T.OP_CARD_SUB.format(n=s["n_relevant"])
    _card(cols[0], T.OP_CARD_POS, pct(sent["POSITIVE"]["pct"]), sub)
    _card(cols[1], T.OP_CARD_NEG, pct(sent["NEGATIVE"]["pct"]), sub)
    _card(cols[2], T.OP_CARD_NEU, pct(sent["NEUTRAL"]["pct"]), sub)
    _card(cols[3], T.OP_CARD_N, s["n_relevant"], T.SMALL_SAMPLE if s["small_sample"] else "")

    st.markdown(f"#### {T.OP_STANCE}")
    st.plotly_chart(_stacked([("", s["stance"])], ("SUPPORT", "NONE", "OPPOSE"),
                             vocab.STANCES), width="stretch")
    if s.get("by_kind"):
        st.markdown(f"#### {T.OP_BY_KIND}")
        st.plotly_chart(_stacked(list(s["by_kind"].items()),
                                 ("POSITIVE", "NEUTRAL", "NEGATIVE"), vocab.SENTIMENTS),
                        width="stretch")

    st.markdown(f"#### {T.OP_TOPICS}")
    topics = pd.DataFrame([{**t, "pct": pct(t["pct"])} for t in s["topics"]],
                          columns=list(T.OP_TOPIC_COLS)).rename(columns=T.OP_TOPIC_COLS)
    st.dataframe(topics, hide_index=True, width="stretch")

    st.markdown(f"#### {T.OP_DEMANDS}")
    if s["demands"]:
        st.caption(T.OP_DEMAND_SHARE.format(pct=pct(s["demand_share"])))
        st.plotly_chart(_bar(s["demands"]), width="stretch")
    else:
        st.caption(T.OP_NO_DEMANDS)

    if len(s.get("timeline") or []) > 1:
        st.markdown(f"#### {T.OP_TIMELINE}")
        st.plotly_chart(_timeline(s["timeline"]), width="stretch")

    if s.get("examples"):
        st.markdown(f"#### {T.OP_EXAMPLES}")
        for ex in s["examples"]:
            tag = " · ".join([vocab.sentiment_ar(ex["sentiment"]),
                              T.OP_KIND_AR.get(ex["kind"], ""), ex.get("topic") or ""])
            st.markdown(f'<div class="tr-comment" style="border-right-color:'
                        f'{COLORS.get(ex["sentiment"], "#e2e8f0")}">'
                        f'<div class="tr-disclaimer">{e(tag)}</div>'
                        f'<div class="text">«{e(ex["text"])}»</div></div>',
                        unsafe_allow_html=True)

    if rep.get("insights"):
        st.markdown(f"#### {T.OP_INSIGHTS}")
        st.markdown("<br>".join(f"• {e(x)}" for x in rep["insights"]),
                    unsafe_allow_html=True)


# ------------------------------------------------------------------ الصفحة


def page_opinion(conn, settings):
    st.caption(T.OP_HELP)
    new_analysis(conn, settings)
    st.divider()
    st.markdown(f"#### {T.OP_PREVIOUS}")
    if st.button(T.OP_DEMO_LOAD, key="op_demo"):
        try:
            demo_id = pipeline.load_demo(conn)
        except pipeline.OpinionError as exc:
            st.error(str(exc))
            demo_id = None
        if demo_id:
            st.session_state[KEY] = demo_id
        elif demo_id is None:
            st.info(T.OP_DEMO_MISSING)
    reports = store.list_reports(conn)
    if not reports:
        return
    by_id = {r["id"]: r for r in reports}
    if st.session_state.get(KEY) in by_id:  # تقرير جديد أو مثال العرض: يُختار تلقائياً
        st.session_state["op_pick"] = st.session_state.pop(KEY)
    report_id = st.selectbox(
        T.OP_PICK, list(by_id),
        format_func=lambda i: T.OP_REPORT_LABEL.format(
            id=i, event=by_id[i]["event"], n=by_id[i]["stats"].get("n_relevant", 0),
            created=fmt_date(by_id[i]["created_at"])), key="op_pick")
    if by_id[report_id]["source"] != "demo":
        if st.button(T.OP_DEMO_SAVE, key=f"op_demo_save_{report_id}"):
            st.success(T.OP_DEMO_SAVED.format(path=pipeline.save_demo(conn, report_id)))
    st.divider()
    render_report(conn, report_id)
