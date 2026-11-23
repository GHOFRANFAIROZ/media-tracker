# tests/test_normalize.py
"""اختبارات التحويل والاستيراد على عينات مصطنعة بشكل مخرجات Apify المتوقع.

تُضاف اختبارات على العينات الحقيقية عند وصولها إلى tests/fixtures/.
"""
import json

import pytest

from tracker.core import db
from tracker.sources.file_import import ImportError_, import_files, read_items
from tracker.sources.normalize import (
    KIND_FB_COMMENT, KIND_FB_POST, KIND_X, detect_kind, normalize_items, to_int, to_iso,
)

TWEET = {
    "type": "tweet", "id": "100", "url": "https://x.com/acc1/status/100",
    "text": "نص التغريدة #وسم", "retweetCount": 3, "replyCount": 4, "likeCount": 10,
    "quoteCount": 1, "viewCount": 500, "createdAt": "Tue Nov 18 10:00:00 +0000 2026",
    "isReply": False, "conversationId": "100",
    "author": {"userName": "acc1", "name": "حساب أول", "id": "u1"},
}


def reply(rid, parent="100", conv="100", user="u9"):
    return {"type": "tweet", "id": rid, "text": "رد", "likeCount": 1, "isReply": True,
            "inReplyToId": parent, "conversationId": conv,
            "createdAt": "2026-11-18T11:00:00Z", "author": {"userName": user, "id": user}}


FB_POST = {"postId": "p1", "url": "https://www.facebook.com/page/posts/p1",
           "text": "منشور الصفحة", "time": "2026-11-20T09:00:00.000Z", "likes": "1.2K",
           "shares": 5, "comments": 40, "pageName": "صفحة"}
FB_COMMENT = {"id": "c1", "facebookUrl": "https://m.facebook.com/page/posts/p1/?x=1",
              "text": "تعليق", "date": "2026-11-20T10:00:00.000Z", "likesCount": 2,
              "profileName": "اسم شخص", "profileId": "pp1", "threadingDepth": 0}


def test_helpers():
    assert to_int("1,234") == 1234 and to_int("1.2K") == 1200 and to_int(None) == 0
    assert to_int([1, 2]) == 2 and to_int("abc") == 0
    assert to_iso("Tue Nov 18 10:00:00 +0000 2026") == "2026-11-18T10:00:00+00:00"
    assert to_iso(1763460000) == to_iso("1763460000")
    assert to_iso("غير تاريخ") is None


def test_detect_kind():
    assert detect_kind(TWEET) == KIND_X
    assert detect_kind(FB_POST) == KIND_FB_POST
    assert detect_kind(FB_COMMENT) == KIND_FB_COMMENT
    assert detect_kind({"noResults": True}) is None


def test_x_posts_and_direct_replies():
    nested = reply("102", parent="101")
    norm = normalize_items([TWEET, reply("101"), nested, reply("200", "999", "999")], "s")
    ids = {p.post_id for p in norm.posts}
    assert ids == {"100", "200"}  # ردّ بلا أصل في البيانات = بوست مستقل
    post = next(p for p in norm.posts if p.post_id == "100")
    assert post.engagement == 10 + 3 + 4 and post.author_handle == "acc1"
    assert post.created_at == "2026-11-18T10:00:00+00:00"
    direct = {c.comment_id: c.is_direct for c in norm.comments}
    assert direct == {"101": True, "102": False}
    assert all(c.post_id == "100" for c in norm.comments)


def test_comment_author_never_stored():
    norm = normalize_items([FB_POST, FB_COMMENT], "salt")
    c = norm.comments[0]
    assert c.post_id == "p1" and c.is_direct and c.author_hash
    dumped = json.dumps(c.raw, ensure_ascii=False)
    assert "اسم شخص" not in dumped and "pp1" not in dumped


def test_fb_nested_and_orphan():
    nested = dict(FB_COMMENT, id="c2", threadingDepth=1)
    orphan = dict(FB_COMMENT, id="c3", facebookUrl="https://facebook.com/other/9")
    norm = normalize_items([FB_POST, FB_COMMENT, nested, orphan], "s")
    assert [c.is_direct for c in norm.comments] == [True, False]
    assert norm.orphan_comments == 1
    assert norm.posts[0].likes == 1200 and norm.platform == "facebook"


def test_read_csv_unflattens():
    csv_text = "id,text,likeCount,author/userName,createdAt\n7,نص,5,acc,2026-11-18\n"
    items = read_items("export.csv", csv_text.encode("utf-8-sig"))
    assert items[0]["author"]["userName"] == "acc"
    norm = normalize_items(items)
    assert norm.posts[0].post_id == "7" and norm.posts[0].likes == 5


def test_read_json_variants():
    assert len(read_items("a.json", json.dumps([TWEET]))) == 1
    assert len(read_items("a.json", json.dumps({"items": [TWEET]}))) == 1
    assert len(read_items("a.jsonl", json.dumps(TWEET) + "\n" + json.dumps(TWEET))) == 2
    with pytest.raises(ImportError_):
        read_items("a.json", "{not json")


def test_import_files_creates_job():
    conn = db.connect(":memory:")
    files = [("posts.json", json.dumps([TWEET])),
             ("replies.json", json.dumps([reply("101"), reply("102", parent="101")]))]
    job_id, report = import_files(conn, files, "hashtag", salt="s", params={"query": "#وسم"})
    assert report["posts"] == 1 and report["comments"] == 2
    assert db.get_job(conn, job_id)["params"]["query"] == "#وسم"
    with pytest.raises(ImportError_):
        import_files(conn, [("x.json", "[]")], "hashtag")


def test_sample_file_imports():
    from pathlib import Path
    path = Path(__file__).resolve().parents[1] / "sample_data" / "sample_x_hashtag.json"
    conn = db.connect(":memory:")
    _, report = import_files(conn, [(path.name, path.read_bytes())], "hashtag")
    assert report["posts"] == 24 and report["comments"] == 47  # لا تكرار في المعرّفات
