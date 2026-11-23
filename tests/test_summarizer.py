# tests/test_summarizer.py
"""اختبارات الملخص مع mock لـ Gemini."""
import json

from tracker.analysis import metrics
from tracker.analysis.summarizer import (
    TEMPLATE_MODEL, Summarizer, build_prompt, template_summary,
)

POSTS = [{"id": i, "post_id": str(i), "text": f"نص {i} #وسم", "likes": i,
          "label_id": "HATE_SPEECH_GROUP" if i % 4 == 0 else "NEUTRAL_OTHER",
          "confidence": 0.9, "created_at": f"2026-11-{1 + i % 5:02d}T10:00:00+00:00"}
         for i in range(20)]
STATS = metrics.compute(POSTS)


def gen_returning(*responses):
    calls = []

    def gen(model, prompt):
        calls.append(model)
        r = responses[len(calls) - 1]
        if isinstance(r, Exception):
            raise r
        return r
    gen.calls = calls
    return gen


def test_prompt_has_code_numbers_and_samples():
    p = build_prompt("event", STATS, POSTS)
    assert '"عدد_المنشورات": 20' in p and "#وسم" in p
    assert p.count('"text"') == 15  # عينة أكثر 15 تفاعلاً
    assert '"نسبة_الضار": "25%"' in p  # نِسب جاهزة لا كسور عشرية


def test_model_summary_trimmed_to_three_lines():
    gen = gen_returning(json.dumps({"summary_ar": "أ\nب\nج\nد"}))
    text, model = Summarizer("m", "l", gen, sleep=lambda s: None).summarize("event", STATS, POSTS)
    assert text == "أ\nب\nج" and model == "m"


def test_fallback_then_template():
    gen = gen_returning(RuntimeError("503"), "not json", json.dumps({"summary_ar": ""}))
    text, model = Summarizer("m", "l", gen, sleep=lambda s: None).summarize("page", STATS, POSTS)
    assert model == TEMPLATE_MODEL and gen.calls == ["m", "l", "m"]
    lines = text.splitlines()
    assert len(lines) == 3 and lines[0].startswith("المحتوى:") and lines[2].startswith("الوضع:")


def test_template_event_uses_numbers():
    text = template_summary("event", STATS)
    assert "20 منشوراً" in text and "25%" in text and len(text.splitlines()) == 3
