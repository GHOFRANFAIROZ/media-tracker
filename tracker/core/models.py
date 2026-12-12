# tracker/core/models.py
"""نماذج البيانات: Job و Post و Comment و Classification."""
import hashlib
from dataclasses import dataclass, field
from typing import Optional


def hash_author(raw_author, salt):
    """معرّف مُجزّأ للمعلّق لعدّ التكرار فقط. لا يُخزَّن الاسم أبداً."""
    if not raw_author:
        return None
    return hashlib.sha256((salt + "|" + str(raw_author)).encode("utf-8")).hexdigest()


@dataclass
class Job:
    type: str                 # hashtag | page
    platform: str             # x | facebook | youtube
    params: dict = field(default_factory=dict)
    source: str = "apify"     # apify | file | demo
    status: str = "pending"   # pending | running | done | failed
    est_cost_usd: float = 0.0
    error: Optional[str] = None
    id: Optional[int] = None
    created_at: Optional[str] = None


@dataclass
class Post:
    platform: str
    post_id: str
    text: str = ""
    url: str = ""
    author_name: str = ""
    author_handle: str = ""
    created_at: Optional[str] = None
    likes: int = 0
    reposts: int = 0
    replies_count: int = 0
    views: Optional[int] = None
    raw: dict = field(default_factory=dict)

    @property
    def engagement(self):
        return (self.likes or 0) + (self.reposts or 0) + (self.replies_count or 0)


@dataclass
class Comment:
    platform: str
    comment_id: str
    post_id: str
    text: str = ""
    created_at: Optional[str] = None
    likes: int = 0
    author_hash: Optional[str] = None
    is_direct: bool = True
    raw: dict = field(default_factory=dict)


@dataclass
class Classification:
    item_type: str            # post | comment
    item_id: str
    label_id: str
    reason_ar: str = ""
    confidence: float = 0.0
    model: str = ""
    uncertain: bool = False
