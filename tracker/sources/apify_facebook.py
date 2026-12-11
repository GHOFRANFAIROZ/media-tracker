# tracker/sources/apify_facebook.py
"""فيسبوك: منشورات صفحة، وتعليقات منشورات محددة.

⚠️ أسماء حقول المدخلات متوقعة من توثيق الأدوات، وتُراجَع على الحساب الحقيقي.
هاشتاج فيسبوك خارج العرض: أداته غير موثوقة وقت البحث.
"""
import re

POSTS_ACTOR = "apify/facebook-posts-scraper"
COMMENTS_ACTOR = "apify/facebook-comments-scraper"

_FB_RE = re.compile(r"^(?:https?://)?(?:www\.|m\.|web\.|mbasic\.)?(?:facebook|fb)\.com/\S+",
                    re.IGNORECASE)


def is_facebook_url(url):
    return bool(_FB_RE.match((url or "").strip()))


_POST_RE = re.compile(r"/(posts|videos|reel|photo|permalink\.php|story\.php|watch|share/[prv])\b|"
                      r"story_fbid=|pfbid", re.IGNORECASE)


def is_post_url(url):
    """رابط منشور بعينه (لا صفحة): /posts/ و/share/p/ و/reel/ و/permalink.php…"""
    return is_facebook_url(url) and bool(_POST_RE.search(url))


def post_link(url):
    """رابط منشور كما هو، بلا مقاطع التتبّع، مع إبقاء معاملات permalink.php اللازمة."""
    url = (url or "").strip().split("#")[0]
    if "permalink.php" not in url and "story.php" not in url:
        url = url.split("?")[0]
    url = url.rstrip("/")
    return url if url.lower().startswith("http") else "https://" + url


def posts_from_comments(comment_items):
    """منشورات تُبنى من التعليقات نفسها (رابط المنشور ونصه)، لروابط منشورات محددة.

    كل منشور يُربط بتعليقاته بنفس المعرّف أو الرابط الذي يحمله التعليق.
    """
    out, seen = [], set()
    for item in comment_items:
        if not isinstance(item, dict):
            continue
        url = item.get("facebookUrl") or item.get("postUrl") or item.get("inputUrl")
        pid = item.get("postId") or item.get("facebookId")
        key = pid or url
        if not key or key in seen:
            continue
        seen.add(key)
        post = {"facebookUrl": url or "", "text": item.get("postTitle") or "",
                "likes": 0, "shares": 0,
                "comments": sum(1 for c in comment_items if isinstance(c, dict) and (
                    (c.get("postId") or c.get("facebookId")) == pid if pid else
                    (c.get("facebookUrl") or c.get("postUrl") or c.get("inputUrl")) == url))}
        if pid:
            post["postId"] = pid
        out.append(post)
    return out


def clean_url(url):
    """رابط بلا إضافات المتصفح (مثل ?locale=ar_AR) حتى يتطابق نفس الطلب في نفس اليوم."""
    url = (url or "").strip().split("?")[0].split("#")[0].rstrip("/")
    return url if url.lower().startswith("http") else "https://" + url


def posts_input(page_url, count=20):
    return {"startUrls": [{"url": clean_url(page_url)}], "resultsLimit": count}


def comments_input(post_urls, per_post=200):
    return {"startUrls": [{"url": u} for u in post_urls if u], "resultsLimit": per_post,
            "includeNestedComments": False, "viewOption": "RANKED_UNFILTERED"}
