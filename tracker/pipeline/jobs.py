# tracker/pipeline/jobs.py
"""المهام: جلب من Apify ← حفظ ← تصنيف ← مؤشرات ← ملخص.

- analyze_job: التحليل على بيانات محفوظة (من ملف أو من جلب).
- run_fetch_job: الجلب بنقرة واحدة لهاشتاج أو صفحة، مع منع التكرار اليومي.
"""
import hashlib
import json
import logging
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta, timezone

from tracker.analysis import metrics
from tracker.core import db
from tracker.core.models import Job
from tracker.pipeline.cost import estimate_job_usd
from tracker.sources import apify_facebook as fb
from tracker.sources import apify_x as xs
from tracker.sources import youtube as yt
from tracker.sources.base import FetchError
from tracker.sources.normalize import normalize_items

log = logging.getLogger(__name__)

SUMMARY_KIND = {"hashtag": "event", "page": "page"}


def _pending(rows):
    return [r for r in rows if not r.get("label_id")]


def comments_to_classify(posts, comments, top_n=None, per_post=200):
    """التعليقات المباشرة فقط، لأكثر البوستات تفاعلاً، بحد أقصى لكل بوست."""
    by_post = defaultdict(list)
    for c in comments:
        if c.get("is_direct"):
            by_post[c["post_id"]].append(c)
    ranked = sorted((p for p in posts if p["post_id"] in by_post),
                    key=metrics.engagement, reverse=True)
    if top_n:
        ranked = ranked[:top_n]
    out = []
    for p in ranked:
        out.extend(by_post[p["post_id"]][:per_post])
    return out


def analyze_job(conn, job_id, classifier, summarizer, top_n=None, per_post=200,
                progress=None):
    """progress(stage, done, total) اختياري لعرض التقدّم في الواجهة."""
    job = db.get_job(conn, job_id)
    try:
        posts = db.posts_with_labels(conn, job_id)
        todo = _pending(posts)
        if todo:
            res = classifier.classify(
                [(r["id"], r["text"]) for r in todo], "post",
                progress=progress and (lambda d, t: progress("posts", d, t)))
            db.save_classifications(conn, "post", [(c.item_id, c) for c in res])
            posts = db.posts_with_labels(conn, job_id)

        comments = db.comments_with_labels(conn, job_id)
        todo = _pending(comments_to_classify(posts, comments, top_n, per_post))
        if todo:
            res = classifier.classify(
                [(r["id"], r["text"]) for r in todo], "comment",
                progress=progress and (lambda d, t: progress("comments", d, t)))
            db.save_classifications(conn, "comment", [(c.item_id, c) for c in res])
            comments = db.comments_with_labels(conn, job_id)

        if progress:
            progress("summary", 0, 1)
        stats = metrics.compute(posts, comments)
        if not job["params"].get("title"):  # عنوان تلقائي: أبرز وسم، أو اسم الصفحة
            if job["type"] == "hashtag" and stats["top_hashtags"]:
                auto = stats["top_hashtags"][0]["tag"]
            else:
                auto = posts[0].get("author_name") if posts else ""
            if auto:
                db.update_job_params(conn, job_id, {**job["params"], "title": auto})
        kind = SUMMARY_KIND.get(job["type"], "event")
        text, model = summarizer.summarize(kind, stats, posts)
        db.save_summary(conn, job_id, kind, text, stats, model)
        db.set_job_status(conn, job_id, "done")
        return stats
    except Exception as exc:
        log.exception("analysis failed for job %s", job_id)
        db.set_job_status(conn, job_id, "failed", str(exc)[:500])
        raise


# ------------------------------------------------------------------ الجلب بنقرة واحدة

MSG_EMPTY = "لم يُرجِع المصدر أي منشور. يُرجى التحقق من الهاشتاج أو الرابط أو الفترة."
MSG_EMPTY_X = (MSG_EMPTY + " ملاحظة: الخطة المجانية لـ Apify تجلب نحو 10 تغريدات فقط "
               "في كل تشغيل، وقد يُرفض التشغيل إن نفد الرصيد.")
MSG_BAD_URL = "الرابط غير معروف. يُرجى وضع رابط صفحة فيسبوك أو حساب X (أو ‎@اسم_الحساب)."
MSG_EMPTY_POSTS = ("لم تُرجِع روابط المنشورات أي تعليق. يُرجى فتح المنشور والضغط على تاريخه، "
                   "ثم نسخ الرابط من شريط العنوان، والتأكد من أن المنشور عام وفيه تعليقات.")
MSG_NO_TOPIC_POSTS = "لا توجد في هذه الصفحة منشورات عن الموضوع في الفترة المختارة."
MSG_NO_HASHTAG = "يُرجى كتابة الهاشتاج."
MSG_DATES = "تاريخ البداية بعد تاريخ النهاية."
MSG_TOO_COSTLY = ("الكلفة التقديرية ({usd:.2f} دولار) أعلى من الحد المسموح لكل تشغيل "
                  "({cap} دولار). "
                  "يُرجى تقليل العدد أو إلغاء تحليل التعليقات.")


@dataclass
class FetchSpec:
    """ما يطلبه المستخدم من الواجهة."""
    type: str                       # hashtag | page
    platform: str = "x"             # x | facebook
    query: str = ""                 # الهاشتاج، أو الرابط، أو اسم الحساب
    keywords: str = ""
    date_from: object = None
    date_to: object = None
    count: int = 50
    with_comments: bool = True
    top_n: int = None               # عدد المنشورات التي تُجلب تعليقاتها (None = من الإعدادات)
    per_post: int = None            # عدد التعليقات لكل منشور (None = من الإعدادات)
    title: str = ""
    extra: dict = field(default_factory=dict)

    def signature(self):
        key = {k: (v.isoformat() if isinstance(v, date) else v)
               for k, v in asdict(self).items() if k not in ("title", "extra")}
        raw = json.dumps(key, ensure_ascii=False, sort_keys=True)
        return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]

    def params(self):
        out = {k: (v.isoformat() if isinstance(v, date) else v)
               for k, v in asdict(self).items() if k != "extra"}
        # صفحة فيسبوك بلا عنوان: يُترك فارغاً ليُوضع اسم الصفحة تلقائياً بعد الجلب
        default = "" if self.platform == "facebook" and self.type == "page" else self.query
        out["title"] = self.title or default
        out["signature"] = self.signature()
        return out


def page_spec(url, count=20, with_comments=True, title="", top_n=None, per_post=None):
    """يكتشف المنصة من الرابط."""
    url = (url or "").strip()
    if fb.is_facebook_url(url):
        return FetchSpec("page", "facebook", fb.clean_url(url), count=count,
                         with_comments=with_comments, top_n=top_n, per_post=per_post,
                         title=title)
    handle = xs.handle_from_url(url)
    if handle:
        return FetchSpec("page", "x", handle, count=count, with_comments=with_comments,
                         top_n=top_n, per_post=per_post, title=title or "@" + handle)
    raise FetchError(MSG_BAD_URL)


def hashtag_spec(hashtag, keywords="", date_from=None, date_to=None, count=50,
                 with_comments=True, title="", top_n=None, per_post=None):
    tag = xs.normalize_hashtag(hashtag)
    if not tag:
        raise FetchError(MSG_NO_HASHTAG)
    if date_from and date_to and date_from > date_to:
        raise FetchError(MSG_DATES)
    return FetchSpec("hashtag", "x", tag, keywords=keywords, date_from=date_from,
                     date_to=date_to, count=count, with_comments=with_comments,
                     top_n=top_n, per_post=per_post,
                     title=title or tag)


def comment_limits(spec, settings):
    """(عدد المنشورات، عدد التعليقات لكل منشور): اختيار المستخدم، وإلا من ‎.env‎."""
    return (spec.top_n or settings.top_posts_for_comments,
            spec.per_post or settings.max_comments_per_post)


def estimate(spec, settings):
    top_n, per_post = comment_limits(spec, settings)
    return estimate_job_usd(spec.platform, spec.count, spec.with_comments, top_n, per_post)


def find_cached_job(conn, signature, today=None):
    """مهمة جلب مكتملة اليوم (UTC) بنفس المدخلات، أو None."""
    today = (today or datetime.now(timezone.utc).date()).isoformat()
    for job in db.list_jobs(conn):
        if job["source"] != "apify" or job["status"] != "done":
            continue
        if not str(job["created_at"]).startswith(today):
            continue
        if json.loads(job.get("params_json") or "{}").get("signature") == signature:
            return job["id"]
    return None


def matches(text, phrases):
    """النص يحوي إحدى العبارات (كل كلمات العبارة موجودة، دون مراعاة الترتيب)."""
    t = " ".join((text or "").split())
    return any(all(w in t for w in ph.split()) for ph in phrases if ph.strip())


def in_period(created_at, date_from, date_to):
    day = (created_at or "")[:10]
    if not day:
        return True
    return ((not date_from or day >= date_from.isoformat())
            and (not date_to or day <= date_to.isoformat()))


def _fetch_posts(spec, runner):
    if spec.platform == "facebook":
        run_input = fb.posts_input(spec.query, spec.count)
        if spec.date_from:
            run_input["onlyPostsNewerThan"] = spec.date_from.isoformat()
        if spec.date_to:
            run_input["onlyPostsOlderThan"] = (spec.date_to + timedelta(days=1)).isoformat()
        return runner.run(fb.POSTS_ACTOR, run_input, spec.count)
    if spec.extra.get("search"):  # بحث بكلمات (آراء الجمهور)، لا هاشتاج
        run_input = xs.search_input(spec.query, spec.date_from, spec.date_to, spec.count)
    elif spec.type == "hashtag":
        run_input = xs.hashtag_input(spec.query, spec.keywords, spec.date_from, spec.date_to,
                                     spec.count)
    else:
        run_input = xs.account_input(spec.query, spec.count)
    return runner.run(xs.SEARCH_ACTOR, run_input, run_input["maxItems"])


def _fetch_comments(spec, runner, top_posts, per_post):
    if spec.platform == "facebook":
        urls = [p.url for p in top_posts if p.url]
        if not urls:
            return []
        return runner.run(fb.COMMENTS_ACTOR, fb.comments_input(urls, per_post),
                          per_post * len(urls))
    ids = [p.post_id for p in top_posts]
    run_input = xs.replies_input(ids, per_post)
    return runner.run(xs.REPLIES_ACTOR, run_input, run_input["maxItems"])


def run_fetch_job(conn, settings, spec, runner, classifier, summarizer, refresh=False,
                  progress=None):
    """يرجع (job_id, من_الذاكرة؟). يرفع FetchError برسالة عربية عند الفشل.

    classifier = None: جلب وحفظ فقط بلا تصنيف الضرر (تبقى المهمة «بانتظار البدء»،
    ويمكن إكمال تحليلها لاحقاً من «النتائج السابقة»).
    """
    est = estimate(spec, settings)
    if est["total"] > settings.max_usd_per_job:
        raise FetchError(MSG_TOO_COSTLY.format(usd=est["total"], cap=settings.max_usd_per_job))
    if not refresh:
        cached = find_cached_job(conn, spec.signature())
        if cached:
            return cached, True

    params = {**spec.params(), "est_cost_usd": est["total"]}
    job = Job(type=spec.type, platform=spec.platform, params=params, source="apify",
              status="running", est_cost_usd=est["total"])
    job_id = db.create_job(conn, job)
    say = progress or (lambda *a: None)
    top_n, per_post = comment_limits(spec, settings)
    try:
        if spec.extra.get("post_urls"):  # روابط منشورات فيسبوك محددة: التعليقات مباشرة
            say("fetch_comments", 0, 1)
            urls = spec.extra.get("post_urls") or []
            comment_items = runner.run(fb.COMMENTS_ACTOR, fb.comments_input(urls, per_post),
                                       per_post * len(urls)) or []
            full = normalize_items(fb.posts_from_comments(comment_items) + comment_items,
                                   settings.author_hash_salt)
            if not full.comments:
                raise FetchError(MSG_EMPTY_POSTS)
            db.save_posts(conn, job_id, full.posts)
            db.save_comments(conn, job_id, full.comments)
            params["apify_usage_usd"] = round(getattr(runner, "last_usage_usd", 0) or 0, 4)
            params["fetched_posts"] = len(full.posts)
            db.update_job_params(conn, job_id, params)
            db.set_job_status(conn, job_id, "pending")
            return job_id, False
        say("fetch_posts", 0, 1)
        items = _fetch_posts(spec, runner)
        norm = normalize_items(items, settings.author_hash_salt)
        posts = sorted(norm.posts, key=lambda p: p.created_at or "", reverse=True)
        if spec.extra.get("phrases"):  # صفحات ثابتة: منشورات الموضوع والفترة فقط
            posts = [p for p in posts if matches(p.text, spec.extra["phrases"])
                     and in_period(p.created_at, spec.date_from, spec.date_to)]
            if not posts:
                raise FetchError(MSG_NO_TOPIC_POSTS)
        if spec.type == "page" and spec.platform == "x":
            posts = posts[:spec.count]  # طلبنا 50 على الأقل، ونعرض العدد المختار
        if not posts:
            raise FetchError(MSG_EMPTY_X if spec.platform == "x" else MSG_EMPTY)

        comment_items = []
        if spec.with_comments:
            top = sorted((p for p in posts if p.replies_count), key=lambda p: p.engagement,
                         reverse=True)[:top_n]
            if top:
                say("fetch_comments", 0, 1)
                try:
                    comment_items = _fetch_comments(spec, runner, top, per_post)
                except FetchError as exc:  # التعليقات إضافة: نكمل بدونها ونسجّل السبب
                    params["comments_error"] = str(exc)
        keep = {p.post_id for p in posts}
        raw_posts = [p.raw for p in posts]
        full = normalize_items(raw_posts + comment_items, settings.author_hash_salt)
        db.save_posts(conn, job_id, [p for p in full.posts if p.post_id in keep])
        db.save_comments(conn, job_id, [c for c in full.comments if c.post_id in keep])
        params["apify_usage_usd"] = round(getattr(runner, "last_usage_usd", 0) or 0, 4)
        params["fetched_posts"] = len(posts)
        db.update_job_params(conn, job_id, params)
    except FetchError as exc:
        db.set_job_status(conn, job_id, "failed", str(exc))
        raise
    except Exception as exc:
        log.exception("fetch failed for job %s", job_id)
        db.set_job_status(conn, job_id, "failed", str(exc)[:500])
        raise FetchError("تعذّر إكمال الجلب، يُرجى المحاولة لاحقاً أو استخدام رفع الملف.") \
            from exc

    if classifier is None:
        db.set_job_status(conn, job_id, "pending")
        return job_id, False
    analyze_job(conn, job_id, classifier, summarizer,
                top_n=top_n, per_post=per_post, progress=progress)
    return job_id, False


# ------------------------------------------------------------------ يوتيوب (مجاني)


def run_youtube_job(conn, settings, spec, client, refresh=False, progress=None):
    """بحث يوتيوب بالكلمات والفترة ← الفيديوهات الأكثر تعليقاً ← تعليقاتها. بلا تصنيف ضرر.

    spec.extra: {"phrases": [...], "per_video": n}، وspec.count = عدد الفيديوهات.
    يرجع (job_id, من_الذاكرة؟).
    """
    if not refresh:
        cached = find_cached_job(conn, spec.signature())
        if cached:
            return cached, True
    params = {**spec.params(), "est_cost_usd": 0}
    job_id = db.create_job(conn, Job(type="hashtag", platform="youtube", params=params,
                                     source="apify", status="running"))
    try:
        posts, comments, info = yt.collect(
            client, spec.extra.get("phrases") or [spec.query], spec.date_from, spec.date_to,
            spec.count, spec.extra.get("per_video") or 50, settings.author_hash_salt,
            progress=progress)
        db.save_posts(conn, job_id, posts)
        db.save_comments(conn, job_id, comments)
        params.update(fetched_posts=len(posts), youtube=info)
        db.update_job_params(conn, job_id, params)
    except FetchError as exc:
        db.set_job_status(conn, job_id, "failed", str(exc))
        raise
    except Exception as exc:
        log.exception("youtube fetch failed for job %s", job_id)
        db.set_job_status(conn, job_id, "failed", str(exc)[:500])
        raise FetchError(yt.MSG_NET) from exc
    db.set_job_status(conn, job_id, "pending")
    return job_id, False
