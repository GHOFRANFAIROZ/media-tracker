# tracker/analysis/metrics.py
"""المؤشرات: كلها تُحسب بالكود، ولا يحسب النموذج أي رقم.

المدخلات صفوف dict كما تُرجعها db.posts_with_labels و db.comments_with_labels.
التصنيف «غير المؤكد» (confidence = 0) لا يدخل في النِّسب، ويُعدّ منفصلاً.
"""
import re
from collections import Counter, defaultdict
from datetime import datetime

from tracker.core import labels

IGNITION_GAP_THRESHOLD = 0.30
SMALL_SAMPLE = 20
TREND_MIN_POSTS = 10
TREND_DELTA = 0.05
HASHTAG_RE = re.compile(r"#[\w؀-ۿ_]+")

TREND_UP, TREND_STABLE, TREND_DOWN, TREND_NA = "متصاعد", "مستقر", "متراجع", "غير كافٍ للحكم"


def is_classified(row):
    return bool(row.get("label_id")) and (row.get("confidence") or 0) > 0


def is_harmful_row(row):
    return is_classified(row) and labels.is_harmful(row["label_id"])


def engagement(row):
    return (row.get("likes") or 0) + (row.get("reposts") or 0) + (row.get("replies_count") or 0)


def _dt(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def _pct(part, whole):
    return round(part / whole, 4) if whole else 0.0


def label_distribution(rows):
    classified = [r for r in rows if is_classified(r)]
    counts = Counter(r["label_id"] for r in classified)
    total = len(classified)
    return [{"label_id": lid, "label_ar": labels.label_ar(lid), "count": counts.get(lid, 0),
             "pct": _pct(counts.get(lid, 0), total), "harmful": labels.is_harmful(lid)}
            for lid in labels.ALLOWED_LABELS]


def harmful_ratio(rows):
    classified = [r for r in rows if is_classified(r)]
    return _pct(sum(labels.is_harmful(r["label_id"]) for r in classified), len(classified))


def period(rows):
    dates = sorted(d for d in (_dt(r.get("created_at")) for r in rows) if d)
    if not dates:
        return {"start": None, "end": None, "days": 0, "hours": 0}
    span = dates[-1] - dates[0]
    return {"start": dates[0].isoformat(), "end": dates[-1].isoformat(),
            "days": span.days + 1, "hours": round(span.total_seconds() / 3600, 1)}


def timeline(rows):
    """عدد البوستات ونسبة الضار لكل يوم، أو لكل ساعة إن كانت الفترة أقل من 3 أيام."""
    per = period(rows)
    hourly = per["hours"] < 72
    buckets = defaultdict(list)
    for r in rows:
        d = _dt(r.get("created_at"))
        if d:
            key = d.strftime("%Y-%m-%d %H:00") if hourly else d.strftime("%Y-%m-%d")
            buckets[key].append(r)
    out = []
    for key in sorted(buckets):
        group = buckets[key]
        out.append({"bucket": key, "count": len(group),
                    "harmful": sum(is_harmful_row(r) for r in group),
                    "harmful_pct": harmful_ratio(group)})
    return {"granularity": "hour" if hourly else "day", "points": out}


def trend(rows):
    """مسار نسبة الضار: مقارنة النصف الأول من الفترة بالنصف الثاني."""
    dated = sorted((r for r in rows if is_classified(r) and _dt(r.get("created_at"))),
                   key=lambda r: _dt(r["created_at"]))
    if len(dated) < TREND_MIN_POSTS:
        return {"direction": TREND_NA, "first": None, "second": None}
    half = len(dated) // 2
    first, second = harmful_ratio(dated[:half]), harmful_ratio(dated[half:])
    if second - first >= TREND_DELTA:
        direction = TREND_UP
    elif first - second >= TREND_DELTA:
        direction = TREND_DOWN
    else:
        direction = TREND_STABLE
    return {"direction": direction, "first": first, "second": second}


def top_engaged(rows, n=10):
    ranked = sorted(rows, key=engagement, reverse=True)[:n]
    return [{"id": r.get("id"), "post_id": r.get("post_id"), "engagement": engagement(r),
             "label_id": r.get("label_id")} for r in ranked]


def top_hashtags(rows, n=10):
    counts = Counter(tag for r in rows for tag in set(HASHTAG_RE.findall(r.get("text") or "")))
    return [{"tag": t, "count": c} for t, c in counts.most_common(n)]


def ignition(posts, comments):
    """مؤشر الاشتعال لكل بوست = التعليقات المباشرة الضارة ÷ المباشرة المصنّفة."""
    by_post = defaultdict(list)
    for c in comments:
        if c.get("is_direct"):
            by_post[c["post_id"]].append(c)
    out = {}
    for p in posts:
        direct = by_post.get(p["post_id"])
        if not direct:
            continue
        classified = [c for c in direct if is_classified(c)]
        harmful = sum(labels.is_harmful(c["label_id"]) for c in classified)
        n = len(classified)
        index = _pct(harmful, n) if n else None
        platform_count = p.get("replies_count") or 0
        post_safe = is_classified(p) and not labels.is_harmful(p["label_id"])
        out[p["post_id"]] = {
            "n": n, "harmful": harmful, "index": index,
            "small_sample": n < SMALL_SAMPLE,
            "fetched": len(direct), "platform_count": platform_count,
            "completeness": min(1.0, _pct(len(direct), platform_count))
            if platform_count else None,
            "gap": bool(post_safe and index is not None and index >= IGNITION_GAP_THRESHOLD),
        }
    return out


def compute(posts, comments=()):
    """كل مؤشرات المهمة في قاموس واحد قابل للحفظ كـ JSON."""
    comments = list(comments)
    ign = ignition(posts, comments)
    with_index = [(pid, v) for pid, v in ign.items() if v["index"] is not None]
    top_ign = max(with_index, key=lambda kv: (kv[1]["index"], kv[1]["n"]), default=None)
    fetched = sum(v["fetched"] for v in ign.values())
    platform_total = sum(v["platform_count"] for v in ign.values())
    return {
        "n_posts": len(posts),
        "n_classified": sum(is_classified(p) for p in posts),
        "n_uncertain": sum(1 for p in posts if p.get("label_id") and not is_classified(p)),
        "period": period(posts),
        "labels": label_distribution(posts),
        "harmful_pct": harmful_ratio(posts),
        "timeline": timeline(posts),
        "trend": trend(posts),
        "top_engaged": top_engaged(posts),
        "top_hashtags": top_hashtags(posts),
        "ignition": ign,
        "top_ignition": {"post_id": top_ign[0], **top_ign[1]} if top_ign else None,
        "gap_posts": [pid for pid, v in ign.items() if v["gap"]],
        "comments": {
            "direct": sum(1 for c in comments if c.get("is_direct")),
            "classified": sum(1 for c in comments if c.get("is_direct") and is_classified(c)),
            "harmful_pct": harmful_ratio([c for c in comments if c.get("is_direct")]),
            "completeness": min(1.0, _pct(fetched, platform_total)) if platform_total else None,
        },
    }
