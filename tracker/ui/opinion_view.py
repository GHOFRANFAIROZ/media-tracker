# tracker/ui/opinion_view.py
"""صفحة «آراء الجمهور»: تحليل جديد من نتائج الجلب، وعرض التقرير، وتنزيل ورقة PDF."""
import json

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from tracker.analysis.classifier import ClassifierError
from tracker.core import db
from tracker.opinion import pipeline, report_pdf, store, vocab
from tracker.opinion.engine import TEMPLATE_MODEL, OpinionEngine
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


def new_analysis(conn, settings):
    st.markdown(f"#### {T.OP_NEW}")
    jobs = [j for j in db.list_jobs(conn) if j["status"] == "done"]
    if not jobs:
        st.info(T.OP_NO_JOBS)
        return
    event = st.text_input(T.OP_EVENT, placeholder=T.OP_EVENT_PH, key="op_event")
    by_id = {j["id"]: j for j in jobs}
    chosen = st.multiselect(T.OP_JOBS, list(by_id), format_func=lambda i: job_label(by_id[i]),
                            help=T.OP_JOBS_HELP, key="op_jobs")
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
    with st.status(T.OP_STAGE_FRAME, expanded=True) as status:
        bar = st.progress(0.0, text=T.OP_STAGE_FRAME)

        def progress(stage, done, total):
            if stage == "frame":
                bar.progress(0.02, text=T.OP_STAGE_FRAME)
            elif stage == "brief":
                bar.progress(1.0, text=T.OP_STAGE_BRIEF)
            else:
                bar.progress(min(1.0, done / max(total, 1)),
                             text=T.OP_STAGE_EXTRACT.format(done=done, total=total))
        try:
            report_id = pipeline.run_opinion(conn, chosen, event, eng, progress=progress)
        except pipeline.OpinionError as exc:
            status.update(label=str(exc), state="error")
            return
        except Exception as exc:  # تُعرض رسالة عربية بدل تفاصيل تقنية
            status.update(label=T.FAILED.format(err=str(exc)[:200]), state="error")
            return
        bar.empty()
        status.update(label=T.OP_DONE, state="complete", expanded=False)
    st.session_state[KEY] = report_id  # يُفتح التقرير الجديد في القائمة أدناه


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
                             vocab.STANCES), use_container_width=True)
    if s.get("by_kind"):
        st.markdown(f"#### {T.OP_BY_KIND}")
        st.plotly_chart(_stacked(list(s["by_kind"].items()),
                                 ("POSITIVE", "NEUTRAL", "NEGATIVE"), vocab.SENTIMENTS),
                        use_container_width=True)

    st.markdown(f"#### {T.OP_TOPICS}")
    topics = pd.DataFrame([{**t, "pct": pct(t["pct"])} for t in s["topics"]],
                          columns=list(T.OP_TOPIC_COLS)).rename(columns=T.OP_TOPIC_COLS)
    st.dataframe(topics, hide_index=True, use_container_width=True)

    st.markdown(f"#### {T.OP_DEMANDS}")
    if s["demands"]:
        st.caption(T.OP_DEMAND_SHARE.format(pct=pct(s["demand_share"])))
        st.plotly_chart(_bar(s["demands"]), use_container_width=True)
    else:
        st.caption(T.OP_NO_DEMANDS)

    if len(s.get("timeline") or []) > 1:
        st.markdown(f"#### {T.OP_TIMELINE}")
        st.plotly_chart(_timeline(s["timeline"]), use_container_width=True)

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
