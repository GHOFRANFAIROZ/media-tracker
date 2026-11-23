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


def clean_url(url):
    url = (url or "").strip()
    return url if url.lower().startswith("http") else "https://" + url


def posts_input(page_url, count=20):
    return {"startUrls": [{"url": clean_url(page_url)}], "resultsLimit": count}


def comments_input(post_urls, per_post=200):
    return {"startUrls": [{"url": u} for u in post_urls if u], "resultsLimit": per_post,
            "includeNestedComments": False, "viewOption": "RANKED_UNFILTERED"}
