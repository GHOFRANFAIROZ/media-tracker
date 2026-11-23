# tracker/ui/texts.py
"""كل نصوص الواجهة في مكان واحد: عربية فصحى، بصياغة محايدة جنسياً."""

APP_TITLE = "أداة تتبّع المحتوى وتحليله"
APP_SUBTITLE = "نموذج عرض — التصنيف الآلي إشارة للمراجعة البشرية، وليس حكماً"

NAV_LABEL = "القسم"
PAGE_HASHTAG = "تتبّع هاشتاج"
PAGE_PAGE = "تتبّع صفحة"
PAGE_UPLOAD = "رفع ملف"
PAGE_HISTORY = "النتائج السابقة"
PAGE_DEMO = "وضع العرض"
PAGES = [PAGE_UPLOAD, PAGE_HISTORY, PAGE_HASHTAG, PAGE_PAGE, PAGE_DEMO]

# --- رفع ملف
UPLOAD_HELP = ("يُرجى رفع ملف أو أكثر مصدّر من Apify بصيغة JSON أو CSV. يمكن رفع ملف "
               "المنشورات مع ملف التعليقات معاً.")
UPLOAD_FIELD = "الملفات"
JOB_TYPE = "نوع التحليل"
JOB_TYPE_HASHTAG = "هاشتاج أو حدث"
JOB_TYPE_PAGE = "صفحة أو حساب"
JOB_TITLE = "عنوان المهمة (اختياري)"
JOB_TITLE_HELP = "مثلاً اسم الهاشتاج أو الصفحة، ليظهر في النتائج السابقة."
TRY_SAMPLE = "استخدام الملف التجريبي (بيانات مصطنعة)"
EST_COST = ("الكلفة التقديرية للتحليل: نحو {usd:.2f} دولار ({posts} منشوراً و{comments} "
            "تعليقاً)")
START_ANALYSIS = "ابدأ التحليل"
NO_FILES = "يُرجى اختيار ملف أولاً."
NO_KEY = ("مفتاح Gemini غير موجود في ملف ‎.env‎. يُرجى إضافته ثم إعادة تشغيل الأداة. "
          "التفاصيل في docs/RUN.md.")
STAGE_IMPORT = "قراءة الملفات وحفظها…"
STAGE_POSTS = "تصنيف المنشورات: {done} من {total}"
STAGE_COMMENTS = "تصنيف التعليقات: {done} من {total}"
STAGE_SUMMARY = "حساب المؤشرات وكتابة الملخص…"
IMPORT_REPORT = ("قُرئ {items} عنصراً: {posts} منشوراً و{comments} تعليقاً. "
                 "عناصر غير معروفة: {skipped}. تعليقات بلا منشور مطابق: {orphans}.")
DONE = "اكتمل التحليل."
PLATFORM_NAMES = {"x": "X", "facebook": "فيسبوك"}
FAILED = "تعذّر إكمال التحليل: {err}"
READ_ERROR = "تعذّرت قراءة الملف: {err}"

# --- الجلب التلقائي
HASHTAG_HELP = ("يُكتب الهاشتاج، ثم تُحدَّد الفترة والعدد. تُجلب المنشورات من X وتُصنَّف، "
                "ويُكتب ملخص عام للنقاش.")
PAGE_HELP = ("يوضع رابط صفحة فيسبوك أو حساب X (أو ‎@اسم_الحساب). تُجلب آخر المنشورات "
             "وتُصنَّف، ويُكتب ملخص من ثلاثة أسطر: المحتوى، والاتجاه، والوضع.")
HASHTAG_FIELD = "الهاشتاج"
KEYWORDS_FIELD = "كلمات مفتاحية (اختياري)"
DATE_FROM = "التاريخ من"
DATE_TO = "التاريخ إلى"
COUNT_FIELD = "عدد المنشورات"
WITH_COMMENTS = "تحليل تعليقات أكثر المنشورات تفاعلاً ({n} منشورات)"
REFRESH = "جلب جديد (تجاهل نتيجة اليوم المحفوظة)"
PAGE_URL_FIELD = "رابط الصفحة أو الحساب"
DETECTED = "المنصة: {platform}"
START = "ابدأ"
EST_FETCH = ("الكلفة التقديرية: نحو {total:.2f} دولار (الجلب من Apify نحو {apify:.2f}، "
             "والتحليل نحو {gemini:.2f}). تقدير لأسوأ حالة، والفعلي غالباً أقل.")
CAP_NOTE = "الحد الأقصى لكل تشغيل: {cap} دولار (من ملف ‎.env‎)."
NO_APIFY = ("مفتاح Apify غير موجود في ملف ‎.env‎ (السطر APIFY_TOKEN)، لذلك الجلب التلقائي "
            "غير متاح. يمكن استخدام «رفع ملف».")
X_FREE_NOTE = ("ملاحظة: أداة X في Apify محدودة جداً في الخطة المجانية (نحو 10 تغريدات، "
               "وبدون تشغيل آلي)، وتحتاج غالباً اشتراكاً مدفوعاً.")
FB_HASHTAG_NOTE = "هاشتاج فيسبوك غير متاح في هذا العرض، ويرد في خطة المرحلة القادمة."
STAGE_FETCH_POSTS = "جلب المنشورات من المصدر… قد يستغرق ذلك بضع دقائق."
STAGE_FETCH_COMMENTS = "جلب تعليقات أكثر المنشورات تفاعلاً…"
CACHED = ("هذه نتيجة محفوظة لنفس الطلب من اليوم، فلم يُعَد الجلب ولم تُدفع كلفة جديدة. "
          "لجلب جديد يُرجى تفعيل خانة «جلب جديد».")
COMMENTS_FAILED = "تعذّر جلب التعليقات: {err} عُرضت المنشورات بدونها."
FETCH_DONE = "اكتمل الجلب والتحليل."

# --- وضع العرض
DEMO_HELP = ("وضع العرض يفتح نتيجة حقيقية محفوظة مسبقاً، دون إنترنت ودون أي كلفة، "
             "حتى لا يتعطل العرض إن تعذّر الاتصال بالمصادر.")
DEMO_MISSING = ("لا توجد نتيجة محفوظة لوضع العرض بعد. لإنشائها: يُشغَّل تتبّع حقيقي "
                "(هاشتاج أو صفحة أو رفع ملف)، ثم من «النتائج السابقة» يُضغط زر "
                "«حفظ هذه النتيجة لوضع العرض».")
DEMO_LOADED = "نتيجة محفوظة لوضع العرض — أصلها: {source}، بتاريخ {date}."
DEMO_OTHER = "تحميل ملف عرض آخر (اختياري)"
DEMO_SAVE = "حفظ هذه النتيجة لوضع العرض"
DEMO_SAVED = "حُفظت النتيجة لوضع العرض في: {path}"

# --- النتائج
HISTORY_EMPTY = "لا توجد نتائج محفوظة بعد."
HISTORY_PICK = "اختيار نتيجة"
JOB_LABEL = "#{id} — {title} — {type} — {created}"
STATUS = {"pending": "بانتظار البدء", "running": "قيد التحليل", "done": "مكتمل",
          "failed": "متعثّر"}
TYPE_AR = {"hashtag": "هاشتاج", "page": "صفحة"}
PLATFORM_AR = {"x": "X", "facebook": "فيسبوك"}
SOURCE_AR = {"apify": "جلب تلقائي", "file": "ملف مرفوع", "demo": "وضع العرض"}
NOT_ANALYZED = "لم يكتمل تحليل هذه المهمة."
REANALYZE = "إكمال التحليل"

SUMMARY_TITLE = "الملخص"
DISCLAIMER = "قراءة آلية — إشارات لا أحكام، وتحتاج مراجعة بشرية."
SUMMARY_TEMPLATE_NOTE = "(ملخص قالبي من الأرقام، لتعذّر الوصول إلى النموذج)"

CARD_POSTS = "عدد المنشورات"
CARD_HARMFUL = "نسبة المحتوى الضار"
CARD_IGNITION = "أعلى مؤشر اشتعال"
CARD_PERIOD = "الفترة"
CARD_TREND = "مسار الخطاب"
CARD_UNCERTAIN = "تصنيفات غير مؤكدة"
CARD_COMMENTS = "تعليقات مباشرة مصنّفة"
CARD_COMPLETENESS = "اكتمال التعليقات"
SAMPLE_N = "عينة {n}"
PERIOD_RANGE = "من {start} إلى {end}"
CARD_TAGS = "أبرز الوسوم"
NONE = "—"

CHART_LABELS = "توزيع التصنيفات"
CHART_TIMELINE_DAY = "المنشورات عبر الأيام مع نسبة الضار"
CHART_TIMELINE_HOUR = "المنشورات عبر الساعات مع نسبة الضار"
AXIS_COUNT = "عدد المنشورات"
AXIS_HARMFUL = "نسبة الضار"

GAP_ALERT = ("{n} منشور غير ضار بتعليقات مشتعلة (مؤشر الاشتعال ≥ 30%). "
             "هذه المنشورات مميّزة بإطار برتقالي في القائمة.")

POSTS_TITLE = "المنشورات"
FILTER_LABELS = "التصنيف"
ALL_LABELS = "كل التصنيفات"
SORT_BY = "الترتيب"
SORT_NEWEST = "الأحدث"
SORT_ENGAGED = "الأكثر تفاعلاً"
SORT_IGNITION = "الأعلى اشتعالاً"
SORTS = [SORT_ENGAGED, SORT_NEWEST, SORT_IGNITION]
ONLY_GAPS = "منشورات الفجوة فقط"
SHOWING = "عرض {shown} من {total}"
SHOW_COUNT = "عدد المنشورات المعروضة"
SHOW_ALL = "الكل ({n})"

OPEN_ORIGINAL = "فتح المنشور الأصلي"
LIKES = "إعجاب"
REPOSTS = "إعادة نشر/مشاركة"
REPLIES = "تعليق"
VIEWS = "مشاهدة"
UNCERTAIN = "تصنيف غير مؤكد"
UNCLASSIFIED = "لم يُصنَّف"
IGNITION_BADGE = "مؤشر الاشتعال {pct} (عينة {n})"
SMALL_SAMPLE = "عينة صغيرة"
GAP_BADGE = "فجوة: منشور غير ضار وتعليقات مشتعلة"
COMMENTS_EXPANDER = "عرض التعليقات المصنّفة ({n})"
COMMENTS_NOTE = ("تُعرض التعليقات المباشرة فقط، بدون أي معلومة عن هوية أصحابها، "
                 "والمصنّفة ضارة أولاً.")
COMPLETENESS = "جُلب {fetched} من {total} تعليقاً تعرضه المنصة"

EXPORT = "تصدير النتائج (CSV)"
CSV_COLS = {"post_id": "معرّف المنشور", "platform": "المنصة", "created_at": "التاريخ",
            "author_handle": "الحساب", "author_name": "الاسم", "text": "النص",
            "url": "الرابط", "likes": "إعجابات", "reposts": "إعادة نشر/مشاركات",
            "replies_count": "تعليقات", "engagement": "التفاعل", "label_ar": "التصنيف",
            "harmful": "ضار؟", "reason_ar": "سبب التصنيف", "confidence": "الثقة",
            "ignition": "مؤشر الاشتعال", "ignition_n": "عينة التعليقات"}
YES, NO = "نعم", "لا"
