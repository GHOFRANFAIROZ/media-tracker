# tracker/opinion/store.py
"""جدولا الآراء في نفس قاعدة SQLite: تقرير لكل تحليل، وإشارة لكل نص.

لا يُخزَّن هنا أي نص أو اسم؛ النصوص تبقى في جدولي posts و comments.
"""
import json
from datetime import datetime, timezone

SCHEMA = """
CREATE TABLE IF NOT EXISTS opinion_reports (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  event TEXT NOT NULL,
  job_ids_json TEXT NOT NULL DEFAULT '[]',
  source TEXT NOT NULL DEFAULT 'analysis' CHECK (source IN ('analysis','demo')),
  frame_json TEXT, stats_json TEXT, overview_ar TEXT, insights_json TEXT,
  model TEXT, brief_model TEXT, meta_json TEXT DEFAULT '{}',
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS opinion_items (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  report_id INTEGER NOT NULL REFERENCES opinion_reports(id),
  item_type TEXT NOT NULL CHECK (item_type IN ('post','comment')),
  item_row_id INTEGER,
  relevant INTEGER NOT NULL DEFAULT 0, sentiment TEXT, stance TEXT, topic TEXT, demand TEXT,
  confidence REAL, model TEXT
);
"""


def ensure(conn):
    conn.executescript(SCHEMA)


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def save_report(conn, event, job_ids, frame, stats, brief, items, source="analysis",
                meta=None):
    """items: قائمة (item_type, item_row_id, Opinion). يرجع رقم التقرير."""
    ensure(conn)
    cur = conn.execute(
        "INSERT INTO opinion_reports (event, job_ids_json, source, frame_json, stats_json,"
        " overview_ar, insights_json, model, brief_model, meta_json, created_at)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (event, json.dumps(list(job_ids)), source,
         json.dumps({"topics": frame.topics, "demands": frame.demands,
                     "fallback": frame.fallback}, ensure_ascii=False),
         json.dumps(stats, ensure_ascii=False), brief.overview,
         json.dumps(brief.insights, ensure_ascii=False), frame.model, brief.model,
         json.dumps(meta or {}, ensure_ascii=False), _now()))
    report_id = cur.lastrowid
    conn.executemany(
        "INSERT INTO opinion_items (report_id, item_type, item_row_id, relevant, sentiment,"
        " stance, topic, demand, confidence, model) VALUES (?,?,?,?,?,?,?,?,?,?)",
        [(report_id, kind, row_id, int(o.relevant), o.sentiment, o.stance, o.topic, o.demand,
          o.confidence, o.model) for kind, row_id, o in items])
    conn.commit()
    return report_id


def _decode(row):
    out = dict(row)
    out["job_ids"] = json.loads(out.pop("job_ids_json") or "[]")
    out["frame"] = json.loads(out.pop("frame_json") or "{}")
    out["stats"] = json.loads(out.pop("stats_json") or "{}")
    out["insights"] = json.loads(out.pop("insights_json") or "[]")
    out["meta"] = json.loads(out.pop("meta_json") or "{}")
    return out


def list_reports(conn):
    ensure(conn)
    return [_decode(r) for r in conn.execute("SELECT * FROM opinion_reports ORDER BY id DESC")]


def get_report(conn, report_id):
    ensure(conn)
    row = conn.execute("SELECT * FROM opinion_reports WHERE id=?", (report_id,)).fetchone()
    return _decode(row) if row else None


def report_rows(conn, report_id):
    """إشارة كل نص مع نصه وتاريخه (بلا أي اسم أو معرّف للكاتب)."""
    ensure(conn)
    q = ("SELECT i.item_type, i.relevant, i.sentiment, i.stance, i.topic, i.demand,"
         " i.confidence, i.model, COALESCE(p.text, c.text) AS text,"
         " COALESCE(p.created_at, c.created_at) AS created_at,"
         " COALESCE(p.platform, c.platform) AS platform"
         " FROM opinion_items i"
         " LEFT JOIN posts p ON i.item_type='post' AND p.id=i.item_row_id"
         " LEFT JOIN comments c ON i.item_type='comment' AND c.id=i.item_row_id"
         " WHERE i.report_id=? ORDER BY i.id")
    rows = [dict(r) for r in conn.execute(q, (report_id,))]
    demo = conn.execute("SELECT meta_json FROM opinion_reports WHERE id=?",
                        (report_id,)).fetchone()
    texts = json.loads(demo[0] or "{}").get("demo_texts") if demo else None
    if texts:  # تقرير العرض: النصوص محفوظة معه لأنه بلا مهام جلب
        for r, t in zip(rows, texts):
            r.update(t)
    return rows
