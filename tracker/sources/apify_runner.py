# tracker/sources/apify_runner.py
"""تشغيل أدوات Apify عبر apify-client، مع سقف كلفة ورسائل أخطاء عربية.

يدعم الإصدارات 1.x إلى 3.x من المكتبة: نمرّر فقط الوسائط التي يقبلها call().
"""
import inspect
import logging
from datetime import timedelta
from decimal import Decimal

from tracker.sources.base import FetchError

log = logging.getLogger(__name__)

RUN_TIMEOUT_SECS = 900  # 15 دقيقة كحد أقصى لكل تشغيل

MSG_NO_TOKEN = "مفتاح Apify غير موجود في ملف ‎.env‎ (السطر APIFY_TOKEN)."
MSG_BAD_TOKEN = "مفتاح Apify غير صحيح. يُرجى نسخه من جديد إلى ملف ‎.env‎."
MSG_PLAN = ("تعذّر تشغيل أداة الجلب بسبب حدود حساب Apify (الخطة المجانية أو نفاد الرصيد). "
            "يُرجى التحقق من الرصيد، أو استخدام رفع الملف.")
MSG_GENERIC = "تعذّر الوصول إلى المصدر، يُرجى المحاولة لاحقاً أو استخدام رفع الملف."
_PLAN_HINTS = ("paid", "free plan", "subscription", "upgrade", "insufficient", "credit",
               "limit", "payment", "rent", "trial")


def _get(obj, *names):
    """يقرأ حقلاً من كائن (الإصدار 3) أو من dict (الإصدارات الأقدم)."""
    for name in names:
        if isinstance(obj, dict) and name in obj:
            return obj[name]
        if hasattr(obj, name):
            return getattr(obj, name)
    return None


def friendly_error(exc):
    """يحوّل خطأ المكتبة إلى رسالة عربية."""
    name = type(exc).__name__
    text = str(exc).lower()
    if name == "UnauthorizedError" or "401" in text or "token" in text and "invalid" in text:
        return MSG_BAD_TOKEN
    if name in ("ForbiddenError", "RateLimitError") or any(h in text for h in _PLAN_HINTS):
        return MSG_PLAN
    return MSG_GENERIC


class ApifyRunner:
    def __init__(self, token, max_usd=None, client=None):
        if not token and client is None:
            raise FetchError(MSG_NO_TOKEN)
        if client is None:
            from apify_client import ApifyClient
            client = ApifyClient(token)
        self.client = client
        self.max_usd = max_usd
        self.last_usage_usd = 0.0

    def _call_kwargs(self, call, run_input, max_items):
        params = inspect.signature(call).parameters
        kw = {"run_input": run_input}
        if "max_items" in params:
            kw["max_items"] = max_items
        if self.max_usd and "max_total_charge_usd" in params:
            kw["max_total_charge_usd"] = Decimal(str(self.max_usd))
        if "run_timeout" in params:
            kw["run_timeout"] = timedelta(seconds=RUN_TIMEOUT_SECS)
        elif "timeout_secs" in params:
            kw["timeout_secs"] = RUN_TIMEOUT_SECS
        if "logger" in params:
            kw["logger"] = None
        return kw

    def run(self, actor_id, run_input, max_items):
        actor = self.client.actor(actor_id)
        try:
            run = actor.call(**self._call_kwargs(actor.call, run_input, max_items))
        except Exception as exc:  # أي خطأ من المكتبة أو الشبكة
            log.warning("apify call failed for %s: %s", actor_id, str(exc)[:300])
            raise FetchError(friendly_error(exc)) from exc
        if run is None:
            raise FetchError(MSG_GENERIC)
        self.last_usage_usd += float(_get(run, "usage_total_usd", "usageTotalUsd") or 0)
        dataset_id = _get(run, "default_dataset_id", "defaultDatasetId")
        status = str(_get(run, "status") or "")
        items = []
        if dataset_id:
            try:
                items = list(self.client.dataset(dataset_id).iterate_items(limit=max_items))
            except Exception as exc:
                raise FetchError(friendly_error(exc)) from exc
        if not items and "SUCCEEDED" not in status.upper():
            msg = str(_get(run, "status_message", "statusMessage") or "")
            log.warning("apify run %s ended %s: %s", actor_id, status, msg[:300])
            raise FetchError(MSG_PLAN if any(h in msg.lower() for h in _PLAN_HINTS)
                             else MSG_GENERIC)
        return [i for i in items if isinstance(i, dict)]
