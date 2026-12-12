# tests/test_youtube.py
"""يوتيوب: البحث، واختيار الفيديوهات الأكثر تعليقاً، والتعليقات بلا هوية (بلا اتصال حقيقي)."""
import sys
import urllib.parse
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from test_opinion import FakeGemini, engine  # noqa: E402

from tracker.core import db  # noqa: E402
from tracker.core.config import Settings  # noqa: E402
from tracker.opinion import store, topic  # noqa: E402
from tracker.sources import youtube as yt  # noqa: E402
from tracker.sources.base import FetchError  # noqa: E402

yt._Real = yt.YouTubeClient  # للاختبار عبر الواجهة بعد استبدال الصنف
SETTINGS = Settings.from_env({"AUTHOR_HASH_SALT": "s"})
VIDEOS = {"v1": 120, "v2": 0, "v3": 40}


class FakeHTTP:
    def __init__(self, videos=None):
        self.videos, self.urls = videos if videos is not None else VIDEOS, []

    def __call__(self, url):
        self.urls.append(url)
        endpoint = url.split("/v3/")[1].split("?")[0]
        q = dict(urllib.parse.parse_qsl(url.split("?", 1)[1]))
        if endpoint == "search":
            return {"items": [{"id": {"videoId": v}} for v in self.videos]}
        if endpoint == "videos":
            return {"items": [{"id": v, "snippet": {"title": f"فيديو {v} عن عيد التحرير",
                                                    "channelTitle": "قناة أخبار",
                                                    "publishedAt": "2026-12-08T10:00:00Z"},
                               "statistics": {"commentCount": str(self.videos[v])}}
                              for v in q["id"].split(",")]}
        n = min(int(q["maxResults"]), 3)
        return {"items": [{"id": f"{q['videoId']}-{i}", "snippet": {"topLevelComment": {
            "id": f"{q['videoId']}-{i}", "snippet": {
                "textOriginal": f"رأي {i} عن الاحتفالات في {q['videoId']}",
                "authorDisplayName": "شخص",
                "authorChannelId": {"value": f"UC{i}"}, "likeCount": i,
                "publishedAt": "2026-12-08T12:00:00Z"}}}} for i in range(n)]}


def test_collect_picks_most_commented_and_hides_authors():
    http = FakeHTTP()
    client = yt.YouTubeClient("k", http)
    posts, comments, info = yt.collect(client, ["عيد التحرير"], date(2026, 12, 5),
                                       date(2026, 12, 10), 5, 50, "s")
    assert [p.post_id for p in posts] == ["v1", "v3"]  # بلا تعليقات ← يُستبعد
    assert len(comments) == 6 and all(c.author_hash and "شخص" not in str(c.raw)
                                      for c in comments)
    search = [u for u in http.urls if "/search?" in u][0]
    assert "publishedAfter=2026-12-05T00%3A00%3A00Z" in search
    assert "publishedBefore=2026-12-11T00%3A00%3A00Z" in search
    assert info["quota_units"] > 100


def test_no_key_and_no_videos_explain():
    with pytest.raises(FetchError, match="YOUTUBE_API_KEY"):
        yt.YouTubeClient("")
    with pytest.raises(FetchError, match="فيديوهات"):
        yt.collect(yt.YouTubeClient("k", FakeHTTP({})), ["x"], None, None, 5, 5, "s")


def test_run_topic_youtube_and_platform_breakdown():
    conn = db.connect(":memory:")
    spec = topic.TopicSpec("عيد التحرير", platforms=["youtube"], words="عيد التحرير، ذكرى التحرير",
                           date_from=date(2026, 12, 5), date_to=date(2026, 12, 10))
    report_id, job_ids, errors = topic.run_topic(conn, SETTINGS, spec, None,
                                                 engine(FakeGemini()),
                                                 yt_client=yt.YouTubeClient("k", FakeHTTP()))
    assert not errors and db.get_job(conn, job_ids[0])["platform"] == "youtube"
    rep = store.get_report(conn, report_id)
    assert rep["stats"]["n_comments"] == 6
    assert rep["meta"]["collection"][0]["platform"] == "youtube"
    assert "يوتيوب" in rep["stats"]["platform_counts"] or rep["stats"]["n_relevant"] == 0


def test_old_database_accepts_youtube(tmp_path):
    import sqlite3
    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.executescript(db.SCHEMA.replace(",'youtube'", ""))
    old.execute("INSERT INTO jobs (type, platform, created_at) VALUES ('page','x','t')")
    old.commit()
    old.close()
    conn = db.connect(str(path))
    conn.execute("INSERT INTO jobs (type, platform, created_at) VALUES ('hashtag','youtube','t')")
    assert [r[0] for r in conn.execute("SELECT platform FROM jobs ORDER BY id")] == ["x",
                                                                                     "youtube"]


def test_facebook_pages_filtered_by_words_and_period():
    from tracker.pipeline import jobs
    assert jobs.matches("احتفالات عيد التحرير في دمشق", ["عيد التحرير"])
    assert not jobs.matches("خبر عن الطقس", ["عيد التحرير"])
    assert jobs.in_period("2026-12-08T10:00", date(2026, 12, 5), date(2026, 12, 10))
    assert not jobs.in_period("2026-12-11T10:00", date(2026, 12, 5), date(2026, 12, 10))
    spec = topic.TopicSpec("عيد التحرير", platforms=["facebook", "youtube"],
                           words="عيد التحرير", pages=["https://www.facebook.com/sana"],
                           date_from=date(2026, 12, 5), date_to=date(2026, 12, 10))
    ytspec, page = topic.fetch_specs(spec)
    assert ytspec.platform == "youtube" and page.extra["phrases"] == ["عيد التحرير"]
    assert page.count == topic.FB_POSTS_FILTERED and page.date_to == date(2026, 12, 10)
