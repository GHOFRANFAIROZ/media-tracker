# tracker/opinion/engine.py
"""استخراج الآراء عبر Gemini، على ثلاث مراحل:

1. الإطار: محاور النقاش والمطالب المتكررة، من عينة.
2. الاستخراج: لكل نص الصلة، والاتجاه، والموقف، والمحور، والمطلب (دفعات بـ JSON مقيّد).
3. الصياغة: فقرة الخلاصة و«ما يُستخلص» من أرقام جاهزة حسبها الكود.

النموذج لا يحسب أي رقم. وكل مرحلة: الأساسي ← الاحتياطي ← إعادة بالأساسي.
"""
import json
import logging
import time
from dataclasses import dataclass, field
from pathlib import Path

from tracker.analysis.classifier import ClassifierError, gemini_generate_factory, parse_response
from tracker.opinion import vocab

log = logging.getLogger(__name__)

PROMPTS = Path(__file__).parent / "prompts"
BATCH_SIZE = 20
DISCOVER_SAMPLE = 150
MAX_TEXT_CHARS = 1200
KIND_AR = {"post": "منشورات", "comment": "تعليقات", "mixed": "منشورات وتعليقات"}
TEMPLATE_MODEL = "قالب آلي"
LEAN_PHRASE = {"يغلب السلبي": "ويغلب عليه الاستياء", "يغلب الإيجابي": "ويغلب عليه الرضا",
               "يغلب الحياد": "ويغلب عليه الطابع المحايد", "متوازن": "وتتوازن فيه الآراء"}

DISCOVER_SCHEMA = {
    "type": "OBJECT",
    "properties": {"topics": {"type": "ARRAY", "items": {"type": "STRING"}},
                   "demands": {"type": "ARRAY", "items": {"type": "STRING"}}},
    "required": ["topics", "demands"],
}
BRIEF_SCHEMA = {
    "type": "OBJECT",
    "properties": {"overview_ar": {"type": "STRING"},
                   "insights_ar": {"type": "ARRAY", "items": {"type": "STRING"}}},
    "required": ["overview_ar", "insights_ar"],
}


def extract_schema(topics, demands):
    return {
        "type": "ARRAY",
        "items": {
            "type": "OBJECT",
            "properties": {
                "id": {"type": "STRING"},
                "relevant": {"type": "BOOLEAN"},
                "sentiment": {"type": "STRING", "enum": list(vocab.SENTIMENTS)},
                "stance": {"type": "STRING", "enum": list(vocab.STANCES)},
                "topic": {"type": "STRING", "enum": topic_choices(topics)},
                "demand": {"type": "STRING", "enum": demand_choices(demands)},
                "confidence": {"type": "NUMBER"},
            },
            "required": ["id", "relevant", "sentiment", "stance", "topic", "demand",
                         "confidence"],
        },
    }


def topic_choices(topics):
    return list(topics) + [vocab.OTHER]


def demand_choices(demands):
    return list(demands) + [vocab.OTHER, vocab.NO_DEMAND]


def _clean(text, limit=MAX_TEXT_CHARS):
    # منع إغلاق وسم البيانات من داخل النص (حماية من حقن التعليمات)
    return (text or "").replace("<DATA>", "").replace("</DATA>", "")[:limit]


def context_text(country="", region="", group=""):
    """سطر السياق للنموذج: النطاق الجغرافي والفئة المعنية (فارغ إن لم يُحدَّدا)."""
    place = "، ".join(x for x in (_clean(country, 60).strip(), _clean(region, 60).strip()) if x)
    parts = []
    if place:
        parts.append(f"النطاق: {place}.")
    if (group or "").strip():
        parts.append(f"الفئة المعنية: {_clean(group, 60).strip()}.")
    return " ".join(parts)


def _fill(name, **values):
    out = (PROMPTS / name).read_text(encoding="utf-8")
    for k, v in values.items():
        out = out.replace("{" + k + "}", str(v))
    return out


@dataclass
class Frame:
    topics: list
    demands: list
    model: str = ""
    fallback: bool = False


@dataclass
class Opinion:
    """إشارة رأي لنص واحد. confidence = 0 تعني «غير مؤكد» ولا تدخل في النِّسب."""
    item_id: str
    relevant: bool = False
    sentiment: str = "NEUTRAL"
    stance: str = "NONE"
    topic: str = vocab.OTHER
    demand: str = vocab.NO_DEMAND
    confidence: float = 0.0
    model: str = ""

    @property
    def uncertain(self):
        return self.confidence <= 0


@dataclass
class Brief:
    overview: str
    insights: list = field(default_factory=list)
    model: str = TEMPLATE_MODEL


def _to_opinion(item_id, entry, frame, model):
    def pick(key, allowed, default):
        value = str(entry.get(key) or "").strip()
        return value if value in allowed else default

    try:
        conf = max(0.0, min(1.0, float(entry.get("confidence", 0))))
    except (TypeError, ValueError):
        conf = 0.0
    sentiment = str(entry.get("sentiment") or "").strip()
    stance = str(entry.get("stance") or "").strip()
    if sentiment not in vocab.SENTIMENTS or stance not in vocab.STANCES:
        return Opinion(item_id, model=model)  # رد غير صالح ← غير مؤكد
    relevant = entry.get("relevant")
    if isinstance(relevant, str):
        relevant = relevant.strip().lower() == "true"
    return Opinion(item_id, bool(relevant), sentiment, stance,
                   pick("topic", topic_choices(frame.topics), vocab.OTHER),
                   pick("demand", demand_choices(frame.demands), vocab.NO_DEMAND),
                   conf, model)


class OpinionEngine:
    RETRY_DELAYS = (0, 2, 8)

    RATE_WAIT = 30  # ثوانٍ إضافية بعد رفض «تجاوز الحد» (429) في المستوى المجاني

    def __init__(self, model, fallback_model, make_generate, sleep=time.sleep,
                 min_interval=0.0, clock=time.monotonic):
        """make_generate(schema, temperature) -> generate(model, prompt) -> str.

        min_interval: أقل مدة بين طلبين (ثوانٍ)، لحدود المستوى المجاني لـ Gemini.
        """
        self.model = model
        self.fallback_model = fallback_model
        self.make_generate = make_generate
        self.sleep = sleep
        self.min_interval = min_interval or 0.0
        self.clock = clock
        self._last = None
        self.errors = []  # آخر أسباب الفشل، لتُعرض للمستخدم بدل فشل صامت

    @classmethod
    def from_settings(cls, settings, make_generate=None):
        if make_generate is None:
            if not settings.gemini_api_key:
                raise ClassifierError("مفتاح Gemini غير موجود في ملف .env")
            key = settings.gemini_api_key

            def make_generate(schema, temperature):
                return gemini_generate_factory(key, schema, temperature)
        return cls(settings.gemini_model, settings.gemini_fallback_model, make_generate,
                   min_interval=getattr(settings, "gemini_min_interval", 0.0))

    def _ask(self, generate, prompt, what):
        """يرجع (entries, model) أو (None, "") إن فشلت كل المحاولات."""
        models = (self.model, self.fallback_model, self.model)
        for delay, model in zip(self.RETRY_DELAYS, models):
            if delay:
                self.sleep(delay)
            if self.min_interval and self._last is not None:
                wait = self.min_interval - (self.clock() - self._last)
                if wait > 0:
                    self.sleep(wait)
            try:
                self._last = self.clock()
                return parse_response(generate(model, prompt)), model
            except Exception as exc:  # أي فشل في الشبكة أو الرد ← المحاولة التالية
                text = str(exc)
                if self.min_interval and ("429" in text or "RESOURCE_EXHAUSTED" in text):
                    self.sleep(self.RATE_WAIT)
                log.warning("%s failed on %s: %s", what, model, str(exc)[:200])
                self.errors.append(f"{model}: {type(exc).__name__}: {str(exc)[:240]}")
                self.errors = self.errors[-5:]
        return None, ""

    # ------------------------------------------------------------ 1. الإطار

    def discover(self, event, texts, context=""):
        sample = [_clean(t, 300) for t in texts if (t or "").strip()][:DISCOVER_SAMPLE]
        if sample:
            prompt = _fill("discover.txt", event=_clean(event, 120), context=context,
                           max_topics=vocab.MAX_TOPICS, max_demands=vocab.MAX_DEMANDS,
                           items_json=json.dumps(sample, ensure_ascii=False, indent=0))
            entries, model = self._ask(self.make_generate(DISCOVER_SCHEMA, 0.2), prompt,
                                       "discover")
            if entries:
                banned = (vocab.OTHER, vocab.NO_DEMAND)
                topics = vocab.clean_frame(entries[0].get("topics"), vocab.MAX_TOPICS, banned)
                demands = vocab.clean_frame(entries[0].get("demands"), vocab.MAX_DEMANDS,
                                            banned)
                if len(topics) >= 2:
                    return Frame(topics, demands, model)
        return Frame(list(vocab.DEFAULT_TOPICS), [], "", fallback=True)

    # ------------------------------------------------------------ 2. الاستخراج

    def extract(self, event, frame, items, progress=None, context=""):
        """items: قائمة (id, text, kind). يرجع Opinion لكل عنصر بنفس الترتيب."""
        generate = self.make_generate(extract_schema(frame.topics, frame.demands), 0.1)
        items = [(str(i), t, k) for i, t, k in items]
        out = {}
        for start in range(0, len(items), BATCH_SIZE):
            batch = items[start:start + BATCH_SIZE]
            todo = [(i, t, k) for i, t, k in batch if (t or "").strip()]
            for i, t, _ in batch:
                if not (t or "").strip():
                    out[i] = Opinion(i)
            if todo:
                kinds = {k for _, _, k in todo}
                kind = KIND_AR[kinds.pop()] if len(kinds) == 1 else KIND_AR["mixed"]
                prompt = _fill(
                    "extract.txt", event=_clean(event, 120), kind=kind, context=context,
                    topics=json.dumps(topic_choices(frame.topics), ensure_ascii=False),
                    demands=json.dumps(demand_choices(frame.demands), ensure_ascii=False),
                    other=vocab.OTHER, no_demand=vocab.NO_DEMAND,
                    items_json=json.dumps([{"id": i, "text": _clean(t)} for i, t, _ in todo],
                                          ensure_ascii=False, indent=0))
                entries, model = self._ask(generate, prompt, "extract")
                by_id = {str(e.get("id")): e for e in entries or []}
                for i, _, _ in todo:
                    entry = by_id.get(i)
                    out[i] = _to_opinion(i, entry, frame, model) if entry else Opinion(i)
            if progress:
                progress(min(start + BATCH_SIZE, len(items)), len(items))
        return [out[i] for i, _, _ in items]

    # ------------------------------------------------------------ 3. الصياغة

    def brief(self, event, stats, context=""):
        if not stats.get("n_relevant"):
            return template_brief(event, stats)
        prompt = _fill("brief.txt", event=_clean(event, 120), context=context,
                       stats_json=json.dumps(stats_for_prompt(stats), ensure_ascii=False))
        entries, model = self._ask(self.make_generate(BRIEF_SCHEMA, 0.3), prompt, "brief")
        if entries:
            overview = " ".join(str(entries[0].get("overview_ar") or "").split())
            insights = [" ".join(str(x).split()) for x in entries[0].get("insights_ar") or []]
            insights = [x for x in insights if x][:5]
            if overview and insights:
                return Brief(overview, insights, model)
        return template_brief(event, stats)


# ------------------------------------------------------------ أرقام للنموذج، وقالب احتياطي


def _p(x):
    return f"{round((x or 0) * 100)}%"


def stats_for_prompt(stats):
    """نسخة مختصرة من المؤشرات للنموذج، بالنِّسب جاهزة بعلامة %."""
    return {
        "حجم_العينة": {"منشورات": stats["n_posts"], "تعليقات": stats["n_comments"],
                       "ذات_صلة": stats["n_relevant"]},
        "small_sample": stats["small_sample"],
        "الاتجاه": {d["name"]: _p(d["pct"]) for d in stats["sentiment"]},
        "الموقف_من_طريقة_التعامل": {d["name"]: _p(d["pct"]) for d in stats["stance"]},
        "المحاور": [{"المحور": t["name"], "النسبة": _p(t["pct"]), "الغالب": t["lean"]}
                    for t in stats["topics"]],
        "المطالب": [{"المطلب": d["name"], "النسبة": _p(d["pct"])} for d in stats["demands"]],
        "نسبة_الآراء_التي_فيها_مطلب": _p(stats["demand_share"]),
        "المنشورات_مقابل_التعليقات": {
            k: {d["name"]: _p(d["pct"]) for d in v} for k, v in stats["by_kind"].items()},
    }


def template_brief(event, stats):
    """خلاصة من الأرقام وحدها، تُستخدم إن تعذّر النموذج أو في وضع العرض."""
    n = stats.get("n_relevant", 0)
    if not n and stats.get("n_items") and stats.get("n_uncertain") == stats.get("n_items"):
        return Brief("تعذّرت القراءة الآلية لكل النصوص (لم يستجب النموذج)، فلا نتائج يمكن "
                     "الاعتماد عليها. يُرجى إعادة التحليل لاحقاً.", [], TEMPLATE_MODEL)
    if not n:
        return Brief("لا توجد في العينة آراء ذات صلة بالحدث يمكن قراءتها.", [], TEMPLATE_MODEL)
    sent = {d["key"]: d for d in stats["sentiment"]}
    topics, demands = stats["topics"], stats["demands"]
    parts = [f"شملت القراءة {n} رأياً ذا صلة بـ«{event}»: {_p(sent['NEGATIVE']['pct'])} "
             f"سلبي، و{_p(sent['POSITIVE']['pct'])} إيجابي، و{_p(sent['NEUTRAL']['pct'])} "
             "محايد."]
    if topics:
        parts.append(f"المحور الأكثر تكراراً «{topics[0]['name']}» "
                     f"({_p(topics[0]['pct'])})، {LEAN_PHRASE.get(topics[0]['lean'], '')}."
                     .replace("، .", "."))
    if stats["small_sample"]:
        parts.append("العينة صغيرة، فالنِّسب مؤشر أولي فقط.")
    insights = []
    if demands:
        insights.append(f"المطلب الأكثر تكراراً «{demands[0]['name']}» "
                        f"({_p(demands[0]['pct'])} من الآراء ذات الصلة).")
    stance = {d["key"]: d for d in stats["stance"]}
    insights.append(f"الموقف من طريقة التعامل: {_p(stance['OPPOSE']['pct'])} اعتراض، "
                    f"و{_p(stance['SUPPORT']['pct'])} تأييد، و{_p(stance['NONE']['pct'])} "
                    "بلا موقف واضح.")
    neg_topics = [t for t in topics if t["lean"] == "يغلب السلبي"]
    if neg_topics:
        insights.append(f"محور «{neg_topics[0]['name']}» يغلب عليه الاستياء، ويستحق الانتباه.")
    pos_topics = [t for t in topics if t["lean"] == "يغلب الإيجابي"]
    if pos_topics:
        insights.append(f"محور «{pos_topics[0]['name']}» يغلب عليه الرضا، وقد يفيد البناء عليه.")
    if len(topics) > 1:
        insights.append(f"المحور الأقل تكراراً «{topics[-1]['name']}» ({_p(topics[-1]['pct'])}).")
    return Brief(" ".join(parts), insights[:5], TEMPLATE_MODEL)
