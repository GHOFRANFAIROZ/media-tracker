# tracker/sources/base.py
"""الواجهة المشتركة لمصادر البيانات، ورسائل الأخطاء العربية."""
from typing import Protocol


class FetchError(Exception):
    """فشل الجلب. نص الاستثناء رسالة عربية جاهزة للواجهة."""


class ActorRunner(Protocol):
    """أي شيء يشغّل أداة Apify ويرجع عناصرها. الاختبارات تمرّر نسخة مزيّفة."""

    def run(self, actor_id: str, run_input: dict, max_items: int) -> list:
        ...
