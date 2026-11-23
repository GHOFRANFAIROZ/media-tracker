# tests/test_jobs.py
"""اختبار التحليل الكامل لمهمة: استيراد ← تصنيف ← مؤشرات ← ملخص (بدون شبكة)."""
import json
from pathlib import Path

from tracker.analysis.classifier import Classifier
from tracker.analysis.summarizer import Summarizer
from tracker.core import db
from tracker.pipeline.jobs import analyze_job, comments_to_classify
from tracker.sources.file_import import import_files

SAMPLE = Path(__file__).resolve().parents[1] / "sample_data" / "sample_x_hashtag.json"
HARM_WORDS = ("حقير", "اطرد", "نكسّر", "نحرق", "ضرب", "حشرات", "طائفة", "لا يستحق")


def fake_classify(model, prompt):
    items = json.loads(prompt.split("<DATA>")[-1].split("</DATA>")[0])
    out = []
    for it in items:
        harmful = any(w in it["text"] for w in HARM_WORDS)
        out.append({"id": it["id"], "label_id": "HATE_SPEECH_GROUP" if harmful else
                    "NEUTRAL_OTHER", "reason_ar": "سبب", "confidence": 0.8})
    return json.dumps(out, ensure_ascii=False)


def run(conn, job_id, **kw):
    clf = Classifier("m", "l", fake_classify, sleep=lambda s: None)
    summ = Summarizer("m", "l", lambda m, p: json.dumps({"summary_ar": "سطر\nسطر"}),
                      sleep=lambda s: None)
    return analyze_job(conn, job_id, clf, summ, **kw)


def test_analyze_sample_end_to_end():
    conn = db.connect(":memory:")
    job_id, _ = import_files(conn, [(SAMPLE.name, SAMPLE.read_bytes())], "hashtag")
    stages = []
    stats = run(conn, job_id, progress=lambda s, d, t: stages.append(s))
    assert {"posts", "comments", "summary"} <= set(stages)
    assert stats["n_posts"] == 24 and 0 < stats["harmful_pct"] < 0.5
    assert stats["top_ignition"]["n"] == 25 and stats["gap_posts"]
    assert db.get_job(conn, job_id)["status"] == "done"
    assert db.latest_summary(conn, job_id)["text_ar"] == "سطر\nسطر"
    assert db.get_job(conn, job_id)["params"]["title"] == "#أزمة_المياه_التجريبية"
    # تشغيل ثانٍ لا يعيد تصنيف ما صُنِّف
    n_before = conn.execute("SELECT COUNT(*) FROM classifications").fetchone()[0]
    run(conn, job_id)
    assert conn.execute("SELECT COUNT(*) FROM classifications").fetchone()[0] == n_before


def test_comment_selection_limits():
    posts = [{"post_id": "a", "likes": 10}, {"post_id": "b", "likes": 1}]
    comments = ([{"post_id": "a", "is_direct": 1}] * 5 + [{"post_id": "b", "is_direct": 1}] * 5
                + [{"post_id": "a", "is_direct": 0}])
    assert len(comments_to_classify(posts, comments, top_n=1, per_post=3)) == 3
    assert len(comments_to_classify(posts, comments)) == 10


def test_failed_job_is_marked():
    conn = db.connect(":memory:")
    job_id, _ = import_files(conn, [(SAMPLE.name, SAMPLE.read_bytes())], "page")

    class Boom:
        def classify(self, *a, **k):
            raise RuntimeError("x")
    try:
        analyze_job(conn, job_id, Boom(), None)
    except RuntimeError:
        pass
    assert db.get_job(conn, job_id)["status"] == "failed"
