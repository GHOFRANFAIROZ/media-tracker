"""«موضوع جديد»: يُكتب الموضوع، فتُجلب المنشورات وتعليقاتها، ثم تُقرأ الآراء، بزر واحد.

- يوتيوب (مجاني، آلي بالكامل): بحث بالكلمات والفترة، ثم تعليقات الفيديوهات الأكثر تعليقاً.
- فيسبوك: قائمة صفحات ثابتة تُكتب مرة واحدة، فتُختار منها آلياً منشورات الموضوع والفترة؛
  أو روابط منشورات محددة. (أدوات Apify لا تعطي بحثاً موثوقاً بكلمة عامة على فيسبوك.)
- X: بحث بكلمات حرة (يحتاج اشتراك Apify لعدد كبير).

الجلب يعيد استخدام مسار المهمة الأولى نفسه (سقف الكلفة، وحذف هوية المعلّقين، والتخزين)،
لكن بلا تصنيف الضرر، لأن السؤال هنا هو الرأي لا الضرر.
"""
from dataclasses import dataclass, field

from tracker.opinion import pipeline
from tracker.pipeline import jobs
from tracker.pipeline.cost import estimate_apify_usd
from tracker.sources import apify_facebook as fb
from tracker.sources import apify_x as xs
from tracker.sources import youtube as yt
from tracker.sources.base import FetchError

PLATFORM_NAMES = {"youtube": "يوتيوب", "facebook": "فيسبوك", "x": "X"}
MAX_FB_PAGES = 10
FB_POSTS_PER_PAGE = 20          # آخر منشورات الصفحة (بلا كلمات)
FB_POSTS_FILTERED = 40          # مع كلمات وفترة: يُجلب أكثر ثم يُصفّى
YT_VIDEOS = 40
YT_PER_VIDEO = 50
MAX_FB_POST_LINKS = 20

MSG_EVENT = "يُرجى كتابة اسم الحدث."
MSG_WORDS = "يُرجى كتابة كلمات البحث (مثلاً: انقطاع المياه، شح المياه)."
MSG_PLATFORMS = "يُرجى اختيار منصة واحدة على الأقل."
MSG_PAGES = "يُرجى وضع رابط صفحة أو منشور فيسبوك واحد على الأقل (رابط في كل سطر)."
MSG_BAD_PAGE = "هذا الرابط ليس رابط فيسبوك: {url}"
MSG_DATES = "تاريخ البداية بعد تاريخ النهاية."
MSG_ALL_FAILED = "تعذّر الجلب من كل المصادر: {err}"


@dataclass
class TopicSpec:
    event: str
    platform: str = "x"            # x | facebook | youtube (منصة واحدة، للتوافق)
    platforms: list = None         # عدة منصات معاً؛ إن لم تُحدَّد تُستخدم platform
    words: str = ""                # كلمات البحث على X، مفصولة بفاصلة
    pages: list = field(default_factory=list)   # روابط صفحات أو منشورات فيسبوك
    country: str = ""
    region: str = ""
    group: str = ""
    require_place: bool = False    # X: اشتراط ذكر البلد أو المنطقة في النص
    date_from: object = None
    date_to: object = None
    count: int = 50
    with_comments: bool = True
    top_n: int = None
    per_post: int = None
    yt_videos: int = YT_VIDEOS
    yt_per_video: int = YT_PER_VIDEO

    def platform_list(self):
        return list(dict.fromkeys(self.platforms or [self.platform]))

    def phrases(self):
        return [p.strip() for p in self.words.replace("،", ",").split(",") if p.strip()]

    def scope(self):
        return {"country": self.country.strip(), "region": self.region.strip(),
                "group": self.group.strip(), "keywords": self.words.strip(),
                "platform": "، ".join(self.platform_list())}

    def x_query(self):
        place = [x.strip() for x in (self.country, self.region) if x.strip()]
        return xs.search_query(self.words, place if self.require_place else ())


def parse_pages(text):
    return [ln.strip() for ln in (text or "").replace("،", "\n").splitlines() if ln.strip()]


def _facebook_specs(spec):
    if not spec.pages:
        raise FetchError(MSG_PAGES)
    for url in spec.pages:
        if not fb.is_facebook_url(url):
            raise FetchError(MSG_BAD_PAGE.format(url=url))
    links = list(dict.fromkeys(fb.post_link(u) for u in spec.pages
                               if fb.is_post_url(u)))[:MAX_FB_POST_LINKS]
    pages = [u for u in spec.pages if not fb.is_post_url(u)][:MAX_FB_PAGES]
    phrases = spec.phrases()
    out = []
    if links:  # منشورات محددة: مهمة واحدة تجلب تعليقاتها مباشرة
        out.append(jobs.FetchSpec("page", "facebook", " ".join(links), count=len(links),
                                  with_comments=True, top_n=len(links),
                                  per_post=spec.per_post, title=spec.event.strip(),
                                  extra={"post_urls": links}))
    for url in pages:
        extra = {"phrases": phrases} if phrases else {}
        out.append(jobs.FetchSpec("page", "facebook", fb.clean_url(url),
                                  date_from=spec.date_from if phrases else None,
                                  date_to=spec.date_to if phrases else None,
                                  count=FB_POSTS_FILTERED if phrases else FB_POSTS_PER_PAGE,
                                  with_comments=spec.with_comments, top_n=spec.top_n,
                                  per_post=spec.per_post, title="", extra=extra))
    return out


def fetch_specs(spec):
    """مواصفات الجلب لكل مصدر. يرفع FetchError برسالة عربية إن كانت المدخلات ناقصة."""
    if not spec.event.strip():
        raise FetchError(MSG_EVENT)
    if spec.date_from and spec.date_to and spec.date_from > spec.date_to:
        raise FetchError(MSG_DATES)
    platforms = spec.platform_list()
    if not platforms:
        raise FetchError(MSG_PLATFORMS)
    needs_words = {"x", "youtube"} & set(platforms)
    if needs_words and not spec.phrases():
        raise FetchError(MSG_WORDS)
    out = []
    if "youtube" in platforms:
        phrases = spec.phrases()
        out.append(jobs.FetchSpec("hashtag", "youtube", " | ".join(phrases),
                                  date_from=spec.date_from, date_to=spec.date_to,
                                  count=spec.yt_videos, with_comments=True,
                                  per_post=spec.yt_per_video, title=spec.event.strip(),
                                  extra={"phrases": phrases, "per_video": spec.yt_per_video}))
    if "facebook" in platforms:
        out.extend(_facebook_specs(spec))
    if "x" in platforms:
        out.append(jobs.FetchSpec("hashtag", "x", spec.x_query(), date_from=spec.date_from,
                                  date_to=spec.date_to, count=spec.count,
                                  with_comments=spec.with_comments, top_n=spec.top_n,
                                  per_post=spec.per_post, title=spec.event.strip(),
                                  extra={"search": True}))
    return out


def estimate(spec, settings):
    """{"apify", "gemini", "total", "n_items"}: تقدير لأسوأ حالة، والفعلي غالباً أقل."""
    specs = fetch_specs(spec)
    apify, n_items = 0.0, 0
    for s in specs:
        if s.platform == "youtube":  # مجاني بمفتاح Google
            n_items += s.count * (s.per_post or YT_PER_VIDEO)
            continue
        top_n, per_post = jobs.comment_limits(s, settings)
        apify += estimate_apify_usd(s.platform, s.count, s.with_comments, top_n, per_post)
        n_items += s.count + (top_n * per_post if s.with_comments else 0)
    n_items = min(n_items, settings.opinion_max_items)
    gemini = pipeline.estimate_usd(n_items)
    return {"apify": round(apify, 3), "gemini": gemini, "total": round(apify + gemini, 3),
            "n_items": n_items}


def run_topic(conn, settings, spec, runner, engine, refresh=False, progress=None,
              yt_client=None):
    """جلب ← قراءة الآراء. يرجع (رقم التقرير، أرقام مهام الجلب، أخطاء المصادر)."""
    est = estimate(spec, settings)
    if est["total"] > settings.max_usd_per_job:
        raise FetchError(jobs.MSG_TOO_COSTLY.format(usd=est["total"],
                                                    cap=settings.max_usd_per_job))
    job_ids, errors = [], []
    for s in fetch_specs(spec):
        try:
            if s.platform == "youtube":
                client = yt_client or yt.YouTubeClient(settings.youtube_api_key)
                job_id, _ = jobs.run_youtube_job(conn, settings, s, client, refresh=refresh,
                                                 progress=progress)
            else:
                job_id, _ = jobs.run_fetch_job(conn, settings, s, runner, None, None,
                                               refresh=refresh, progress=progress)
            job_ids.append(job_id)
        except FetchError as exc:  # صفحة واحدة متعثّرة لا توقف الباقي
            errors.append(f"{PLATFORM_NAMES.get(s.platform, s.platform)}: {exc}")
    if not job_ids:
        raise FetchError(MSG_ALL_FAILED.format(err=" ".join(errors)))
    report_id = pipeline.run_opinion(conn, job_ids, spec.event, engine, progress=progress,
                                     scope=spec.scope(), max_items=settings.opinion_max_items)
    return report_id, job_ids, errors
