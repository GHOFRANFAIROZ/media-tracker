# tracker/opinion/metrics.py
"""مؤشرات الآراء: كلها تُحسب بالكود، والنموذج لا يحسب أي رقم.

المدخلات صفوف dict فيها: item_type، و text، و created_at، و relevant، و sentiment،
و stance، و topic، و demand، و confidence. ما ثقته 0 «غير مؤكد» ولا يدخل في النِّسب،
وغير ذي الصلة يُعدّ منفصلاً ولا يدخل في النِّسب أيضاً.
"""
import re
from collections import Counter, defaultdict
from datetime import datetime

from tracker.opinion import vocab

SMALL_SAMPLE = 30
LEAN_MARGIN = 0.10
EXAMPLE_CHARS = 180
EXAMPLES_PER_SIDE = 2

LEAN_NEG, LEAN_POS, LEAN_NEU, LEAN_MIXED = "يغلب السلبي", "يغلب الإيجابي", "يغلب الحياد", \
    "متوازن"
KIND_NAMES = {"post": "المنشورات", "comment": "التعليقات"}

_URL = re.compile(r"(https?://|www\.)\S+", re.IGNORECASE)
_HANDLE = re.compile(r"@[\w.]+")
_EMAIL = re.compile(r"\S+@\S+\.\S+")
_PHONE = re.compile(r"\+?\d[\d\s\-]{6,}\d")


PLATFORM_NAMES = {"youtube": "يوتيوب", "facebook": "فيسبوك", "x": "X"}


def anonymize(text, limit=EXAMPLE_CHARS):
    """نص بلا روابط ولا أسماء حسابات ولا بريد ولا أرقام هواتف، مقصوص للعرض."""
    text = _EMAIL.sub("", str(text or ""))
    text = _URL.sub("", text)
    text = _HANDLE.sub("", text)
    text = _PHONE.sub("", text)
    text = " ".join(text.split())
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + "…"


def is_certain(row):
    return (row.get("confidence") or 0) > 0


def is_relevant(row):
    return is_certain(row) and bool(row.get("relevant"))


def _pct(part, whole):
    return round(part / whole, 4) if whole else 0.0


def _dt(value):
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")) if value else None
    except ValueError:
        return None


def distribution(rows, key, names):
    counts = Counter(r.get(key) for r in rows)
    return [{"key": k, "name": name, "count": counts.get(k, 0),
             "pct": _pct(counts.get(k, 0), len(rows))} for k, name in names.items()]


def lean(rows):
    """ما يغلب على مجموعة آراء: الفرق بين الأول والثاني أقل من 10 نقاط = متوازن."""
    if not rows:
        return LEAN_MIXED
    counts = Counter(r.get("sentiment") for r in rows)
    ranked = sorted(((counts.get(k, 0), k) for k in vocab.SENTIMENTS), reverse=True)
    if (ranked[0][0] - ranked[1][0]) / len(rows) < LEAN_MARGIN:
        return LEAN_MIXED
    return {"NEGATIVE": LEAN_NEG, "POSITIVE": LEAN_POS, "NEUTRAL": LEAN_NEU}[ranked[0][1]]


def topics(rows):
    """المحاور مرتّبة بالتكرار، و«أخرى» في الآخر."""
    groups = defaultdict(list)
    for r in rows:
        groups[r.get("topic") or vocab.OTHER].append(r)
    out = []
    for name, items in groups.items():
        sent = Counter(r.get("sentiment") for r in items)
        out.append({"name": name, "count": len(items), "pct": _pct(len(items), len(rows)),
                    "lean": lean(items), "positive": sent.get("POSITIVE", 0),
                    "negative": sent.get("NEGATIVE", 0), "neutral": sent.get("NEUTRAL", 0)})
    out.sort(key=lambda t: (t["name"] == vocab.OTHER, -t["count"], t["name"]))
    return out


def demands(rows):
    """المطالب مرتّبة بالتكرار (النسبة من كل الآراء ذات الصلة)، و«أخرى» في الآخر."""
    counts = Counter(r.get("demand") for r in rows
                     if r.get("demand") and r.get("demand") != vocab.NO_DEMAND)
    out = [{"name": k, "count": v, "pct": _pct(v, len(rows))} for k, v in counts.items()]
    out.sort(key=lambda d: (d["name"] == vocab.OTHER, -d["count"], d["name"]))
    return out


def period(rows):
    dates = sorted(d for d in (_dt(r.get("created_at")) for r in rows) if d)
    if not dates:
        return {"start": None, "end": None, "days": 0}
    return {"start": dates[0].date().isoformat(), "end": dates[-1].date().isoformat(),
            "days": (dates[-1].date() - dates[0].date()).days + 1}


def timeline(rows):
    """عدد الآراء ذات الصلة لكل يوم، موزّعة على الاتجاهات."""
    days = defaultdict(Counter)
    for r in rows:
        d = _dt(r.get("created_at"))
        if d:
            days[d.date().isoformat()][r.get("sentiment")] += 1
    return [{"day": day, "n": sum(c.values()), **{k: c.get(k, 0) for k in vocab.SENTIMENTS}}
            for day, c in sorted(days.items())]


def examples(rows, topic_rank):
    """أمثلة قصيرة ممثّلة بلا أي هوية: نفس العدد للإيجابي والسلبي، ومثال محايد واحد."""
    rank = {name: i for i, name in enumerate(topic_rank)}
    out = []
    for side, n in (("NEGATIVE", EXAMPLES_PER_SIDE), ("POSITIVE", EXAMPLES_PER_SIDE),
                    ("NEUTRAL", 1)):
        pool = [r for r in rows if r.get("sentiment") == side
                and 15 <= len(anonymize(r.get("text"), 10_000)) <= 400]
        pool.sort(key=lambda r: (-(r.get("confidence") or 0), rank.get(r.get("topic"), 99),
                                 r.get("item_type") != "comment"))
        seen = set()
        for r in pool:
            text = anonymize(r.get("text"))
            if text in seen or r.get("topic") in {o["topic"] for o in out
                                                  if o["sentiment"] == side}:
                continue
            seen.add(text)
            out.append({"sentiment": side, "kind": r.get("item_type"), "topic": r.get("topic"),
                        "text": text})
            if sum(o["sentiment"] == side for o in out) >= n:
                break
    return out


def compute(rows):
    rows = list(rows)
    certain = [r for r in rows if is_certain(r)]
    relevant = [r for r in certain if r.get("relevant")]
    by_kind = {}
    for kind, name in KIND_NAMES.items():
        part = [r for r in relevant if r.get("item_type") == kind]
        if part:
            by_kind[name] = distribution(part, "sentiment", vocab.SENTIMENTS)
    by_platform, platform_counts = {}, {}
    for key in sorted({r.get("platform") for r in relevant if r.get("platform")}):
        part = [r for r in relevant if r.get("platform") == key]
        name = PLATFORM_NAMES.get(key, key)
        by_platform[name] = distribution(part, "sentiment", vocab.SENTIMENTS)
        platform_counts[name] = len(part)
    topic_list = topics(relevant)
    demand_list = demands(relevant)
    with_demand = sum(1 for r in relevant if r.get("demand") not in (None, "", vocab.NO_DEMAND))
    return {
        "n_items": len(rows),
        "n_posts": sum(1 for r in rows if r.get("item_type") == "post"),
        "n_comments": sum(1 for r in rows if r.get("item_type") == "comment"),
        "n_uncertain": len(rows) - len(certain),
        "n_irrelevant": len(certain) - len(relevant),
        "n_relevant": len(relevant),
        "kind_counts": {name: sum(1 for r in relevant if r.get("item_type") == kind)
                        for kind, name in KIND_NAMES.items()},
        "small_sample": len(relevant) < SMALL_SAMPLE,
        "sentiment": distribution(relevant, "sentiment", vocab.SENTIMENTS),
        "stance": distribution(relevant, "stance", vocab.STANCES),
        "by_kind": by_kind,
        "by_platform": by_platform,
        "platform_counts": platform_counts,
        "topics": topic_list,
        "demands": demand_list,
        "demand_share": _pct(with_demand, len(relevant)),
        "period": period(relevant),
        "timeline": timeline(relevant),
        "examples": examples(relevant, [t["name"] for t in topic_list]),
    }
