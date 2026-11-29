# tracker/sources/apify_x.py
"""X: بحث بالهاشتاج، ومنشورات حساب، والردود (التعليقات).

⚠️ أسماء حقول المدخلات متوقعة من توثيق الأدوات، وتُراجَع على الحساب الحقيقي.
"""
import re
from datetime import date, timedelta

SEARCH_ACTOR = "apidojo/tweet-scraper"
REPLIES_ACTOR = "apidojo/twitter-scraper-lite"
MIN_SEARCH_ITEMS = 50  # الأداة تشترط 50 نتيجة على الأقل لكل بحث

_HANDLE_RE = re.compile(
    r"(?:https?://)?(?:www\.|mobile\.)?(?:x|twitter)\.com/@?([A-Za-z0-9_]{1,15})")
_RESERVED = {"home", "search", "explore", "hashtag", "i", "intent", "share", "notifications"}


def handle_from_url(url):
    """يرجع اسم الحساب من رابط X أو من @handle، أو None."""
    text = (url or "").strip()
    if text.startswith("@"):
        text = text[1:]
        return text if re.fullmatch(r"[A-Za-z0-9_]{1,15}", text) else None
    m = _HANDLE_RE.match(text)
    if m and m.group(1).lower() not in _RESERVED:
        return m.group(1)
    return None


def normalize_hashtag(tag):
    tag = (tag or "").strip().replace(" ", "_")
    if not tag:
        return ""
    return tag if tag.startswith("#") else "#" + tag


def _day(d):
    return d.isoformat() if isinstance(d, date) else str(d)


def hashtag_input(hashtag, keywords="", date_from=None, date_to=None, count=50, lang="ar"):
    query = " ".join(x for x in [normalize_hashtag(hashtag), (keywords or "").strip(),
                                 f"lang:{lang}" if lang else ""] if x)
    run_input = {"searchTerms": [query], "maxItems": max(count, MIN_SEARCH_ITEMS),
                 "sort": "Latest"}
    if date_from:
        run_input["start"] = _day(date_from)
    if date_to:  # نهاية الفترة غير مشمولة في البحث، فنضيف يوماً
        end = date_to + timedelta(days=1) if isinstance(date_to, date) else date_to
        run_input["end"] = _day(end)
    return run_input


def search_query(phrases, place_terms=(), lang="ar"):
    """استعلام بحث X من عبارات حرة.

    العبارات المفصولة بفاصلة تُجمع بـ OR، وكلمات العبارة الواحدة كلها مطلوبة.
    place_terms (اختياري): يُشترط ذكر واحد منها على الأقل، مثل «سوريا» أو «حلب».
    """
    def group(items):
        items = [" ".join(str(x).replace('"', "").split()) for x in items]
        items = [x for x in items if x]
        if not items:
            return ""
        return items[0] if len(items) == 1 else "(" + " OR ".join(items) + ")"

    parts = [group(phrases.replace("،", ",").split(",") if isinstance(phrases, str)
                   else phrases),
             group(place_terms), f"lang:{lang}" if lang else ""]
    return " ".join(p for p in parts if p)


def search_input(query, date_from=None, date_to=None, count=50):
    run_input = {"searchTerms": [query], "maxItems": max(count, MIN_SEARCH_ITEMS),
                 "sort": "Latest"}
    if date_from:
        run_input["start"] = _day(date_from)
    if date_to:  # نهاية الفترة غير مشمولة في البحث، فنضيف يوماً
        end = date_to + timedelta(days=1) if isinstance(date_to, date) else date_to
        run_input["end"] = _day(end)
    return run_input


def account_input(handle, count=20):
    return {"searchTerms": [f"from:{handle}"], "maxItems": max(count, MIN_SEARCH_ITEMS),
            "sort": "Latest"}


def replies_input(tweet_ids, per_post=200):
    ids = [str(i) for i in tweet_ids if i]
    return {"searchTerms": [f"conversation_id:{i}" for i in ids], "sort": "Latest",
            "maxItems": per_post * max(len(ids), 1)}
