# tracker/pipeline/jobs.py
"""تشغيل التحليل على مهمة محفوظة: تصنيف ← مؤشرات ← ملخص.

الجلب من Apify (run_hashtag_job / run_page_job) يُضاف في الخطوة 5،
ويستدعي analyze_job نفسها بعد حفظ البيانات.
"""
import logging
from collections import defaultdict

from tracker.analysis import metrics
from tracker.core import db

log = logging.getLogger(__name__)

SUMMARY_KIND = {"hashtag": "event", "page": "page"}


def _pending(rows):
    return [r for r in rows if not r.get("label_id")]


def comments_to_classify(posts, comments, top_n=None, per_post=200):
    """التعليقات المباشرة فقط، لأكثر البوستات تفاعلاً، بحد أقصى لكل بوست."""
    by_post = defaultdict(list)
    for c in comments:
        if c.get("is_direct"):
            by_post[c["post_id"]].append(c)
    ranked = sorted((p for p in posts if p["post_id"] in by_post),
                    key=metrics.engagement, reverse=True)
    if top_n:
        ranked = ranked[:top_n]
    out = []
    for p in ranked:
        out.extend(by_post[p["post_id"]][:per_post])
    return out


def analyze_job(conn, job_id, classifier, summarizer, top_n=None, per_post=200,
                progress=None):
    """progress(stage, done, total) اختياري لعرض التقدّم في الواجهة."""
    job = db.get_job(conn, job_id)
    try:
        posts = db.posts_with_labels(conn, job_id)
        todo = _pending(posts)
        if todo:
            res = classifier.classify(
                [(r["id"], r["text"]) for r in todo], "post",
                progress=progress and (lambda d, t: progress("posts", d, t)))
            db.save_classifications(conn, "post", [(c.item_id, c) for c in res])
            posts = db.posts_with_labels(conn, job_id)

        comments = db.comments_with_labels(conn, job_id)
        todo = _pending(comments_to_classify(posts, comments, top_n, per_post))
        if todo:
            res = classifier.classify(
                [(r["id"], r["text"]) for r in todo], "comment",
                progress=progress and (lambda d, t: progress("comments", d, t)))
            db.save_classifications(conn, "comment", [(c.item_id, c) for c in res])
            comments = db.comments_with_labels(conn, job_id)

        if progress:
            progress("summary", 0, 1)
        stats = metrics.compute(posts, comments)
        if not job["params"].get("title"):  # عنوان تلقائي: أبرز وسم، أو اسم الصفحة
            if job["type"] == "hashtag" and stats["top_hashtags"]:
                auto = stats["top_hashtags"][0]["tag"]
            else:
                auto = posts[0].get("author_name") if posts else ""
            if auto:
                db.update_job_params(conn, job_id, {**job["params"], "title": auto})
        kind = SUMMARY_KIND.get(job["type"], "event")
        text, model = summarizer.summarize(kind, stats, posts)
        db.save_summary(conn, job_id, kind, text, stats, model)
        db.set_job_status(conn, job_id, "done")
        return stats
    except Exception as exc:
        log.exception("analysis failed for job %s", job_id)
        db.set_job_status(conn, job_id, "failed", str(exc)[:500])
        raise
