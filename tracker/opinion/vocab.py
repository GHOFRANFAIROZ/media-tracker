# tracker/opinion/vocab.py
"""قيم الاتجاه والموقف وأسماؤها العربية، والإطار الاحتياطي للمحاور."""

SENTIMENTS = {"POSITIVE": "إيجابي", "NEGATIVE": "سلبي", "NEUTRAL": "محايد"}
STANCES = {
    "SUPPORT": "تأييد طريقة التعامل",
    "OPPOSE": "اعتراض على طريقة التعامل",
    "NONE": "بلا موقف واضح",
}
OTHER = "أخرى"
NO_DEMAND = "لا يوجد مطلب"

# يُستخدم إن تعذّر استخراج الإطار من العينة
DEFAULT_TOPICS = [
    "توفر الخدمة وانتظامها",
    "الأسعار والتكاليف",
    "العدالة في التوزيع",
    "الشفافية والتواصل الرسمي",
    "الأداء والإدارة",
    "الحلول والبدائل",
]

MAX_TOPICS = 8
MAX_DEMANDS = 8
MAX_LABEL_CHARS = 60


def sentiment_ar(value):
    return SENTIMENTS.get(value, SENTIMENTS["NEUTRAL"])


def stance_ar(value):
    return STANCES.get(value, STANCES["NONE"])


def clean_frame(values, limit, banned=()):
    """قائمة نظيفة: نصوص قصيرة بلا تكرار، بحد أقصى limit."""
    out = []
    for v in values or []:
        v = " ".join(str(v or "").split())[:MAX_LABEL_CHARS].strip(" .،")
        if v and v not in out and v not in banned:
            out.append(v)
    return out[:limit]
