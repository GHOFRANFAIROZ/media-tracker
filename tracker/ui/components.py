# tracker/ui/components.py
"""مكوّنات صفحة النتيجة: الملخص، والبطاقات، والرسوم، وقائمة المنشورات، والتصدير.

كل نص قادم من المنصات يُهرَّب (html.escape) قبل عرضه.
"""
import html
from datetime import datetime

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

from tracker.analysis import metrics
from tracker.analysis.summarizer import TEMPLATE_MODEL
from tracker.core import db, labels
from tracker.ui import texts as T
from tracker.ui.style import FONT, label_color

_MD_CHARS = {c: f"&#{ord(c)};" for c in "\\`*_{}[]()#+-.!|>~"}


def e(text):
    """نص آمن داخل st.markdown: تهريب HTML، ثم تحويل رموز Markdown إلى كيانات
    (وإلا تتحول أسطر تبدأ بـ «-» إلى قوائم، و«_» داخل الوسوم إلى خط مائل)،
    وتحويل الأسطر الجديدة إلى <br> بلا فراغات كبيرة."""
    out = html.escape(str(text or ""))
    out = "".join(_MD_CHARS.get(ch, ch) for ch in out)
    lines = [ln.strip() for ln in out.splitlines()]
    compact = []
    for ln in lines:  # سطر فارغ واحد على الأكثر بين الفقرات
        if ln or (compact and compact[-1]):
            compact.append(ln)
    return "<br>".join(compact).strip()


def link_attr(url):
    """رابط للسمة href: تهريب HTML فقط (دون تحويل رموز Markdown في الرابط)."""
    return html.escape(str(url or ""), quote=True)


def pct(x):
    return T.NONE if x is None else f"{round(x * 100)}%"


def fmt_date(value, with_time=True):
    if not value:
        return T.NONE
    try:
        d = datetime.fromisoformat(str(value))
    except ValueError:
        return str(value)
    return d.strftime("%Y-%m-%d %H:%M") if with_time else d.strftime("%Y-%m-%d")


def badge(row):
    lid = row.get("label_id")
    if not lid:
        return f'<span class="tr-badge outline">{T.UNCLASSIFIED}</span>'
    if not metrics.is_classified(row):
        return (f'<span class="tr-badge outline">{e(labels.label_ar(lid))} — '
                f'{T.UNCERTAIN}</span>')
    return (f'<span class="tr-badge" style="background:{label_color(lid)}">'
            f'{e(labels.label_ar(lid))}</span>')


# ------------------------------------------------------------------ أعلى الصفحة


def job_header(job):
    title = job["params"].get("title") or job["params"].get("query") or f"#{job['id']}"
    st.subheader(title)
    st.caption(" · ".join([
        T.TYPE_AR.get(job["type"], job["type"]), T.PLATFORM_AR.get(job["platform"], ""),
        T.SOURCE_AR.get(job["source"], ""), fmt_date(job["created_at"]),
        T.STATUS.get(job["status"], job["status"])]))


def summary_box(summary):
    if not summary:
        return
    lines = "<br>".join(e(ln) for ln in summary["text_ar"].splitlines())
    note = f" {T.SUMMARY_TEMPLATE_NOTE}" if summary.get("model") == TEMPLATE_MODEL else ""
    st.markdown(f"#### {T.SUMMARY_TITLE}")
    st.markdown(f'<div class="tr-summary">{lines}</div>'
                f'<div class="tr-disclaimer">{T.DISCLAIMER}{e(note)}</div>',
                unsafe_allow_html=True)


def days_ar(n):
    """تمييز العدد بالعربية: يوم واحد، يومان، 3 أيام، 11 يوماً."""
    if n == 1:
        return "يوم واحد"
    if n == 2:
        return "يومان"
    if 3 <= n <= 10:
        return f"{n} أيام"
    return f"{n} يوماً"


def _card(col, key, value, sub="", small=False):
    cls = "v small" if small else "v"
    col.markdown(f'<div class="tr-card"><div class="k">{e(key)}</div>'
                 f'<div class="{cls}">{e(str(value))}</div><div class="s">{e(sub)}</div></div>',
                 unsafe_allow_html=True)


def metric_cards(stats):
    per = stats["period"]
    top = stats.get("top_ignition")
    c = st.columns(4)
    _card(c[0], T.CARD_POSTS, stats["n_posts"])
    _card(c[1], T.CARD_HARMFUL, pct(stats["harmful_pct"]),
          f"{T.CARD_TREND}: {stats['trend']['direction']}")
    ign_sub = ""
    if top:
        ign_sub = T.SAMPLE_N.format(n=top["n"])
        if top["small_sample"]:
            ign_sub += f" · {T.SMALL_SAMPLE}"
    _card(c[2], T.CARD_IGNITION, pct(top["index"]) if top else T.NONE, ign_sub)
    _card(c[3], T.CARD_PERIOD, days_ar(per["days"]) if per["start"] else T.NONE,
          T.PERIOD_RANGE.format(start=fmt_date(per["start"], False),
                                end=fmt_date(per["end"], False)) if per["start"] else "")
    st.write("")
    c = st.columns(4)
    cm = stats["comments"]
    _card(c[0], T.CARD_UNCERTAIN, stats["n_uncertain"])
    _card(c[1], T.CARD_COMMENTS, cm["classified"], f"{pct(cm['harmful_pct'])} منها ضار"
          if cm["classified"] else "")
    _card(c[2], T.CARD_COMPLETENESS, pct(cm["completeness"]))
    tags = "، ".join(t["tag"] for t in stats.get("top_hashtags", [])[:3])
    _card(c[3], T.CARD_TAGS, tags or T.NONE, small=True)


# ------------------------------------------------------------------ الرسوم

_LAYOUT = dict(font=dict(family=FONT, size=13), margin=dict(l=10, r=10, t=40, b=10),
               plot_bgcolor="#ffffff", paper_bgcolor="#ffffff", height=360)


def labels_chart(stats):
    rows = list(reversed(stats["labels"]))  # الأفقي يرسم من الأسفل
    fig = go.Figure(go.Bar(
        y=[d["label_ar"] for d in rows], x=[d["count"] for d in rows], orientation="h",
        marker_color=[label_color(d["label_id"]) for d in rows],
        text=[f"{d['count']} ({pct(d['pct'])})" for d in rows], textposition="outside",
        cliponaxis=False, hovertemplate="%{y}: %{x}<extra></extra>"))
    top = max([d["count"] for d in rows] + [1])
    layout = {**_LAYOUT, "margin": dict(l=200, r=20, t=40, b=10)}  # مساحة لأسماء الوسوم
    fig.update_layout(title=T.CHART_LABELS, **layout)
    fig.update_xaxes(gridcolor="#f1f5f9", range=[0, top * 1.3])
    fig.update_yaxes(ticksuffix="  ")
    return fig


def timeline_chart(stats):
    tl = stats["timeline"]
    pts = tl["points"]
    fig = make_subplots(specs=[[{"secondary_y": True}]])
    fig.add_trace(go.Bar(x=[p["bucket"] for p in pts], y=[p["count"] for p in pts],
                         name=T.AXIS_COUNT, marker_color="#94a3b8"), secondary_y=False)
    fig.add_trace(go.Scatter(x=[p["bucket"] for p in pts],
                             y=[p["harmful_pct"] * 100 for p in pts], name=T.AXIS_HARMFUL,
                             mode="lines+markers", line=dict(color="#b91c1c", width=3)),
                  secondary_y=True)
    title = T.CHART_TIMELINE_HOUR if tl["granularity"] == "hour" else T.CHART_TIMELINE_DAY
    layout = {**_LAYOUT, "margin": dict(l=10, r=45, t=40, b=10)}
    fig.update_layout(title=title, legend=dict(orientation="h", y=-0.2), **layout)
    if tl["granularity"] == "hour":  # فئات نصية: لا تكرار للتسميات ولا ساعات فارغة مضلِّلة
        fig.update_xaxes(type="category", tickangle=0,
                         tickvals=[p["bucket"] for p in pts],
                         ticktext=[p["bucket"][5:].replace(" ", "<br>") for p in pts])
    else:
        fig.update_xaxes(type="date", tickformat="%Y-%m-%d")
    fig.update_yaxes(secondary_y=False, gridcolor="#f1f5f9", rangemode="tozero")
    fig.update_yaxes(secondary_y=True, range=[0, 100], dtick=25, ticksuffix="%",
                     showgrid=False)
    return fig


def charts(stats):
    c1, c2 = st.columns(2)
    c1.plotly_chart(labels_chart(stats), use_container_width=True)
    c2.plotly_chart(timeline_chart(stats), use_container_width=True)


# ------------------------------------------------------------------ المنشورات


def post_card(post, ign):
    gap = bool(ign and ign["gap"])
    author = " ".join(x for x in [e(post.get("author_name") or ""),
                                  f"@{e(post['author_handle'])}"
                                  if post.get("author_handle") and post["platform"] == "x"
                                  else ""] if x)
    link = (f' · <a href="{link_attr(post["url"])}" target="_blank" rel="noopener">'
            f'{T.OPEN_ORIGINAL}</a>') if post.get("url", "").startswith("http") else ""
    eng = [f"{post.get('likes') or 0} {T.LIKES}", f"{post.get('reposts') or 0} {T.REPOSTS}",
           f"{post.get('replies_count') or 0} {T.REPLIES}"]
    if post.get("views"):
        eng.append(f"{post['views']} {T.VIEWS}")
    pills = ""
    if ign and ign["index"] is not None:
        hot = "hot" if ign["index"] >= metrics.IGNITION_GAP_THRESHOLD else ""
        pills += (f'<span class="tr-pill {hot}">'
                  f'{T.IGNITION_BADGE.format(pct=pct(ign["index"]), n=ign["n"])}</span>')
        if ign["small_sample"]:
            pills += f'<span class="tr-pill">{T.SMALL_SAMPLE}</span>'
    if gap:
        pills += f'<span class="tr-pill hot">{T.GAP_BADGE}</span>'
    reason = (f'<div class="reason">{e(post["reason_ar"])}</div>'
              if post.get("reason_ar") else "")
    st.markdown(
        f'<div class="tr-post{" gap" if gap else ""}">'
        f'<div class="meta">{author} · {fmt_date(post.get("created_at"))}{link}</div>'
        f'<div class="text">{e(post.get("text") or "")}</div>'
        f'<div class="eng">{" · ".join(eng)}</div>'
        f'<div style="margin-top:.5rem">{badge(post)}{pills}</div>{reason}</div>',
        unsafe_allow_html=True)


def comments_block(comments, ign):
    with st.expander(T.COMMENTS_EXPANDER.format(n=len(comments))):
        st.caption(T.COMMENTS_NOTE + (" " + T.COMPLETENESS.format(
            fetched=ign["fetched"], total=ign["platform_count"])
            if ign and ign.get("platform_count") else ""))
        ordered = sorted(comments, key=lambda c: (not metrics.is_harmful_row(c),
                                                  not metrics.is_classified(c)))
        for c in ordered:
            st.markdown(f'<div class="tr-comment"><div class="text">{e(c.get("text") or "")}'
                        f'</div><div>{badge(c)}</div></div>', unsafe_allow_html=True)


def posts_section(posts, comments, stats, key):
    st.markdown(f"#### {T.POSTS_TITLE}")
    ign = stats["ignition"]
    if stats["gap_posts"]:
        st.markdown(f'<div class="tr-gap-alert">{T.GAP_ALERT.format(n=len(stats["gap_posts"]))}'
                    f'</div>', unsafe_allow_html=True)
        st.write("")
    present = [d["label_id"] for d in stats["labels"] if d["count"]]
    c1, c2, c3 = st.columns([3, 2, 2])
    chosen = c1.multiselect(T.FILTER_LABELS, present, format_func=labels.label_ar,
                            placeholder=T.ALL_LABELS, key=f"{key}_labels")
    sort = c2.selectbox(T.SORT_BY, T.SORTS, key=f"{key}_sort")
    only_gaps = c3.checkbox(T.ONLY_GAPS, key=f"{key}_gaps",
                            disabled=not stats["gap_posts"])

    rows = [p for p in posts if not chosen or p.get("label_id") in chosen]
    if only_gaps:
        rows = [p for p in rows if p["post_id"] in stats["gap_posts"]]
    if sort == T.SORT_NEWEST:
        rows.sort(key=lambda p: p.get("created_at") or "", reverse=True)
    elif sort == T.SORT_IGNITION:
        rows.sort(key=lambda p: ((ign.get(p["post_id"]) or {}).get("index") or -1,
                                 metrics.engagement(p)), reverse=True)
    else:
        rows.sort(key=metrics.engagement, reverse=True)

    total = len(rows)
    limit = 20
    if total > 20:
        options = [n for n in (20, 50, 100, 200) if n < total] + [total]
        limit = st.selectbox(T.SHOW_COUNT, options, key=f"{key}_limit",
                             format_func=lambda n: T.SHOW_ALL.format(n=n) if n == total
                             else str(n))
    st.caption(T.SHOWING.format(shown=min(limit, total), total=total))

    by_post = {}
    for c in comments:
        if c.get("is_direct") and c.get("label_id"):
            by_post.setdefault(c["post_id"], []).append(c)
    for p in rows[:limit]:
        post_card(p, ign.get(p["post_id"]))
        if p["post_id"] in by_post:
            comments_block(by_post[p["post_id"]], ign.get(p["post_id"]))


# ------------------------------------------------------------------ التصدير


def export_csv(posts, stats):
    ign = stats["ignition"]
    rows = []
    for p in posts:
        i = ign.get(p["post_id"]) or {}
        rows.append({
            **{k: p.get(k) for k in ("post_id", "platform", "created_at", "author_handle",
                                     "author_name", "text", "url", "likes", "reposts",
                                     "replies_count")},
            "engagement": metrics.engagement(p),
            "label_ar": (labels.label_ar(p["label_id"]) + ("" if metrics.is_classified(p)
                                                           else f" ({T.UNCERTAIN})"))
            if p.get("label_id") else T.UNCLASSIFIED,
            "harmful": T.YES if metrics.is_harmful_row(p) else T.NO,
            "reason_ar": p.get("reason_ar"), "confidence": p.get("confidence"),
            "ignition": i.get("index"), "ignition_n": i.get("n"),
        })
    df = pd.DataFrame(rows, columns=list(T.CSV_COLS)).rename(columns=T.CSV_COLS)
    return df.to_csv(index=False).encode("utf-8-sig")  # utf-8-sig ليظهر العربي في Excel


# ------------------------------------------------------------------ الصفحة كاملة


def render_job(conn, job_id, key="job"):
    job = db.get_job(conn, job_id)
    if not job:
        return
    job_header(job)
    posts = db.posts_with_labels(conn, job_id)
    comments = db.comments_with_labels(conn, job_id)
    summary = db.latest_summary(conn, job_id)
    if job["status"] != "done":
        st.info(T.NOT_ANALYZED)
        if job.get("error"):
            st.caption(job["error"])
    stats = metrics.compute(posts, comments)
    summary_box(summary)
    st.write("")
    metric_cards(stats)
    st.write("")
    charts(stats)
    posts_section(posts, comments, stats, key=f"{key}_{job_id}")
    st.download_button(T.EXPORT, export_csv(posts, stats), file_name=f"job_{job_id}.csv",
                       mime="text/csv", key=f"{key}_{job_id}_csv")
    return job
