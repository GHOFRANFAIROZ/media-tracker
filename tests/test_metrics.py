# tests/test_metrics.py
"""اختبارات المؤشرات بأرقام معروفة مسبقاً."""
from tracker.analysis import metrics as m


def post(pid, label, day, conf=0.9, likes=0, reposts=0, replies=0, text=""):
    return {"id": int(pid), "post_id": pid, "label_id": label, "confidence": conf,
            "created_at": f"2026-11-{day:02d}T10:00:00+00:00", "likes": likes,
            "reposts": reposts, "replies_count": replies, "text": text}


def comment(pid, label, direct=True, conf=0.9):
    return {"post_id": pid, "label_id": label, "confidence": conf, "is_direct": direct}


H, N, P = "HATE_SPEECH_GROUP", "NEUTRAL_OTHER", "PROTECTED_POLITICAL_OPINION"


def test_harmful_ratio_excludes_uncertain():
    rows = [post("1", H, 1), post("2", N, 1), post("3", P, 1), post("4", N, 1, conf=0)]
    assert m.harmful_ratio(rows) == round(1 / 3, 4)
    dist = {d["label_id"]: d for d in m.label_distribution(rows)}
    assert dist[N]["count"] == 1 and dist[H]["pct"] == round(1 / 3, 4)
    assert len(dist) == 8


def test_period_and_daily_timeline():
    rows = [post("1", H, 1), post("2", N, 1), post("3", N, 4), post("4", H, 5)]
    assert m.period(rows)["days"] == 5
    tl = m.timeline(rows)
    assert tl["granularity"] == "day"
    assert [p["count"] for p in tl["points"]] == [2, 1, 1]
    assert tl["points"][0]["harmful_pct"] == 0.5


def test_hourly_when_short_period():
    rows = [post("1", N, 1), post("2", N, 2)]
    assert m.timeline(rows)["granularity"] == "hour"


def test_trend_directions():
    calm = [post(str(i), N, 1 + i // 3) for i in range(6)]
    hot = [post(str(10 + i), H, 4 + i // 3) for i in range(6)]
    assert m.trend(calm + hot)["direction"] == m.TREND_UP
    assert m.trend(hot[:3] + calm)["direction"] == m.TREND_NA
    assert m.trend(calm + calm)["direction"] == m.TREND_STABLE


def test_top_engaged_and_hashtags():
    rows = [post("1", N, 1, likes=5), post("2", N, 1, likes=1, reposts=10, replies=3),
            post("3", N, 1, text="#وسم و #وسم #آخر")]
    top = m.top_engaged(rows, 2)
    assert [t["post_id"] for t in top] == ["2", "1"] and top[0]["engagement"] == 14
    tags = {t["tag"]: t["count"] for t in m.top_hashtags(rows)}
    assert tags == {"#وسم": 1, "#آخر": 1}  # يُعدّ الوسم مرة واحدة لكل بوست


def test_ignition_gap_and_small_sample():
    posts = [post("1", N, 1, replies=20), post("2", H, 1, replies=4)]
    comments = ([comment("1", H)] * 3 + [comment("1", N)] * 7 + [comment("1", H, direct=False)]
                + [comment("1", H, conf=0)] + [comment("2", H)] * 4)
    ign = m.ignition(posts, comments)
    assert ign["1"]["n"] == 10 and ign["1"]["index"] == 0.3
    assert ign["1"]["fetched"] == 11 and ign["1"]["completeness"] == 0.55
    assert ign["1"]["small_sample"] and ign["1"]["gap"]
    assert ign["2"]["index"] == 1.0 and not ign["2"]["gap"]  # البوست نفسه ضار ← ليست فجوة


def test_compute_bundle():
    posts = [post("1", N, 1, likes=9, replies=10), post("2", H, 2)]
    res = m.compute(posts, [comment("1", H), comment("1", N)])
    assert res["n_posts"] == 2 and res["harmful_pct"] == 0.5
    assert res["top_ignition"]["post_id"] == "1" and res["gap_posts"] == ["1"]
    assert res["comments"]["completeness"] == 0.2
    empty = m.compute([], [])
    assert empty["top_ignition"] is None and empty["harmful_pct"] == 0.0
