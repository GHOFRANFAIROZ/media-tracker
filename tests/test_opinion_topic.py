# tests/test_opinion_topic.py
"""«موضوع جديد»: بحث بالكلمات على X، وروابط صفحات فيسبوك، ثم قراءة الآراء (بلا اتصال حقيقي)."""
import sys
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from test_fetch import FB_COMMENTS, FB_POSTS, X_POSTS, X_REPLIES, FakeRunner  # noqa: E402
from test_opinion import FakeGemini, engine  # noqa: E402

from tracker.core import db  # noqa: E402
from tracker.core.config import Settings  # noqa: E402
from tracker.opinion import store, topic  # noqa: E402
from tracker.sources import apify_facebook as fb  # noqa: E402
from tracker.sources import apify_x as xs  # noqa: E402
from tracker.sources.base import FetchError  # noqa: E402

SETTINGS = replace(Settings.from_env({}), author_hash_salt="s", max_usd_per_job=3.0,
                   top_posts_for_comments=3, max_comments_per_post=10)


def test_search_query_or_between_phrases_and_place():
    q = xs.search_query("انقطاع المياه، شح المياه", ["سوريا", "حلب"])
    assert q == "(انقطاع المياه OR شح المياه) (سوريا OR حلب) lang:ar"
    assert xs.search_query("المياه") == "المياه lang:ar"


def test_x_spec_uses_free_search_not_hashtag():
    spec = topic.TopicSpec("مشكلة المياه", words="انقطاع المياه", country="سوريا",
                           date_from=date(2026, 11, 1), date_to=date(2026, 11, 7))
    (s,) = topic.fetch_specs(spec)
    assert s.extra["search"] and "#" not in s.query and "سوريا" not in s.query
    spec.require_place = True
    assert "سوريا" in topic.fetch_specs(spec)[0].query


@pytest.mark.parametrize("kw, msg", [
    (dict(event=" "), topic.MSG_EVENT),
    (dict(event="حدث", words=" ، "), topic.MSG_WORDS),
    (dict(event="حدث", platform="facebook"), topic.MSG_PAGES),
])
def test_missing_inputs_have_arabic_errors(kw, msg):
    with pytest.raises(FetchError, match=msg[:10]):
        topic.fetch_specs(topic.TopicSpec(**kw))


def test_bad_facebook_link_rejected():
    spec = topic.TopicSpec("حدث", platform="facebook", pages=["https://x.com/abc"])
    with pytest.raises(FetchError):
        topic.fetch_specs(spec)


def test_run_topic_x_end_to_end():
    conn = db.connect(":memory:")
    runner = FakeRunner({xs.SEARCH_ACTOR: X_POSTS, xs.REPLIES_ACTOR: X_REPLIES})
    spec = topic.TopicSpec("مشكلة المياه", words="المياه", country="سوريا", region="حلب",
                           group="المزارعون", count=50)
    report_id, job_ids, errors = topic.run_topic(conn, SETTINGS, spec, runner,
                                                 engine(FakeGemini()))
    assert not errors and len(job_ids) == 1
    assert runner.calls[0][1]["searchTerms"] == ["المياه lang:ar"]
    job = db.get_job(conn, job_ids[0])
    assert job["status"] == "pending"  # لا تصنيف ضرر في هذا المسار
    rep = store.get_report(conn, report_id)
    assert rep["meta"]["scope"]["region"] == "حلب" and rep["stats"]["n_items"] > 0


def test_run_topic_context_reaches_prompt():
    conn = db.connect(":memory:")
    fake = FakeGemini()
    runner = FakeRunner({xs.SEARCH_ACTOR: X_POSTS})
    spec = topic.TopicSpec("مشكلة المياه", words="المياه", country="سوريا", region="حلب",
                           with_comments=False)
    topic.run_topic(conn, SETTINGS, spec, runner, engine(fake))
    assert all("النطاق: سوريا، حلب." in p for p in fake.prompts)


def test_run_topic_facebook_pages_one_failing():
    conn = db.connect(":memory:")
    runner = FakeRunner({fb.POSTS_ACTOR: FB_POSTS, fb.COMMENTS_ACTOR: FB_COMMENTS})
    spec = topic.TopicSpec("حدث", platform="facebook",
                           pages=topic.parse_pages("https://www.facebook.com/a\n"
                                                   "https://www.facebook.com/b?locale=ar"))
    report_id, job_ids, _ = topic.run_topic(conn, SETTINGS, spec, runner, engine(FakeGemini()))
    assert len(job_ids) == 2 and store.get_report(conn, report_id)

    runner = FakeRunner({}, fail={fb.POSTS_ACTOR: "رصيد غير كافٍ"})
    with pytest.raises(FetchError, match="تعذّر الجلب"):
        topic.run_topic(conn, SETTINGS, spec, runner, engine(FakeGemini()))


def test_estimate_respects_cap():
    spec = topic.TopicSpec("حدث", words="كلمة", count=500, top_n=20, per_post=200)
    est = topic.estimate(spec, SETTINGS)
    assert est["total"] > 0 and est["n_items"] <= 1500
    with pytest.raises(FetchError):
        topic.run_topic(db.connect(":memory:"), replace(SETTINGS, max_usd_per_job=0.01), spec,
                        FakeRunner({}), engine(FakeGemini()))
