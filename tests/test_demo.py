# tests/test_demo.py
"""وضع العرض: الحفظ ثم التحميل يعيدان النتيجة نفسها، دون هوية المعلّقين."""
import json

import pytest

from test_jobs import SAMPLE, run
from tracker.analysis import metrics
from tracker.core import db
from tracker.pipeline import demo
from tracker.sources.file_import import import_files


@pytest.fixture
def analyzed():
    conn = db.connect(":memory:")
    job_id, _ = import_files(conn, [(SAMPLE.name, SAMPLE.read_bytes())], "hashtag",
                             params={"title": "#تجربة"})
    run(conn, job_id)
    return conn, job_id


def test_roundtrip_keeps_results(analyzed, tmp_path):
    conn, job_id = analyzed
    path = demo.save_demo(conn, job_id, tmp_path / "demo.json")
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["format"] == demo.FORMAT and "raw_json" not in json.dumps(data)
    assert "معلّق" not in json.dumps(data, ensure_ascii=False)  # أسماء المعلّقين لا تُصدَّر

    other = db.connect(":memory:")
    new_id = demo.load_demo_file(other, path)
    before = metrics.compute(db.posts_with_labels(conn, job_id),
                             db.comments_with_labels(conn, job_id))
    after = db.latest_summary(other, new_id)["stats"]
    for key in ("n_posts", "harmful_pct", "gap_posts", "labels"):
        assert after[key] == before[key]
    job = db.get_job(other, new_id)
    assert job["source"] == "demo" and job["status"] == "done"
    assert job["params"]["title"] == "#تجربة"
    assert db.latest_summary(other, new_id)["text_ar"] == "سطر\nسطر"
    assert demo.load_demo_file(other, path) == new_id  # لا يُكرَّر عند التحميل الثاني


def test_missing_and_invalid(tmp_path):
    conn = db.connect(":memory:")
    assert demo.load_demo_file(conn, tmp_path / "none.json") is None
    with pytest.raises(demo.DemoError):
        demo.import_demo(conn, {"format": "other"})
    bad = tmp_path / "bad.json"
    bad.write_text("{oops", encoding="utf-8")
    with pytest.raises(demo.DemoError):
        demo.load_demo_file(conn, bad)
