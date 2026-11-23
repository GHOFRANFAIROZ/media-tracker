# tracker/sources/normalize.py
"""تحويل مخرجات أدوات Apify إلى Post و Comment.

الكود دفاعي: كل حقل قد يكون ناقصاً أو باسم مختلف، ونجرّب أكثر من اسم.
أسماء الحقول هنا متوقعة، وتُراجَع على العينات الحقيقية (docs/FIELDS.md).
"""
import hashlib
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone

from tracker.core.models import Comment, Post, hash_author

# ---------------------------------------------------------------- أدوات عامة


def pick(item, *paths, default=None):
    """أول قيمة غير فارغة من عدة مسارات، مثل pick(d, "author.userName", "user.name")."""
    for path in paths:
        cur = item
        for part in path.split("."):
            if isinstance(cur, dict) and part in cur:
                cur = cur[part]
            else:
                cur = None
                break
        if cur not in (None, "", [], {}):
            return cur
    return default


_SUFFIX = {"k": 1_000, "m": 1_000_000, "b": 1_000_000_000}


def to_int(value):
    """يحوّل 1234 و"1,234" و"1.2K" إلى عدد صحيح. أي قيمة غير مفهومة ← 0."""
    if value is None or isinstance(value, bool):
        return 0
    if isinstance(value, (int, float)):
        return int(value)
    if isinstance(value, (list, tuple)):
        return len(value)
    if isinstance(value, dict):
        return to_int(pick(value, "count", "total", "value"))
    text = str(value).strip().lower().replace(",", "").replace("٬", "")
    mult = 1
    if text and text[-1] in _SUFFIX:
        mult, text = _SUFFIX[text[-1]], text[:-1]
    try:
        return int(float(text) * mult)
    except ValueError:
        return 0


_DATE_FORMATS = (
    "%a %b %d %H:%M:%S %z %Y",      # صيغة X: Tue Nov 18 10:00:00 +0000 2026
    "%Y-%m-%dT%H:%M:%S.%f%z",
    "%Y-%m-%dT%H:%M:%S%z",
    "%Y-%m-%d %H:%M:%S%z",
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%d",
)


def to_iso(value):
    """يحوّل أي تاريخ معروف إلى ISO بتوقيت UTC، أو None."""
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        ts = float(value)
        if ts > 1e12:  # ملّي ثانية
            ts /= 1000
        try:
            return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat(timespec="seconds")
        except (OverflowError, OSError, ValueError):
            return None
    text = str(value).strip()
    if text.isdigit():
        return to_iso(int(text))
    text = text.replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        dt = None
        for fmt in _DATE_FORMATS:
            try:
                dt = datetime.strptime(text, fmt)
                break
            except ValueError:
                continue
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def _text(value):
    return str(value).strip() if value not in (None, "") else ""


def _sid(value):
    """معرّف كنص، بدون «.0» إن جاء رقماً عشرياً من CSV."""
    if value in (None, ""):
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return str(value).strip()


def norm_url(url):
    """رابط موحّد للمقارنة بين بوستات فيسبوك وتعليقاتها."""
    url = _text(url).lower().split("?")[0].rstrip("/")
    return re.sub(r"^https?://(www\.|m\.|web\.)?", "", url)


# ---------------------------------------------------------------- كشف النوع

KIND_X = "x_tweet"
KIND_FB_POST = "fb_post"
KIND_FB_COMMENT = "fb_comment"


def detect_kind(item):
    if not isinstance(item, dict) or item.get("noResults") or (
            item.get("error") and len(item) <= 3):
        return None
    keys = set(item)
    if keys & {"threadingDepth", "commentUrl", "commentId"} or (
            "profileName" in keys and keys & {"postTitle", "facebookUrl"}):
        return KIND_FB_COMMENT
    if keys & {"pageName", "postId", "topReactionsCount", "facebookId"} or (
            "facebookUrl" in keys and keys & {"likes", "shares", "comments"}):
        return KIND_FB_POST
    if keys & {"retweetCount", "likeCount", "twitterUrl", "conversationId", "fullText",
               "favorite_count", "retweet_count"}:
        return KIND_X
    url = _text(item.get("url")).lower()
    if "x.com/" in url or "twitter.com/" in url:
        return KIND_X
    if "facebook.com/" in url:
        return KIND_FB_POST
    return None


# ---------------------------------------------------------------- X


def _x_id(item):
    return _sid(pick(item, "id", "id_str", "tweetId", "rest_id"))


def _x_conversation(item):
    return _sid(pick(item, "conversationId", "conversation_id", "conversation_id_str"))


def _x_parent(item):
    return _sid(pick(item, "inReplyToId", "inReplyToStatusId", "in_reply_to_status_id_str",
                     "in_reply_to_status_id"))


def _x_is_reply(item):
    conv, tid = _x_conversation(item), _x_id(item)
    return bool(item.get("isReply")) or bool(_x_parent(item)) or bool(conv and conv != tid)


def x_post(item):
    tid = _x_id(item)
    handle = _text(pick(item, "author.userName", "author.screen_name", "user.screen_name",
                        "username", "screen_name"))
    url = _text(pick(item, "url", "twitterUrl"))
    if not url and handle and tid:
        url = f"https://x.com/{handle}/status/{tid}"
    return Post(
        platform="x", post_id=tid, url=url,
        text=_text(pick(item, "fullText", "full_text", "text")),
        author_name=_text(pick(item, "author.name", "user.name", "name")),
        author_handle=handle,
        created_at=to_iso(pick(item, "createdAt", "created_at", "date", "timestamp")),
        likes=to_int(pick(item, "likeCount", "favorite_count", "likes")),
        reposts=to_int(pick(item, "retweetCount", "retweet_count", "reposts")),
        replies_count=to_int(pick(item, "replyCount", "reply_count", "replies")),
        views=to_int(pick(item, "viewCount", "views", "view_count")) or None,
        raw=item,
    )


def x_comment(item, root_id, salt):
    author = pick(item, "author.id", "author.userName", "user.id_str", "username")
    parent = _x_parent(item)
    return Comment(
        platform="x", comment_id=_x_id(item), post_id=root_id,
        text=_text(pick(item, "fullText", "full_text", "text")),
        created_at=to_iso(pick(item, "createdAt", "created_at", "date")),
        likes=to_int(pick(item, "likeCount", "favorite_count", "likes")),
        author_hash=hash_author(author, salt),
        is_direct=(not parent) or parent == root_id,
        raw=_strip_author(item),
    )


# ---------------------------------------------------------------- فيسبوك


def fb_post(item):
    url = _text(pick(item, "url", "postUrl", "link", "facebookUrl", "topLevelUrl"))
    pid = _sid(pick(item, "postId", "post_id", "id", "facebookId"))
    if not pid and url:
        pid = "u_" + hashlib.sha1(norm_url(url).encode()).hexdigest()[:16]
    return Post(
        platform="facebook", post_id=pid, url=url,
        text=_text(pick(item, "text", "message", "postText", "content")),
        author_name=_text(pick(item, "pageName", "user.name", "author.name", "authorName")),
        author_handle=_text(pick(item, "user.id", "pageId", "pageUrl", "facebookUrl")),
        created_at=to_iso(pick(item, "time", "timestamp", "date", "creation_time",
                               "publishedAt")),
        likes=to_int(pick(item, "likes", "reactionsCount", "reactions", "topReactionsCount",
                          "likesCount")),
        reposts=to_int(pick(item, "shares", "sharesCount", "shareCount")),
        replies_count=to_int(pick(item, "comments", "commentsCount", "commentCount")),
        views=to_int(pick(item, "viewsCount", "videoViewCount", "views")) or None,
        raw=item,
    )


def fb_comment_parent_ref(item):
    """إلى أي بوست يعود التعليق: معرّف إن وُجد، وإلا الرابط."""
    return (_sid(pick(item, "postId", "post_id", "facebookId")),
            norm_url(pick(item, "facebookUrl", "postUrl", "inputUrl", "url", default="")))


def fb_comment(item, post_id, salt):
    depth = item.get("threadingDepth")
    if depth is not None:
        direct = to_int(depth) == 0
    else:
        direct = not pick(item, "replyToCommentId", "parentCommentId", "parentId",
                          "replyTo")
    author = pick(item, "profileId", "profileUrl", "profileName", "author.id",
                  "author.name")
    cid = _sid(pick(item, "id", "commentId", "cid", "commentUrl"))
    return Comment(
        platform="facebook", comment_id=cid, post_id=post_id,
        text=_text(pick(item, "text", "commentText", "message")),
        created_at=to_iso(pick(item, "date", "createdTime", "created_time", "timestamp")),
        likes=to_int(pick(item, "likesCount", "reactionsCount", "likes")),
        author_hash=hash_author(author, salt), is_direct=direct,
        raw=_strip_author(item),
    )


_AUTHOR_KEYS = {"profileName", "profileId", "profileUrl", "profilePicture", "author", "user",
                "userName", "username", "name"}


def _strip_author(item):
    """لا نخزّن أي معلومة عن هوية المعلّق، حتى داخل raw_json."""
    return {k: v for k, v in item.items() if k not in _AUTHOR_KEYS}


# ---------------------------------------------------------------- الدفعة كاملة


@dataclass
class Normalized:
    posts: list = field(default_factory=list)
    comments: list = field(default_factory=list)
    skipped: int = 0
    orphan_comments: int = 0

    @property
    def platform(self):
        plats = [p.platform for p in self.posts] or [c.platform for c in self.comments]
        return max(set(plats), key=plats.count) if plats else None


def normalize_items(items, salt=""):
    """يحوّل قائمة عناصر خام (من ملف أو أكثر) إلى بوستات وتعليقات.

    - ردّ على X يُعدّ تعليقاً فقط إن كانت تغريدته الأصلية ضمن البيانات،
      وإلا فهو بوست مستقل (مثلاً ردّ يحمل الهاشتاج نفسه).
    - تعليق فيسبوك يُربط ببوسته بالمعرّف أو بالرابط.
    """
    out = Normalized()
    x_items, fb_posts, fb_comments = [], [], []
    for item in items:
        kind = detect_kind(item)
        if kind == KIND_X:
            x_items.append(item)
        elif kind == KIND_FB_POST:
            fb_posts.append(item)
        elif kind == KIND_FB_COMMENT:
            fb_comments.append(item)
        else:
            out.skipped += 1

    # X: البوستات أولاً، ثم الردود على بوستات موجودة
    roots = {_x_id(i) for i in x_items if _x_id(i) and not _x_is_reply(i)}
    seen_posts = set()
    for item in x_items:
        tid = _x_id(item)
        if not tid:
            out.skipped += 1
            continue
        root = _x_conversation(item) or _x_parent(item)
        if _x_is_reply(item) and root in roots:
            out.comments.append(x_comment(item, root, salt))
        elif tid not in seen_posts:
            seen_posts.add(tid)
            out.posts.append(x_post(item))

    # فيسبوك
    by_id, by_url = {}, {}
    for item in fb_posts:
        post = fb_post(item)
        if not post.post_id or post.post_id in by_id:
            out.skipped += not post.post_id
            continue
        by_id[post.post_id] = post
        if post.url:
            by_url[norm_url(post.url)] = post.post_id
        out.posts.append(post)
    for item in fb_comments:
        ref_id, ref_url = fb_comment_parent_ref(item)
        post_id = ref_id if ref_id in by_id else by_url.get(ref_url)
        if not post_id:
            out.orphan_comments += 1
            continue
        comment = fb_comment(item, post_id, salt)
        if not comment.comment_id:
            out.skipped += 1
            continue
        out.comments.append(comment)
    return out
