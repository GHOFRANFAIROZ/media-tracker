# tracker/core/config.py
"""قراءة الإعدادات والحدود من ملف .env (المصدر الوحيد للإعدادات)."""
import os
from dataclasses import dataclass
from pathlib import Path

try:
    from dotenv import load_dotenv
except ImportError:  # المكتبة اختيارية في الاختبارات
    load_dotenv = None

ROOT = Path(__file__).resolve().parents[2]


def _int(env, name, default):
    try:
        return int(env.get(name, "") or default)
    except ValueError:
        return default


def _float(env, name, default):
    try:
        return float(env.get(name, "") or default)
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    apify_token: str = ""
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.8-flash"
    gemini_fallback_model: str = "gemini-3.5-flash-lite"
    max_posts_per_job: int = 500
    max_comments_per_post: int = 200
    top_posts_for_comments: int = 5
    max_usd_per_job: float = 3.0
    author_hash_salt: str = ""
    youtube_api_key: str = ""
    opinion_max_items: int = 2000      # سقف النصوص في تحليل الآراء الواحد
    gemini_min_interval: float = 0.0   # ثوانٍ بين طلبات Gemini (للمستوى المجاني: 4–6)
    db_path: str = str(ROOT / "data" / "tracker.db")

    @classmethod
    def from_env(cls, env=None):
        if env is None:
            if load_dotenv is not None:
                load_dotenv(ROOT / ".env")
            env = os.environ
        d = cls()
        return cls(
            apify_token=env.get("APIFY_TOKEN", ""),
            gemini_api_key=env.get("GEMINI_API_KEY", ""),
            gemini_model=env.get("GEMINI_MODEL") or d.gemini_model,
            gemini_fallback_model=env.get("GEMINI_FALLBACK_MODEL") or d.gemini_fallback_model,
            max_posts_per_job=_int(env, "MAX_POSTS_PER_JOB", d.max_posts_per_job),
            max_comments_per_post=_int(env, "MAX_COMMENTS_PER_POST", d.max_comments_per_post),
            top_posts_for_comments=_int(env, "TOP_POSTS_FOR_COMMENTS", d.top_posts_for_comments),
            max_usd_per_job=_float(env, "MAX_USD_PER_JOB", d.max_usd_per_job),
            author_hash_salt=env.get("AUTHOR_HASH_SALT", ""),
            youtube_api_key=env.get("YOUTUBE_API_KEY", ""),
            opinion_max_items=_int(env, "OPINION_MAX_ITEMS", d.opinion_max_items),
            gemini_min_interval=_float(env, "GEMINI_MIN_INTERVAL", d.gemini_min_interval),
            db_path=env.get("TRACKER_DB_PATH") or d.db_path,
        )
