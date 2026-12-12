# tracker/opinion/pipeline.py
"""تحليل الآراء على نتائج جلب محفوظة: جمع ← إطار ← استخراج ← أرقام ← صياغة ← حفظ.

يعيد استخدام المنشورات والتعليقات المجلوبة في المهمة الأولى (هاشتاج، أو صفحة، أو ملف)،
فلا جلب جديد ولا كلفة Apify إضافية.
"""
import hashlib
import json
import os
from pathlib import Path

from tracker.core import db
from tracker.opinion import metrics, store
from tracker.opinion.engine import (
    BATCH_SIZE, DISCOVER_SAMPLE, Brief, Frame, Opinion, context_text, template_brief,
)
from tracker.pipeline.cost import GEMINI_IN_PER_M, GEMINI_OUT_PER_M

ROOT = Path(__file__).resolve().parents[2]
MAX_ITEMS = 1500
DEMO_FORMAT = "opinion-demo-v1"


class OpinionError(Exception):
    """خطأ برسالة عربية للواجهة."""


def gather_items(conn, job_ids, limit=MAX_ITEMS):
    """المنشورات والتعليقات المباشرة غير الفارغة من المهام المختارة، بلا تكرار للنص نفسه."""
    out, seen = [], set()
    for job_id in job_ids:
        rows = [("post", r) for r in db.get_posts(conn, job_id)]
        rows += [("comment", r) for r in db.get_comments(conn, job_id)]
        for kind, r in rows:
            text = " ".join((r.get("text") or "").split())
            if len(text) < 3 or (kind, text) in seen:
                continue
            seen.add((kind, text))
            out.append({"key": f"{kind[0]}{r['id']}", "item_type": kind, "row_id": r["id"],
                        "text": r.get("text") or "", "created_at": r.get("created_at"),
                        "platform": r.get("platform")})
    posts = [i for i in out if i["item_type"] == "post"]
    comments = [i for i in out if i["item_type"] == "comment"]
    # التعليقات أهم غالباً لقياس الرأي، فنحجز لها ثلثي السقف على الأقل
    keep_posts = posts[:max(limit - len(comments), limit // 3)]
    return keep_posts + comments[:limit - len(keep_posts)]


def estimate_usd(n_items):
    """تقدير تقريبي لكلفة Gemini (الإطار + الاستخراج + الصياغة)."""
    batches = -(-n_items // BATCH_SIZE) if n_items else 0
    tin = (min(n_items, DISCOVER_SAMPLE) * 70 + 800) + batches * 1100 + n_items * 90 + 2500
    tout = 300 + n_items * 55 + 500
    return round(tin / 1e6 * GEMINI_IN_PER_M + tout / 1e6 * GEMINI_OUT_PER_M, 3)


def collection_log(conn, job_ids):
    """سجل الجمع لكل مصدر: المنصة، والكلمات أو الرابط، والفترة، وما جُمع."""
    out = []
    for job_id in job_ids:
        job = db.get_job(conn, job_id)
        if not job:
            continue
        p = job["params"]
        out.append({"platform": job["platform"], "query": p.get("query"),
                    "title": p.get("title"), "date_from": p.get("date_from"),
                    "date_to": p.get("date_to"), "collected_at": job["created_at"],
                    "posts": len(db.get_posts(conn, job_id)),
                    "comments": len(db.get_comments(conn, job_id))})
    return out


def rows_for_metrics(items, opinions):
    return [{"item_type": i["item_type"], "text": i["text"], "created_at": i["created_at"],
             "platform": i.get("platform"),
             "relevant": o.relevant, "sentiment": o.sentiment, "stance": o.stance,
             "topic": o.topic, "demand": o.demand, "confidence": o.confidence}
            for i, o in zip(items, opinions)]


def source_meta(conn, job_ids):
    titles, platforms = [], set()
    for job_id in job_ids:
        job = db.get_job(conn, job_id)
        if job:
            titles.append(job["params"].get("title") or job["params"].get("query") or
                          f"#{job_id}")
            platforms.add(job["platform"])
    return {"titles": titles, "platforms": sorted(platforms)}


def run_opinion(conn, job_ids, event, engine, progress=None, scope=None, max_items=MAX_ITEMS):
    """يرجع رقم التقرير. progress(stage, done, total) اختياري.

    scope: {"country", "region", "group", "keywords"} اختياري، يُعطى للنموذج سياقاً
    ويُكتب في رأس الورقة.
    """
    event = " ".join((event or "").split())
    if not event:
        raise OpinionError("يُرجى كتابة اسم الحدث.")
    if not job_ids:
        raise OpinionError("يُرجى اختيار نتيجة جلب واحدة على الأقل.")
    items = gather_items(conn, job_ids, limit=max_items)
    if not items:
        raise OpinionError("لا توجد نصوص في النتائج المختارة.")
    say = progress or (lambda *a: None)
    scope = {k: v for k, v in (scope or {}).items() if v}
    context = context_text(scope.get("country"), scope.get("region"), scope.get("group"))

    say("frame", 0, 1)
    frame = engine.discover(event, [i["text"] for i in items], context=context)
    opinions = engine.extract(event, frame,
                              [(i["key"], i["text"], i["item_type"]) for i in items],
                              progress=lambda d, t: say("extract", d, t), context=context)
    say("brief", 0, 1)
    stats = metrics.compute(rows_for_metrics(items, opinions))
    brief = engine.brief(event, stats, context=context)
    meta = source_meta(conn, job_ids)
    meta["capped"] = len(items) >= max_items
    meta["max_items"] = max_items
    meta["collection"] = collection_log(conn, job_ids)
    meta["scope"] = scope
    meta["engine_errors"] = list(getattr(engine, "errors", []))[-3:]
    return store.save_report(
        conn, event, job_ids, frame, stats, brief,
        [(i["item_type"], i["row_id"], o) for i, o in zip(items, opinions)], meta=meta)


# ------------------------------------------------------------------ وضع العرض


SYNTHETIC_DEMO = ROOT / "sample_data" / "opinion_demo.json"     # مصطنع، في المستودع
SAVED_DEMO = ROOT / "sample_data" / "opinion_demo_saved.json"    # نتيجة حقيقية، على الجهاز


def demo_path(for_save=False):
    """مسار الحفظ: ملف محلي خارج git. مسار الفتح: المحفوظ إن وُجد، وإلا المصطنع."""
    env = os.environ.get("TRACKER_OPINION_DEMO_PATH")
    if env:
        return Path(env)
    return SAVED_DEMO if for_save or SAVED_DEMO.exists() else SYNTHETIC_DEMO


def export_report(conn, report_id):
    """التقرير مع نصوصه (بلا أي هوية) في ملف واحد، ليُعرض لاحقاً دون إنترنت."""
    rep = store.get_report(conn, report_id)
    if not rep:
        raise OpinionError("التقرير غير موجود.")
    rows = store.report_rows(conn, report_id)
    keys = ("item_type", "text", "created_at", "platform", "relevant", "sentiment", "stance",
            "topic", "demand", "confidence")
    return {"format": DEMO_FORMAT, "event": rep["event"], "frame": rep["frame"],
            "sources": rep["meta"].get("titles", []),
            "platforms": rep["meta"].get("platforms", []),
            "synthetic": bool(rep["meta"].get("synthetic")),
            "scope": rep["meta"].get("scope") or {},
            "brief": {"overview_ar": rep["overview_ar"], "insights_ar": rep["insights"],
                      "model": rep["brief_model"]},
            "items": [{k: r.get(k) for k in keys} for r in rows]}


def save_demo(conn, report_id, path=None):
    path = Path(path or demo_path(for_save=True))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(export_report(conn, report_id), ensure_ascii=False, indent=1),
                    encoding="utf-8")
    return path


def load_demo(conn, path=None, data=None):
    """ينشئ تقرير عرض من الملف (أو يعيد الموجود). يرجع رقمه، أو None إن لم يوجد ملف."""
    if data is None:
        path = Path(path or demo_path())
        if not path.exists():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise OpinionError("تعذّرت قراءة ملف العرض.") from exc
    if not isinstance(data, dict) or data.get("format") != DEMO_FORMAT or not data.get("items"):
        raise OpinionError("ملف العرض غير صالح أو فارغ.")
    digest = hashlib.sha1(json.dumps(data, sort_keys=True, ensure_ascii=False)
                          .encode("utf-8")).hexdigest()[:16]
    for rep in store.list_reports(conn):
        if rep["source"] == "demo" and rep["meta"].get("demo_hash") == digest:
            return rep["id"]

    items = data["items"]
    opinions = [Opinion(str(n), bool(i.get("relevant")), i.get("sentiment") or "NEUTRAL",
                        i.get("stance") or "NONE", i.get("topic") or "", i.get("demand") or "",
                        float(i.get("confidence") or 0), "عرض") for n, i in enumerate(items)]
    stats = metrics.compute(items)
    brief_data = data.get("brief") or {}
    if brief_data.get("overview_ar") and brief_data.get("insights_ar"):
        brief = Brief(brief_data["overview_ar"], list(brief_data["insights_ar"]),
                      brief_data.get("model") or "")
    else:
        brief = template_brief(data["event"], stats)
    frame = Frame(list(data.get("frame", {}).get("topics", [])),
                  list(data.get("frame", {}).get("demands", [])), "عرض")
    meta = {"demo_hash": digest, "titles": data.get("sources", []),
            "platforms": data.get("platforms", []), "synthetic": bool(data.get("synthetic")),
            "scope": data.get("scope") or {},
            "demo_texts": [{"text": i.get("text"), "created_at": i.get("created_at"),
                            "platform": i.get("platform")} for i in items]}
    return store.save_report(conn, data["event"], [], frame, stats, brief,
                             [(i.get("item_type") or "comment", None, o)
                              for i, o in zip(items, opinions)],
                             source="demo", meta=meta)
