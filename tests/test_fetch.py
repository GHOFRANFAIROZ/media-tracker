# tests/test_fetch.py
"""اختبارات الجلب بنقرة واحدة مع Apify مزيّف (لا اتصال حقيقي)."""
import json
from dataclasses import replace
from datetime import date
from types import SimpleNamespace

import pytest

from tracker.core import db
from tracker.core.config import Settings
from tracker.pipeline import jobs
from tracker.pipeline.cost import estimate_apify_usd
from tracker.sources import apify_facebook as fb
from tracker.sources import apify_x as xs
from tracker.sources.apify_runner import (
    MSG_BAD_TOKEN, MSG_GENERIC, MSG_NO_TOKEN, MSG_PLAN, ApifyRunner, friendly_error,
)
from tracker.sources.base import FetchError
from test_jobs import SAMPLE, fake_classify
from tracker.analysis.classifier import Classifier
from tracker.analysis.summarizer import Summarizer

ITEMS = json.loads(SAMPLE.read_text(encoding="utf-8"))
X_POSTS = [i for i in ITEMS if not i.get("isReply")]
X_REPLIES = [i for i in ITEMS if i.get("isReply")]
SETTINGS = replace(Settings.from_env({}), author_hash_salt="s", max_usd_per_job=3.0)

FB_POSTS = [{"postId": f"p{i}", "url": f"https://www.facebook.com/page/posts/p{i}",
             "text": f"منشور {i}", "time": f"2026-11-{10 + i:02d}T09:00:00.000Z",
             "likes": 100 - i, "shares": 1, "comments": 30, "pageName": "صفحة اختبار"}
            for i in range(6)]
FB_COMMENTS = [{"id": f"c{j}", "facebookUrl": "https://www.facebook.com/page/posts/p0",
                "text": "تعليق حقير" if j % 2 else "تعليق عادي", "date": "2026-11-10",
                "profileName": "شخص", "threadingDepth": 0} for j in range(10)]


class FakeRunner:
    def __init__(self, data, fail=None):
        self.data, self.fail, self.calls = data, fail or {}, []
        self.last_usage_usd = 0.12

    def run(self, actor_id, run_input, max_items):
        self.calls.append((actor_id, run_input))
        if actor_id in self.fail:
            raise FetchError(self.fail[actor_id])
        return list(self.data.get(actor_id, []))


def engines():
    return (Classifier("m", "l", fake_classify, sleep=lambda s: None),
            Summarizer("m", "l", lambda m, p: json.dumps({"summary_ar": "ملخص"}),
                       sleep=lambda s: None))


def run(conn, spec, runner, **kw):
    clf, summ = engines()
    return jobs.run_fetch_job(conn, SETTINGS, spec, runner, clf, summ, **kw)


# ------------------------------------------------------------------ المدخلات


def test_url_detection():
    assert jobs.page_spec("https://www.facebook.com/SomePage").platform == "facebook"
    assert jobs.page_spec("facebook.com/x").query == "https://facebook.com/x"
    spec = jobs.page_spec("https://www.facebook.com/ar.euronews?locale=ar_AR")
    assert spec.query == "https://www.facebook.com/ar.euronews"
    spec = jobs.page_spec("https://x.com/some_acc/status/1")
    assert (spec.platform, spec.query, spec.title) == ("x", "some_acc", "@some_acc")
    assert jobs.page_spec("@acc2").query == "acc2"
    for bad in ("", "https://example.com/a", "https://x.com/search?q=a"):
        with pytest.raises(FetchError):
            jobs.page_spec(bad)


def test_hashtag_input():
    spec = jobs.hashtag_spec("وسم تجربة", "مياه", date(2026, 11, 1), date(2026, 11, 5), 100)
    assert spec.query == "#وسم_تجربة"
    ri = xs.hashtag_input(spec.query, spec.keywords, spec.date_from, spec.date_to, 20)
    assert ri["searchTerms"] == ["#وسم_تجربة مياه lang:ar"]
    assert ri["start"] == "2026-11-01" and ri["end"] == "2026-11-06"  # النهاية غير مشمولة
    assert ri["maxItems"] == 50  # الحد الأدنى للأداة
    with pytest.raises(FetchError):
        jobs.hashtag_spec("  ")
    with pytest.raises(FetchError):
        jobs.hashtag_spec("#a", date_from=date(2026, 11, 5), date_to=date(2026, 11, 1))


def test_inputs_for_comments():
    terms = xs.replies_input(["1", "2"], 200)["searchTerms"]
    assert terms == ["conversation_id:1", "conversation_id:2"]
    ci = fb.comments_input(["u1"], 50)
    assert ci["startUrls"] == [{"url": "u1"}] and ci["includeNestedComments"] is False


def test_cost_estimates():
    assert estimate_apify_usd("x", 20) == 0.02  # 50 تغريدة كحد أدنى
    assert estimate_apify_usd("facebook", 20, True, 5, 200) == 0.1 + 2.5
    est = jobs.estimate(jobs.hashtag_spec("#a", count=500), SETTINGS)
    assert est["total"] == round(est["apify"] + est["gemini"], 3) and est["total"] < 3


# ------------------------------------------------------------------ المسار كاملاً


def test_x_hashtag_end_to_end_with_replies():
    conn = db.connect(":memory:")
    runner = FakeRunner({xs.SEARCH_ACTOR: X_POSTS, xs.REPLIES_ACTOR: X_REPLIES})
    job_id, cached = run(conn, jobs.hashtag_spec("#أزمة_المياه_التجريبية"), runner)
    assert not cached
    job = db.get_job(conn, job_id)
    assert job["status"] == "done" and job["source"] == "apify"
    assert job["params"]["apify_usage_usd"] == 0.12
    assert job["params"]["fetched_posts"] == 24 and job["params"]["count"] == 50
    assert len(db.posts_with_labels(conn, job_id)) == 24
    assert len(db.comments_with_labels(conn, job_id)) == 47
    replies_call = runner.calls[1][1]["searchTerms"]
    assert len(replies_call) == 5  # أكثر 5 منشورات تفاعلاً
    assert db.latest_summary(conn, job_id)["kind"] == "event"


def test_same_day_cache_and_refresh():
    conn = db.connect(":memory:")
    runner = FakeRunner({xs.SEARCH_ACTOR: X_POSTS})
    spec = jobs.hashtag_spec("#a", with_comments=False)
    first, _ = run(conn, spec, runner)
    again, cached = run(conn, spec, runner)
    assert cached and again == first and len(runner.calls) == 1
    fresh, cached = run(conn, spec, runner, refresh=True)
    assert not cached and fresh != first


def test_x_account_is_trimmed_to_count():
    conn = db.connect(":memory:")
    job_id, _ = run(conn, jobs.page_spec("@acc", count=20, with_comments=False),
                    FakeRunner({xs.SEARCH_ACTOR: X_POSTS}))
    assert len(db.posts_with_labels(conn, job_id)) == 20
    assert db.latest_summary(conn, job_id)["kind"] == "page"


def test_facebook_page_with_comments():
    conn = db.connect(":memory:")
    runner = FakeRunner({fb.POSTS_ACTOR: FB_POSTS, fb.COMMENTS_ACTOR: FB_COMMENTS})
    job_id, _ = run(conn, jobs.page_spec("https://www.facebook.com/page", count=20), runner)
    comments = db.comments_with_labels(conn, job_id)
    assert len(comments) == 10 and all(c["post_id"] == "p0" for c in comments)
    assert runner.calls[1][1]["resultsLimit"] == SETTINGS.max_comments_per_post
    stats = db.latest_summary(conn, job_id)["stats"]
    assert stats["top_ignition"]["index"] == 0.5
    assert db.get_job(conn, job_id)["params"]["title"] == "صفحة اختبار"  # اسم الصفحة لا الرابط


def test_comment_failure_keeps_posts():
    conn = db.connect(":memory:")
    runner = FakeRunner({fb.POSTS_ACTOR: FB_POSTS}, fail={fb.COMMENTS_ACTOR: MSG_PLAN})
    job_id, _ = run(conn, jobs.page_spec("https://facebook.com/page"), runner)
    job = db.get_job(conn, job_id)
    assert job["status"] == "done" and job["params"]["comments_error"] == MSG_PLAN


def test_empty_and_errors_mark_job_failed():
    conn = db.connect(":memory:")
    with pytest.raises(FetchError) as err:
        run(conn, jobs.hashtag_spec("#a"), FakeRunner({}))
    assert "الخطة المجانية" in str(err.value)
    with pytest.raises(FetchError):
        run(conn, jobs.page_spec("https://facebook.com/p"),
            FakeRunner({}, fail={fb.POSTS_ACTOR: MSG_GENERIC}))
    assert {j["status"] for j in db.list_jobs(conn)} == {"failed"}


def test_too_costly_is_refused_before_any_call():
    conn = db.connect(":memory:")
    runner = FakeRunner({})
    cheap = replace(SETTINGS, max_usd_per_job=0.5)
    clf, summ = engines()
    with pytest.raises(FetchError):
        jobs.run_fetch_job(conn, cheap, jobs.page_spec("https://facebook.com/p", count=50),
                           runner, clf, summ)
    assert runner.calls == [] and db.list_jobs(conn) == []


# ------------------------------------------------------------------ ApifyRunner


class FakeActor:
    def __init__(self, result, exc=None):
        self.result, self.exc, self.kwargs = result, exc, None

    def call(self, *, run_input=None, max_items=None, max_total_charge_usd=None,
             run_timeout=None, logger="default"):
        self.kwargs = dict(run_input=run_input, max_items=max_items,
                           max_total_charge_usd=max_total_charge_usd, run_timeout=run_timeout)
        if self.exc:
            raise self.exc
        return self.result


class FakeClient:
    def __init__(self, actor, items):
        self._actor, self._items = actor, items

    def actor(self, actor_id):
        return self._actor

    def dataset(self, dataset_id):
        items = self._items
        return SimpleNamespace(iterate_items=lambda limit=None: iter(items[:limit]))


def test_runner_v3_object_and_cost_cap():
    run_obj = SimpleNamespace(default_dataset_id="d", status="SUCCEEDED", usage_total_usd=0.07)
    actor = FakeActor(run_obj)
    r = ApifyRunner("t", max_usd=3, client=FakeClient(actor, [{"a": 1}, {"b": 2}, "x"]))
    assert r.run("a/b", {"q": 1}, 2) == [{"a": 1}, {"b": 2}]
    assert float(actor.kwargs["max_total_charge_usd"]) == 3.0 and r.last_usage_usd == 0.07


def test_runner_dict_result_and_failures():
    actor = FakeActor({"defaultDatasetId": "d", "status": "FAILED",
                       "statusMessage": "Free plan users cannot run this Actor"})
    with pytest.raises(FetchError) as err:
        ApifyRunner("t", client=FakeClient(actor, [])).run("a/b", {}, 10)
    assert str(err.value) == MSG_PLAN
    with pytest.raises(FetchError) as err:
        ApifyRunner("")
    assert str(err.value) == MSG_NO_TOKEN


def test_friendly_errors():
    class UnauthorizedError(Exception):
        pass
    assert friendly_error(UnauthorizedError("x")) == MSG_BAD_TOKEN
    assert friendly_error(RuntimeError("Insufficient credit")) == MSG_PLAN
    assert friendly_error(RuntimeError("timeout")) == MSG_GENERIC


def test_user_chosen_comment_limits():
    conn = db.connect(":memory:")
    runner = FakeRunner({fb.POSTS_ACTOR: FB_POSTS, fb.COMMENTS_ACTOR: FB_COMMENTS})
    spec = jobs.page_spec("https://facebook.com/page", with_comments=True, top_n=3, per_post=5)
    assert jobs.estimate(spec, SETTINGS)["apify"] == estimate_apify_usd("facebook", 20, True, 3, 5)
    run(conn, spec, runner)
    ri = runner.calls[1][1]
    assert len(ri["startUrls"]) == 3 and ri["resultsLimit"] == 5
    assert spec.signature() != jobs.page_spec("https://facebook.com/page").signature()
