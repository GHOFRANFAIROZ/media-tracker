# tracker/core/db.py
"""SQLite: إنشاء الجداول والقراءة والكتابة (sqlite3 من المكتبة القياسية)."""
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  type TEXT NOT NULL CHECK (type IN ('hashtag','page')),
  platform TEXT NOT NULL CHECK (platform IN ('x','facebook','youtube')),
  params_json TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending'
    CHECK (status IN ('pending','running','done','failed')),
  est_cost_usd REAL DEFAULT 0,
  error TEXT,
  source TEXT NOT NULL DEFAULT 'apify' CHECK (source IN ('apify','file','demo'))
);
CREATE TABLE IF NOT EXISTS posts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  job_id INTEGER NOT NULL REFERENCES jobs(id),
  platform TEXT NOT NULL, post_id TEXT NOT NULL, url TEXT,
  author_name TEXT, author_handle TEXT, created_at TEXT, text TEXT,
  likes INTEGER DEFAULT 0, reposts INTEGER DEFAULT 0,
  replies_count INTEGER DEFAULT 0, views INTEGER, raw_json TEXT,
  UNIQUE (platform, post_id, job_id)
);
CREATE TABLE IF NOT EXISTS comments (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  job_id INTEGER NOT NULL REFERENCES jobs(id),
  platform TEXT NOT NULL, comment_id TEXT NOT NULL, post_id TEXT NOT NULL,
  created_at TEXT, text TEXT, likes INTEGER DEFAULT 0,
  author_hash TEXT, is_direct INTEGER NOT NULL DEFAULT 1, raw_json TEXT,
  UNIQUE (platform, comment_id, job_id)
);
CREATE TABLE IF NOT EXISTS classifications (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  item_type TEXT NOT NULL CHECK (item_type IN ('post','comment')),
  item_id INTEGER NOT NULL, label_id TEXT NOT NULL, reason_ar TEXT,
  confidence REAL, model TEXT, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS summaries (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  job_id INTEGER NOT NULL REFERENCES jobs(id),
  kind TEXT NOT NULL CHECK (kind IN ('event','page')),
  text_ar TEXT, stats_json TEXT, model TEXT, created_at TEXT NOT NULL
);
"""


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect(path):
    if path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False)  # Streamlit يعيد التشغيل في خيوط
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    _migrate(conn)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _migrate(conn):
    """قواعد بيانات قديمة: قيد المنصة لا يقبل youtube، فيُعاد بناء جدول المهام بنفس بياناته."""
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='jobs'").fetchone()
    if not row or "'youtube'" in row[0]:
        return
    new_sql = SCHEMA.split("CREATE TABLE IF NOT EXISTS posts")[0].replace(
        "CREATE TABLE IF NOT EXISTS jobs", "CREATE TABLE jobs_new")
    conn.execute("PRAGMA foreign_keys = OFF")
    with conn:
        conn.execute(new_sql.strip().rstrip(";"))
        conn.execute("INSERT INTO jobs_new SELECT * FROM jobs")
        conn.execute("DROP TABLE jobs")
        conn.execute("ALTER TABLE jobs_new RENAME TO jobs")


def create_job(conn, job):
    cur = conn.execute(
        "INSERT INTO jobs (type, platform, params_json, created_at, status, est_cost_usd, source)"
        " VALUES (?,?,?,?,?,?,?)",
        (job.type, job.platform, json.dumps(job.params, ensure_ascii=False), _now(),
         job.status, job.est_cost_usd, job.source))
    conn.commit()
    job.id = cur.lastrowid
    return job.id


def set_job_status(conn, job_id, status, error=None):
    conn.execute("UPDATE jobs SET status=?, error=? WHERE id=?", (status, error, job_id))
    conn.commit()


def save_posts(conn, job_id, posts):
    """يحفظ البوستات ويتجاهل المكرر داخل نفس المهمة. يرجع عدد المحفوظ."""
    n = 0
    for p in posts:
        cur = conn.execute(
            "INSERT OR IGNORE INTO posts (job_id, platform, post_id, url, author_name,"
            " author_handle, created_at, text, likes, reposts, replies_count, views, raw_json)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (job_id, p.platform, p.post_id, p.url, p.author_name, p.author_handle,
             p.created_at, p.text, p.likes, p.reposts, p.replies_count, p.views,
             json.dumps(p.raw, ensure_ascii=False)))
        n += cur.rowcount
    conn.commit()
    return n


def save_comments(conn, job_id, comments):
    """يحفظ التعليقات بدون أي اسم للمعلّق (author_hash فقط)."""
    n = 0
    for c in comments:
        cur = conn.execute(
            "INSERT OR IGNORE INTO comments (job_id, platform, comment_id, post_id, created_at,"
            " text, likes, author_hash, is_direct, raw_json) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (job_id, c.platform, c.comment_id, c.post_id, c.created_at, c.text, c.likes,
             c.author_hash, int(c.is_direct), json.dumps(c.raw, ensure_ascii=False)))
        n += cur.rowcount
    conn.commit()
    return n


def save_classification(conn, item_type, item_row_id, cls):
    conn.execute(
        "INSERT INTO classifications (item_type, item_id, label_id, reason_ar, confidence,"
        " model, created_at) VALUES (?,?,?,?,?,?,?)",
        (item_type, item_row_id, cls.label_id, cls.reason_ar, cls.confidence, cls.model, _now()))
    conn.commit()


def save_summary(conn, job_id, kind, text_ar, stats, model):
    conn.execute(
        "INSERT INTO summaries (job_id, kind, text_ar, stats_json, model, created_at)"
        " VALUES (?,?,?,?,?,?)",
        (job_id, kind, text_ar, json.dumps(stats, ensure_ascii=False), model, _now()))
    conn.commit()


def get_posts(conn, job_id):
    return [dict(r) for r in conn.execute(
        "SELECT * FROM posts WHERE job_id=? ORDER BY created_at", (job_id,))]


def get_comments(conn, job_id, post_id=None, direct_only=True):
    q, args = "SELECT * FROM comments WHERE job_id=?", [job_id]
    if post_id is not None:
        q += " AND post_id=?"
        args.append(post_id)
    if direct_only:
        q += " AND is_direct=1"
    return [dict(r) for r in conn.execute(q, args)]


def list_jobs(conn):
    return [dict(r) for r in conn.execute("SELECT * FROM jobs ORDER BY id DESC")]


def get_job(conn, job_id):
    row = conn.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    if row is None:
        return None
    job = dict(row)
    job["params"] = json.loads(job.get("params_json") or "{}")
    return job


_LATEST = ("LEFT JOIN classifications c ON c.id = (SELECT MAX(id) FROM classifications"
           " WHERE item_type='{t}' AND item_id={a}.id)")


def posts_with_labels(conn, job_id):
    """البوستات مع آخر تصنيف لكل منها (أو None إن لم تُصنَّف)."""
    q = ("SELECT p.*, c.label_id, c.reason_ar, c.confidence, c.model AS cls_model"
         " FROM posts p " + _LATEST.format(t="post", a="p") +
         " WHERE p.job_id=? ORDER BY p.created_at")
    return [dict(r) for r in conn.execute(q, (job_id,))]


def comments_with_labels(conn, job_id):
    q = ("SELECT m.id, m.platform, m.comment_id, m.post_id, m.created_at, m.text, m.likes,"
         " m.author_hash, m.is_direct, c.label_id, c.reason_ar, c.confidence,"
         " c.model AS cls_model FROM comments m " + _LATEST.format(t="comment", a="m") +
         " WHERE m.job_id=?")
    return [dict(r) for r in conn.execute(q, (job_id,))]


def latest_summary(conn, job_id):
    row = conn.execute("SELECT * FROM summaries WHERE job_id=? ORDER BY id DESC LIMIT 1",
                       (job_id,)).fetchone()
    if row is None:
        return None
    out = dict(row)
    out["stats"] = json.loads(out.get("stats_json") or "{}")
    return out


def save_classifications(conn, item_type, pairs):
    """pairs: قائمة (row_id, Classification). حفظ دفعة واحدة."""
    now = _now()
    conn.executemany(
        "INSERT INTO classifications (item_type, item_id, label_id, reason_ar, confidence,"
        " model, created_at) VALUES (?,?,?,?,?,?,?)",
        [(item_type, int(rid), c.label_id, c.reason_ar, c.confidence, c.model, now)
         for rid, c in pairs])
    conn.commit()


def update_job_params(conn, job_id, params):
    conn.execute("UPDATE jobs SET params_json=? WHERE id=?",
                 (json.dumps(params, ensure_ascii=False), job_id))
    conn.commit()
