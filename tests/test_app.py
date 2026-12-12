# tests/test_app.py
"""اختبار دخان للواجهة: كل الأقسام تُعرض بدون أخطاء، وصفحة النتيجة كاملة."""
import sys
from pathlib import Path

import pytest

streamlit_testing = pytest.importorskip("streamlit.testing.v1")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).parent))
from test_jobs import SAMPLE, run  # noqa: E402

from tracker.core import db  # noqa: E402
from tracker.sources.file_import import import_files  # noqa: E402
from tracker.ui import texts as T  # noqa: E402


@pytest.fixture
def app(tmp_path, monkeypatch):
    path = tmp_path / "t.db"
    conn = db.connect(str(path))
    job_id, _ = import_files(conn, [(SAMPLE.name, SAMPLE.read_bytes())], "hashtag",
                             params={"title": "#تجربة"})
    run(conn, job_id)
    conn.close()
    monkeypatch.setenv("TRACKER_DB_PATH", str(path))
    monkeypatch.setenv("GEMINI_API_KEY", "")
    at = streamlit_testing.AppTest.from_file(str(ROOT / "tracker" / "app.py"),
                                             default_timeout=30)
    at.db_path = str(path)
    return at


def test_every_page_renders(app):
    app.run()
    assert not app.exception
    for page in T.PAGES:
        app.sidebar.radio[0].set_value(page).run()
        assert not app.exception, page


def test_history_shows_full_result(app):
    app.run()
    app.sidebar.radio[0].set_value(T.PAGE_HISTORY).run()
    assert not app.exception
    html = " ".join(m.value for m in app.markdown)
    assert T.SUMMARY_TITLE in html and T.DISCLAIMER in html
    assert "tr-post gap" in html  # فجوة البوست والتعليقات مميّزة
    assert T.CARD_IGNITION in html
    assert any(T.COMMENTS_EXPANDER.split(" (")[0] in ex.label for ex in app.expander)


def test_upload_without_key_shows_arabic_error(app):
    app.run()
    app.checkbox[0].check().run()  # الملف التجريبي
    assert any("الكلفة التقديرية" in i.value for i in app.info)
    app.button[0].click().run()
    assert any(T.NO_KEY in err.value for err in app.error)
    assert len(db.list_jobs(db.connect(app.db_path))) == 1  # لا مهمة ناقصة بلا مفتاح


@pytest.fixture
def fetch_app(tmp_path, monkeypatch):
    """الواجهة مع Apify و Gemini مزيّفين."""
    import json as _json

    from test_fetch import FakeRunner, X_POSTS, X_REPLIES, engines

    from tracker.analysis.classifier import Classifier
    from tracker.analysis.summarizer import Summarizer
    from tracker.sources import apify_runner, apify_x

    clf, summ = engines()
    monkeypatch.setattr(Classifier, "from_settings", classmethod(lambda cls, s: clf))
    monkeypatch.setattr(Summarizer, "from_settings", classmethod(lambda cls, s: summ))
    data = {apify_x.SEARCH_ACTOR: X_POSTS, apify_x.REPLIES_ACTOR: X_REPLIES}
    monkeypatch.setattr(apify_runner, "ApifyRunner", lambda *a, **k: FakeRunner(data))
    monkeypatch.setenv("TRACKER_DB_PATH", str(tmp_path / "f.db"))
    monkeypatch.setenv("APIFY_TOKEN", "fake")
    assert _json  # يبقي الاستيراد مستخدماً
    return streamlit_testing.AppTest.from_file(str(ROOT / "tracker" / "app.py"),
                                               default_timeout=30)


def test_hashtag_fetch_flow(fetch_app):
    at = fetch_app
    at.run()
    at.sidebar.radio[0].set_value(T.PAGE_HASHTAG).run()
    at.text_input[0].input("أزمة_المياه_التجريبية").run()
    assert any("الكلفة التقديرية" in i.value for i in at.info)
    at.button[0].click().run()
    assert not at.exception
    html = " ".join(m.value for m in at.markdown)
    assert "tr-post gap" in html and T.DISCLAIMER in html
    at.button[0].click().run()  # نفس الطلب في نفس اليوم ← نتيجة محفوظة
    assert any(T.CACHED in i.value for i in at.info)


def test_page_url_detection_in_ui(fetch_app):
    at = fetch_app
    at.run()
    at.sidebar.radio[0].set_value(T.PAGE_PAGE).run()
    at.text_input[0].input("https://example.com/x").run()
    assert any("الرابط غير معروف" in e.value for e in at.error)
    at.text_input[0].input("https://www.facebook.com/SomePage").run()
    assert any("فيسبوك" in c.value for c in at.caption)


def test_demo_save_then_open(app, tmp_path, monkeypatch):
    monkeypatch.setenv("TRACKER_DEMO_PATH", str(tmp_path / "demo.json"))
    app.run()
    app.sidebar.radio[0].set_value(T.PAGE_DEMO).run()
    assert any(T.DEMO_MISSING in i.value for i in app.info)
    app.sidebar.radio[0].set_value(T.PAGE_HISTORY).run()
    next(b for b in app.button if b.label == T.DEMO_SAVE).click().run()
    assert (tmp_path / "demo.json").exists()
    app.sidebar.radio[0].set_value(T.PAGE_DEMO).run()
    assert not app.exception
    assert any("وضع العرض" in s.value for s in app.success)
    assert T.SUMMARY_TITLE in " ".join(m.value for m in app.markdown)


def test_safe_text_blocks_markdown():
    from tracker.ui.components import e
    out = e("- سطر يبدأ بشرطة\n\n\n\n#وسم_طويل_جدا <b>x</b>")
    assert "<b>" not in out and "&lt;b&gt;" in out
    assert out.count("<br>") == 2  # سطر فارغ واحد على الأكثر بين الفقرات
    assert "_" not in out and not out.startswith("-")


def test_opinion_demo_renders_report(app):
    app.run()
    app.sidebar.radio[0].set_value(T.PAGE_OPINION).run()
    assert not app.exception
    next(b for b in app.button if b.label == T.OP_DEMO_LOAD).click().run()
    assert not app.exception
    assert any(T.OP_SYNTHETIC in w.value for w in app.warning)
    html = " ".join(m.value for m in app.markdown)
    assert T.OP_TOPICS in html and T.OP_INSIGHTS in html and "أزمة الكهرباء" in " ".join(
        s.value for s in app.subheader)


def test_opinion_analysis_with_fake_gemini(app, monkeypatch):
    from test_opinion import FakeGemini

    from tracker.opinion.engine import OpinionEngine

    fake = FakeGemini()
    monkeypatch.setattr(OpinionEngine, "from_settings", classmethod(
        lambda cls, s: OpinionEngine("main", "lite", fake.make, sleep=lambda x: None)))
    app.run()
    app.sidebar.radio[0].set_value(T.PAGE_OPINION).run()
    app.radio(key="op_mode").set_value(T.OP_MODE_SAVED).run()
    app.text_input(key="op_event").input("أزمة تجريبية").run()
    app.multiselect(key="op_jobs").select(app.multiselect(key="op_jobs").options[0]).run()
    assert any("الكلفة التقديرية" in i.value for i in app.info)
    app.button(key="op_start").click().run()
    assert not app.exception
    assert "أزمة تجريبية" in " ".join(s.value for s in app.subheader)


def test_opinion_topic_x_one_click(fetch_app, monkeypatch):
    from test_opinion import FakeGemini

    from tracker.opinion.engine import OpinionEngine

    fake = FakeGemini()
    monkeypatch.setattr(OpinionEngine, "from_settings", classmethod(
        lambda cls, s: OpinionEngine("main", "lite", fake.make, sleep=lambda x: None)))
    at = fetch_app
    at.run()
    at.sidebar.radio[0].set_value(T.PAGE_OPINION).run()
    assert at.radio(key="op_mode").value == T.OP_MODE_TOPIC
    at.text_input(key="tp_event").input("مشكلة المياه").run()
    at.multiselect(key="tp_platforms").set_value(["X"]).run()
    at.text_input(key="tp_words").input("انقطاع المياه").run()
    assert any("الكلفة التقديرية" in i.value for i in at.info)
    at.button(key="tp_start").click().run()
    assert not at.exception
    assert "مشكلة المياه" in " ".join(s.value for s in at.subheader)


def test_opinion_topic_youtube_one_click(fetch_app, monkeypatch):
    from test_opinion import FakeGemini
    from test_youtube import FakeHTTP

    from tracker.opinion.engine import OpinionEngine
    from tracker.sources import youtube as yt

    fake = FakeGemini()
    monkeypatch.setattr(OpinionEngine, "from_settings", classmethod(
        lambda cls, s: OpinionEngine("main", "lite", fake.make, sleep=lambda x: None)))
    monkeypatch.setattr(yt, "YouTubeClient",
                        lambda key, http_get=None: yt.__dict__["_Real"]("k", FakeHTTP()))
    monkeypatch.setenv("YOUTUBE_API_KEY", "fake")
    at = fetch_app
    at.run()
    at.sidebar.radio[0].set_value(T.PAGE_OPINION).run()
    at.text_input(key="tp_event").input("عيد التحرير").run()
    at.text_input(key="tp_words").input("عيد التحرير").run()
    assert at.multiselect(key="tp_platforms").value == [T.OP_YT]
    at.button(key="tp_start").click().run()
    assert not at.exception
    assert "عيد التحرير" in " ".join(s.value for s in at.subheader)
