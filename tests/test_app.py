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
