# tracker/pipeline/cost.py
"""تقدير الكلفة قبل التشغيل. تقدير تقريبي للعرض فقط، وليس فاتورة.

أسعار Gemini 3.8 Flash حتى 31 ديسمبر 2026 (لكل مليون token):
0.75$ إدخال و3.75$ إخراج. تقدير Apify يُضاف في الخطوة 5.
"""
from tracker.analysis.classifier import BATCH_SIZE

GEMINI_IN_PER_M = 0.75
GEMINI_OUT_PER_M = 3.75
PROMPT_TOKENS = 900        # تعليمات التصنيف الثابتة لكل طلب
TOKENS_PER_POST = 120      # نص بوست عربي متوسط
TOKENS_PER_COMMENT = 50
OUT_TOKENS_PER_ITEM = 45
SUMMARY_TOKENS = (2500, 200)


def _batches(n, size):
    return -(-n // size) if n else 0


def estimate_gemini_usd(n_posts, n_comments):
    tin = (_batches(n_posts, BATCH_SIZE["post"]) + _batches(n_comments, BATCH_SIZE["comment"])) \
        * PROMPT_TOKENS + n_posts * TOKENS_PER_POST + n_comments * TOKENS_PER_COMMENT \
        + SUMMARY_TOKENS[0]
    tout = (n_posts + n_comments) * OUT_TOKENS_PER_ITEM + SUMMARY_TOKENS[1]
    return round(tin / 1e6 * GEMINI_IN_PER_M + tout / 1e6 * GEMINI_OUT_PER_M, 3)


# --- Apify (تقديري، بأسعار البحث في نوفمبر 2026؛ الخطة المجانية بلا خصم فنأخذ الأعلى)
APIFY_PRICES = {
    "x_tweet": 0.40 / 1000,        # apidojo/tweet-scraper لكل تغريدة
    "x_replies_query": 0.05,       # apidojo/twitter-scraper-lite لكل استعلام (أول ~40 رداً)
    "x_reply": 0.40 / 1000,        # كل رد بعد ذلك
    "fb_post": 5.00 / 1000,        # apify/facebook-posts-scraper
    "fb_comment": 2.50 / 1000,     # apify/facebook-comments-scraper
}
MIN_SEARCH_ITEMS = 50


def estimate_apify_usd(platform, n_posts, with_comments=False, top_n=5, per_post=200):
    p = APIFY_PRICES
    if platform == "x":
        usd = max(n_posts, MIN_SEARCH_ITEMS) * p["x_tweet"]
        if with_comments:
            usd += top_n * (p["x_replies_query"] + per_post * p["x_reply"])
    else:
        usd = n_posts * p["fb_post"]
        if with_comments:
            usd += top_n * per_post * p["fb_comment"]
    return round(usd, 3)


def estimate_job_usd(platform, n_posts, with_comments, top_n, per_post):
    """الكلفة التقديرية الكاملة لمهمة جلب: Apify + Gemini (أسوأ حالة للتعليقات)."""
    n_comments = top_n * per_post if with_comments else 0
    apify = estimate_apify_usd(platform, n_posts, with_comments, top_n, per_post)
    gemini = estimate_gemini_usd(n_posts, n_comments)
    return {"apify": apify, "gemini": gemini, "total": round(apify + gemini, 3)}
