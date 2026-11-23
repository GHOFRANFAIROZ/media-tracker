# tracker/sources/file_import.py
"""استيراد ملفات CSV أو JSON مصدّرة من Apify، وحفظها كمهمة في SQLite."""
import csv
import io
import json

from tracker.core import db
from tracker.core.models import Job
from tracker.sources.normalize import normalize_items


class ImportError_(Exception):
    """ملف لا يمكن قراءته. الرسالة بالعربية للواجهة."""


def _unflatten(row):
    """CSV من Apify يكتب الحقول المتداخلة هكذا: author/userName."""
    out = {}
    for key, value in row.items():
        if key is None or value in (None, ""):
            continue
        parts = key.split("/")
        cur = out
        for part in parts[:-1]:
            nxt = cur.get(part)
            if not isinstance(nxt, dict):
                nxt = cur[part] = {}
            cur = nxt
        cur[parts[-1]] = value
    return out


def read_items(filename, data):
    """يقرأ محتوى ملف (bytes) ويرجع قائمة عناصر dict."""
    if isinstance(data, bytes):
        data = data.decode("utf-8-sig", errors="replace")
    name = (filename or "").lower()
    text = data.strip()
    if not text:
        raise ImportError_("الملف فارغ.")
    if name.endswith(".csv"):
        return [_unflatten(r) for r in csv.DictReader(io.StringIO(text))]
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        try:  # JSON Lines: عنصر في كل سطر
            parsed = [json.loads(line) for line in text.splitlines() if line.strip()]
        except json.JSONDecodeError as exc:
            raise ImportError_("تعذّرت قراءة الملف. يُرجى رفع ملف JSON أو CSV من Apify.") \
                from exc
    if isinstance(parsed, dict):
        parsed = parsed.get("items") or parsed.get("data") or [parsed]
    if not isinstance(parsed, list):
        raise ImportError_("شكل الملف غير متوقع.")
    return [i for i in parsed if isinstance(i, dict)]


def import_files(conn, files, job_type, salt="", params=None, source="file"):
    """files: قائمة (اسم الملف، المحتوى). يرجع (job_id, تقرير)."""
    items = []
    for name, data in files:
        items.extend(read_items(name, data))
    norm = normalize_items(items, salt)
    if not norm.posts:
        raise ImportError_("لم يُعثر على أي منشور في الملف. يُرجى التأكد من أنه ملف "
                           "مصدّر من إحدى أدوات Apify المعتمدة.")
    params = dict(params or {})
    params.setdefault("files", [n for n, _ in files])
    job = Job(type=job_type, platform=norm.platform, params=params, source=source,
              status="running")
    job_id = db.create_job(conn, job)
    report = {
        "items": len(items),
        "posts": db.save_posts(conn, job_id, norm.posts),
        "comments": db.save_comments(conn, job_id, norm.comments),
        "skipped": norm.skipped,
        "orphan_comments": norm.orphan_comments,
        "platform": norm.platform,
    }
    return job_id, report
