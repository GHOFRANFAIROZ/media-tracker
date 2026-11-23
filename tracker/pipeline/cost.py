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
