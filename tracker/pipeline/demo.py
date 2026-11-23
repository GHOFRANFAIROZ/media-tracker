# tracker/pipeline/demo.py
"""وضع العرض: حفظ نتيجة حقيقية في ملف، وتحميلها دون إنترنت ودون أي كلفة.

الملف يحمل المنشورات والتعليقات (بلا هوية المعلّقين) والتصنيفات والملخص،
ولا يحمل البيانات الخام (raw_json) حتى يبقى صغيراً.
"""
import hashlib
import json
import os
from pathlib import Path

from tracker.core import db

FORMAT = "tracker-demo-v1"
ROOT = Path(__file__).resolve().parents[2]
POST_FIELDS = ("platform", "post_id", "url", "author_name", "author_handle", "created_at",
               "text", "likes", "reposts", "replies_count", "views")
COMMENT_FIELDS = ("platform", "comment_id", "post_id", "created_at", "text", "likes",
                  "author_hash", "is_direct")
CLS_FIELDS = ("label_id", "reason_ar", "confidence", "cls_model")


class DemoError(Exception):
    """ملف عرض غير صالح. الرسالة بالعربية."""


def demo_path():
    return Path(os.environ.get("TRACKER_DEMO_PATH") or ROOT / "sample_data" / "demo_job.json")


def export_job(conn, job_id):
    job = db.get_job(conn, job_id)
    if not job:
        raise DemoError("النتيجة غير موجودة.")
    summary = db.latest_summary(conn, job_id)
    posts = db.posts_with_labels(conn, job_id)
    comments = [c for c in db.comments_with_labels(conn, job_id) if c.get("label_id")]
    return {
        "format": FORMAT,
        "job": {k: job[k] for k in ("type", "platform", "created_at", "source")} | {
            "params": {k: v for k, v in job["params"].items() if k != "files"}},
        "posts": [{k: p.get(k) for k in POST_FIELDS + CLS_FIELDS} for p in posts],
        "comments": [{k: c.get(k) for k in COMMENT_FIELDS + CLS_FIELDS} for c in comments],
        "summary": summary and {k: summary[k] for k in ("kind", "text_ar", "model")},
    }


def save_demo(conn, job_id, path=None):
    path = Path(path or demo_path())
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(export_job(conn, job_id), ensure_ascii=False, indent=1),
                    encoding="utf-8")
    return path


def _row_cls(row, item_type, item_id):
    from tracker.core.models import Classification
    return Classification(item_type, str(item_id), row["label_id"], row.get("reason_ar") or "",
                          row.get("confidence") or 0.0, row.get("cls_model") or "")


def import_demo(conn, data):
    """ينشئ مهمة source=demo من بيانات ملف العرض. يعيد استخدامها إن حُمّلت سابقاً."""
    from tracker.analysis import metrics
    from tracker.core.models import Comment, Job, Post

    if not isinstance(data, dict) or data.get("format") != FORMAT or not data.get("posts"):
        raise DemoError("ملف العرض غير صالح أو فارغ.")
    digest = hashlib.sha1(json.dumps(data, sort_keys=True, ensure_ascii=False)
                          .encode("utf-8")).hexdigest()[:16]
    for job in db.list_jobs(conn):
        if job["source"] == "demo" and json.loads(job["params_json"]).get("demo_hash") == digest:
            return job["id"]

    meta = data["job"]
    params = {**meta.get("params", {}), "demo_hash": digest,
              "original_created_at": meta.get("created_at"),
              "original_source": meta.get("source")}
    job_id = db.create_job(conn, Job(type=meta["type"], platform=meta["platform"],
                                     params=params, source="demo", status="running"))
    db.save_posts(conn, job_id, [Post(**{k: p.get(k) for k in POST_FIELDS})
                                 for p in data["posts"]])
    db.save_comments(conn, job_id, [Comment(**{k: c.get(k) for k in COMMENT_FIELDS})
                                    for c in data.get("comments", [])])
    post_rows = {r["post_id"]: r["id"] for r in db.posts_with_labels(conn, job_id)}
    com_rows = {r["comment_id"]: r["id"] for r in db.comments_with_labels(conn, job_id)}
    db.save_classifications(conn, "post", [
        (post_rows[p["post_id"]], _row_cls(p, "post", post_rows[p["post_id"]]))
        for p in data["posts"] if p.get("label_id") and p["post_id"] in post_rows])
    db.save_classifications(conn, "comment", [
        (com_rows[c["comment_id"]], _row_cls(c, "comment", com_rows[c["comment_id"]]))
        for c in data.get("comments", []) if c.get("label_id") and c["comment_id"] in com_rows])
    stats = metrics.compute(db.posts_with_labels(conn, job_id),
                            db.comments_with_labels(conn, job_id))
    summary = data.get("summary") or {}
    db.save_summary(conn, job_id, summary.get("kind") or "event", summary.get("text_ar") or "",
                    stats, summary.get("model") or "")
    db.set_job_status(conn, job_id, "done")
    return job_id


def load_demo_file(conn, path=None, data=None):
    if data is None:
        path = Path(path or demo_path())
        if not path.exists():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise DemoError("تعذّرت قراءة ملف العرض.") from exc
    return import_demo(conn, data)
