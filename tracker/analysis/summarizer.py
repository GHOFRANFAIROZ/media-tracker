# tracker/analysis/summarizer.py
"""الملخص (2–3 أسطر بالفصحى): الكود يحسب الأرقام، والنموذج يصوغ القراءة فقط.

إن فشل النموذج يُكتب ملخص قالبي من الأرقام نفسها، حتى لا يتوقف العرض.
"""
import json
import logging
import time
from pathlib import Path

from tracker.analysis.classifier import ClassifierError, gemini_generate_factory, parse_response
from tracker.analysis.metrics import engagement
from tracker.core import labels

log = logging.getLogger(__name__)

PROMPT_PATH = Path(__file__).parent / "prompts" / "summarize.txt"
SAMPLE_SIZE = 15
SAMPLE_CHARS = 300
TEMPLATE_MODEL = "قالب آلي"
DISCLAIMER = "قراءة آلية — إشارات لا أحكام، وتحتاج مراجعة بشرية."

SCHEMA = {"type": "OBJECT", "properties": {"summary_ar": {"type": "STRING"}},
          "required": ["summary_ar"]}

KIND_AR = {"event": "ملخص حدث (هاشتاج)", "page": "ملخص صفحة أو حساب"}
KIND_INSTRUCTIONS = {
    "event": ("سطران أو ثلاثة: عن ماذا يدور النقاش وأبرز المواضيع، ونسبة المحتوى الضار، "
              "وهل الخطاب متصاعد أم مستقر أم متراجع (من trend في الأرقام)."),
    "page": ("ثلاثة أسطر بالضبط، يبدأ كل منها بكلمته:\n"
             "المحتوى: المواضيع الأكثر تكراراً.\n"
             "الاتجاه: نبرة الخطاب (إخبارية أو تحليلية أو تعبوية أو تحريضية) ومسار نسبة "
             "الضار عبر الزمن (من trend).\n"
             "الوضع: خلاصة بجملة واحدة."),
}


def _pct(x):
    return f"{round((x or 0) * 100)}%"


def stats_for_prompt(stats):
    """نسخة مختصرة من المؤشرات للنموذج (بلا تفاصيل كل بوست)."""
    top_ign = stats.get("top_ignition")
    per = stats.get("period") or {}
    return {
        "عدد_المنشورات": stats.get("n_posts"),
        "الفترة": {"من": (per.get("start") or "")[:10], "إلى": (per.get("end") or "")[:10],
                   "عدد_الأيام": per.get("days")},
        "نسبة_الضار": _pct(stats.get("harmful_pct")),
        "توزيع_التصنيفات": {d["label_ar"]: d["count"] for d in stats.get("labels", [])
                            if d["count"]},
        "مسار_نسبة_الضار": (stats.get("trend") or {}).get("direction"),
        "أبرز_الوسوم": [t["tag"] for t in stats.get("top_hashtags", [])[:5]],
        "أعلى_مؤشر_اشتعال": top_ign and {"النسبة": _pct(top_ign["index"]),
                                         "عدد_التعليقات_المصنفة": top_ign["n"]},
        "بوستات_غير_ضارة_بتعليقات_مشتعلة": len(stats.get("gap_posts", [])),
    }


def build_prompt(kind, stats, posts):
    sample = sorted(posts, key=engagement, reverse=True)[:SAMPLE_SIZE]
    samples = [{"text": (p.get("text") or "")[:SAMPLE_CHARS].replace("</SAMPLES>", ""),
                "label": labels.label_ar(p["label_id"]) if p.get("label_id") else None}
               for p in sample]
    template = PROMPT_PATH.read_text(encoding="utf-8")
    return (template.replace("{kind}", KIND_AR.get(kind, kind))
            .replace("{kind_instructions}", KIND_INSTRUCTIONS.get(kind, ""))
            .replace("{stats_json}", json.dumps(stats_for_prompt(stats), ensure_ascii=False))
            .replace("{samples_json}", json.dumps(samples, ensure_ascii=False)))


def template_summary(kind, stats):
    """ملخص من الأرقام فقط، يُستخدم إن تعذّر النموذج."""
    n = stats.get("n_posts", 0)
    harmful = [d for d in stats.get("labels", []) if d["harmful"] and d["count"]]
    top = max(harmful, key=lambda d: d["count"])["label_ar"] if harmful else None
    direction = (stats.get("trend") or {}).get("direction", "غير كافٍ للحكم")
    tags = "، ".join(t["tag"] for t in stats.get("top_hashtags", [])[:3])
    ign = stats.get("top_ignition")
    ign_line = (f"أعلى مؤشر اشتعال في التعليقات {_pct(ign['index'])} (عينة {ign['n']})."
                if ign else "لم تُحلَّل تعليقات في هذه المهمة.")
    harm_line = f"نسبة المحتوى المصنَّف ضاراً {_pct(stats.get('harmful_pct'))}" + (
        f"، وأبرزه «{top}»." if top else ".")
    if kind == "page":
        return "\n".join([
            f"المحتوى: {n} منشوراً" + (f"، وأكثر الوسوم تكراراً {tags}." if tags else "."),
            f"الاتجاه: {harm_line[:-1]}، ومسار نسبة الضار {direction}.",
            f"الوضع: {ign_line}",
        ])
    return "\n".join([
        f"تضمّنت العينة {n} منشوراً" + (f" حول {tags}." if tags else "."),
        f"{harm_line[:-1]}، والخطاب {direction}.",
        ign_line,
    ])


class Summarizer:
    def __init__(self, model, fallback_model, generate, sleep=time.sleep):
        self.model = model
        self.fallback_model = fallback_model
        self.generate = generate
        self.sleep = sleep

    @classmethod
    def from_settings(cls, settings, generate=None):
        if generate is None:
            if not settings.gemini_api_key:
                raise ClassifierError("مفتاح Gemini غير موجود في ملف .env")
            generate = gemini_generate_factory(settings.gemini_api_key, SCHEMA, temperature=0.3)
        return cls(settings.gemini_model, settings.gemini_fallback_model, generate)

    def summarize(self, kind, stats, posts):
        """يرجع (النص، اسم النموذج)."""
        if not stats.get("n_posts"):
            return "لا توجد منشورات لتلخيصها.", TEMPLATE_MODEL
        prompt = build_prompt(kind, stats, posts)
        for delay, model in zip((0, 2, 8), (self.model, self.fallback_model, self.model)):
            if delay:
                self.sleep(delay)
            try:
                entries = parse_response(self.generate(model, prompt))
                text = str(entries[0].get("summary_ar") or "").strip() if entries else ""
            except Exception as exc:  # أي فشل ← المحاولة التالية
                log.warning("summary failed on %s: %s", model, str(exc)[:200])
                continue
            lines = [ln.strip() for ln in text.replace("\\n", "\n").splitlines() if ln.strip()]
            if lines:
                return "\n".join(lines[:3]), model
        return template_summary(kind, stats), TEMPLATE_MODEL
