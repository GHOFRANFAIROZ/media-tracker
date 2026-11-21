# tests/test_core.py
"""اختبارات النواة: الإعدادات والوسوم وقاعدة البيانات وإخفاء هوية المعلّقين."""
from tracker.core import db, labels
from tracker.core.config import Settings
from tracker.core.models import Classification, Comment, Job, Post, hash_author


def test_labels():
    assert len(labels.ALLOWED_LABELS) == 8
    assert len(labels.HARMFUL_LABELS) == 6
    assert not labels.is_harmful("PROTECTED_POLITICAL_OPINION")
    assert not labels.is_harmful("NEUTRAL_OTHER")
    assert labels.is_harmful("CALL_FOR_VIOLENCE")
    assert labels.label_ar("غير موجود") == "محايد أو غير ذلك"


def test_settings_defaults_and_bad_values():
    s = Settings.from_env({"MAX_POSTS_PER_JOB": "abc", "MAX_USD_PER_JOB": "2.5"})
    assert s.max_posts_per_job == 500
    assert s.max_usd_per_job == 2.5
    assert s.gemini_model == "gemini-3.8-flash"


def test_hash_author_is_salted_and_not_reversible():
    a = hash_author("Some Name", "salt1")
    assert a != hash_author("Some Name", "salt2")
    assert "Some Name" not in a and len(a) == 64
    assert hash_author("", "s") is None


def test_db_roundtrip_and_dedupe():
    conn = db.connect(":memory:")
    jid = db.create_job(conn, Job(type="hashtag", platform="x", params={"q": "#وسم"}))
    p = Post(platform="x", post_id="1", text="نص", likes=3, reposts=1, replies_count=2)
    assert p.engagement == 6
    assert db.save_posts(conn, jid, [p, p]) == 1
    c1 = Comment(platform="x", comment_id="c1", post_id="1", author_hash=hash_author("u", "s"))
    c2 = Comment(platform="x", comment_id="c2", post_id="1", is_direct=False)
    assert db.save_comments(conn, jid, [c1, c2]) == 2
    assert len(db.get_comments(conn, jid, "1")) == 1
    assert len(db.get_comments(conn, jid, "1", direct_only=False)) == 2
    cols = [r[1] for r in conn.execute("PRAGMA table_info(comments)")]
    assert "author_name" not in cols
    row_id = db.get_posts(conn, jid)[0]["id"]
    db.save_classification(conn, "post", row_id, Classification("post", "1", "NEUTRAL_OTHER"))
    db.set_job_status(conn, jid, "done")
    assert db.list_jobs(conn)[0]["status"] == "done"
