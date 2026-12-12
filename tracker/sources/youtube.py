# tracker/sources/youtube.py
"""يوتيوب: بحث آلي عن فيديوهات بالكلمات والفترة، ثم جمع تعليقاتها (YouTube Data API v3).

- مجاني بمفتاح Google (حصة يومية 10,000 وحدة: البحث 100 وحدة، وصفحة التعليقات وحدة واحدة).
- لا يُخزَّن اسم أي معلّق: معرّف قناته يُجزّأ فقط لعدّ التكرار.
- اسم القناة الناشرة للفيديو يُحفظ، لأنه مصدر إعلامي عام (مثل اسم صفحة فيسبوك).
"""
import json
import logging
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, time, timedelta, timezone

from tracker.core.models import Comment, Post, hash_author
from tracker.sources.base import FetchError

log = logging.getLogger(__name__)

API = "https://www.googleapis.com/youtube/v3/"
MAX_PHRASES = 6
SEARCH_PAGES = 2                 # لكل عبارة: حتى 100 فيديو (صفحتان × 50)

MSG_NO_KEY = ("مفتاح يوتيوب غير موجود. يُرجى إضافة سطر YOUTUBE_API_KEY= في ملف .env "
              "(الخطوات في docs/OPINION.md).")
MSG_FORBIDDEN = ("رفض يوتيوب الطلب. يُرجى التأكد من تفعيل YouTube Data API v3 في مشروع "
                 "Google نفسه، ومن نسخ المفتاح كاملاً.")
MSG_QUOTA = "انتهت الحصة اليومية المجانية ليوتيوب. يُرجى المحاولة غداً."
MSG_NET = "تعذّر الاتصال بيوتيوب. يُرجى التحقق من الإنترنت والمحاولة مرة أخرى."
MSG_NO_VIDEOS = "لم يُعثر على فيديوهات بهذه الكلمات في الفترة المختارة."


def _http_get(url):
    with urllib.request.urlopen(url, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _rfc3339(day, end=False):
    if not day:
        return None
    moment = datetime.combine(day, time.min, tzinfo=timezone.utc)
    if end:
        moment += timedelta(days=1)
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def phrases_of(words):
    return [p.strip() for p in (words or "").replace("،", ",").split(",") if p.strip()]


class YouTubeClient:
    def __init__(self, api_key, http_get=None):
        if not api_key:
            raise FetchError(MSG_NO_KEY)
        self.key = api_key
        self.http_get = http_get or _http_get
        self.units = 0          # وحدات الحصة المستهلكة تقريباً

    def _call(self, endpoint, cost, **params):
        params = {k: v for k, v in params.items() if v not in (None, "")}
        params["key"] = self.key
        url = API + endpoint + "?" + urllib.parse.urlencode(params)
        self.units += cost
        try:
            return self.http_get(url)
        except urllib.error.HTTPError as exc:
            body = ""
            try:
                body = exc.read().decode("utf-8", "ignore")
            except Exception:  # الجسم اختياري
                pass
            if "commentsDisabled" in body or (exc.code == 404 and endpoint == "commentThreads"):
                return {"items": [], "disabled": True}
            if "quota" in body.lower():
                raise FetchError(MSG_QUOTA) from exc
            if exc.code in (400, 401, 403):
                raise FetchError(MSG_FORBIDDEN) from exc
            raise FetchError(MSG_NET) from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            log.warning("youtube %s failed: %s", endpoint, exc)
            raise FetchError(MSG_NET) from exc

    def search(self, phrases, date_from=None, date_to=None):
        """معرّفات الفيديوهات لكل العبارات، بلا تكرار، بترتيب الصلة."""
        ids = []
        for phrase in phrases[:MAX_PHRASES]:
            token = None
            for _ in range(SEARCH_PAGES):
                data = self._call("search", 100, part="id", q=phrase, type="video",
                                  maxResults=50, order="relevance", relevanceLanguage="ar",
                                  publishedAfter=_rfc3339(date_from),
                                  publishedBefore=_rfc3339(date_to, end=True),
                                  pageToken=token)
                for it in data.get("items", []):
                    vid = (it.get("id") or {}).get("videoId")
                    if vid and vid not in ids:
                        ids.append(vid)
                token = data.get("nextPageToken")
                if not token:
                    break
        return ids

    def videos(self, ids):
        out = []
        for start in range(0, len(ids), 50):
            data = self._call("videos", 1, part="snippet,statistics",
                              id=",".join(ids[start:start + 50]))
            out.extend(data.get("items", []))
        return out

    def comments(self, video_id, limit):
        out, token = [], None
        while len(out) < limit:
            data = self._call("commentThreads", 1, part="snippet", videoId=video_id,
                              maxResults=min(100, limit - len(out)), order="relevance",
                              textFormat="plainText", pageToken=token)
            out.extend(data.get("items", []))
            token = data.get("nextPageToken")
            if not token or data.get("disabled"):
                break
        return out[:limit]


def _int(v):
    try:
        return int(v or 0)
    except (TypeError, ValueError):
        return 0


def to_post(video):
    sn, stats = video.get("snippet") or {}, video.get("statistics") or {}
    vid = video.get("id", "")
    text = (sn.get("title") or "").strip()
    desc = (sn.get("description") or "").strip()
    if desc:
        text += "\n" + desc[:500]
    return Post(platform="youtube", post_id=vid, url=f"https://www.youtube.com/watch?v={vid}",
                text=text, author_name=sn.get("channelTitle") or "",
                author_handle=sn.get("channelId") or "", created_at=sn.get("publishedAt"),
                likes=_int(stats.get("likeCount")), replies_count=_int(stats.get("commentCount")),
                views=_int(stats.get("viewCount")) or None,
                raw={"title": sn.get("title"), "channelTitle": sn.get("channelTitle")})


def to_comment(thread, video_id, salt):
    top = ((thread.get("snippet") or {}).get("topLevelComment") or {})
    sn = top.get("snippet") or {}
    author = (sn.get("authorChannelId") or {}).get("value") or sn.get("authorDisplayName")
    return Comment(platform="youtube", comment_id=top.get("id") or thread.get("id", ""),
                   post_id=video_id, text=sn.get("textOriginal") or sn.get("textDisplay") or "",
                   created_at=sn.get("publishedAt"), likes=_int(sn.get("likeCount")),
                   author_hash=hash_author(author, salt), is_direct=True,
                   raw={"totalReplyCount": (thread.get("snippet") or {}).get("totalReplyCount")})


def collect(client, phrases, date_from, date_to, max_videos, per_video, salt, progress=None):
    """يرجع (posts, comments, info). الفيديوهات الأكثر تعليقاً أولاً."""
    say = progress or (lambda *a: None)
    say("fetch_posts", 0, 1)
    ids = client.search(phrases, date_from, date_to)
    if not ids:
        raise FetchError(MSG_NO_VIDEOS)
    vids = [v for v in client.videos(ids)
            if _int((v.get("statistics") or {}).get("commentCount")) > 0]
    vids.sort(key=lambda v: _int((v.get("statistics") or {}).get("commentCount")), reverse=True)
    vids = vids[:max_videos]
    if not vids:
        raise FetchError(MSG_NO_VIDEOS)
    posts, comments = [to_post(v) for v in vids], []
    for n, post in enumerate(posts):
        say("fetch_comments", n, len(posts))
        comments.extend(to_comment(t, post.post_id, salt)
                        for t in client.comments(post.post_id, per_video))
    info = {"found_videos": len(ids), "videos": len(posts), "comments": len(comments),
            "quota_units": client.units}
    return posts, comments, info
