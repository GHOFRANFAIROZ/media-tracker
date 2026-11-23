# خطوات التشغيل

> النسخة الكاملة تُراجَع في الخطوة 6. هذه الخطوات تكفي للتشغيل الآن.

## تجهيز الجهاز (مرة واحدة)
1. تثبيت Python 3.11 أو أحدث، و VS Code، و Git.
2. تنزيل المشروع من GitHub داخل VS Code: صفحة Welcome ← **Clone Git Repository**.
3. في نافذة الأوامر داخل مجلد المشروع:
   ```
   python -m venv .venv
   .venv\Scripts\activate        (ويندوز)
   source .venv/bin/activate     (ماك/لينكس)
   pip install -r requirements.txt
   copy .env.example .env        (ويندوز)   أو   cp .env.example .env
   ```
   إن رفض ويندوز تفعيل البيئة، يُنفَّذ قبله الأمر:
   `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass`
4. في ملف `.env`:
   - `GEMINI_API_KEY`: من aistudio.google.com/apikey، في مشروع مربوط بحساب دفع (Paid tier).
   - `AUTHOR_HASH_SALT`: كلمة عشوائية طويلة، ولا تُغيَّر بعد ذلك.
   - `APIFY_TOKEN`: لاحقاً، للجلب التلقائي.

   لا يُلصق أي مفتاح في محادثة أو لقطة شاشة. ملف `.env` لا يُرفع إلى GitHub.

## كل مرة
```
.venv\Scripts\activate
git pull
pip install -r requirements.txt
python -m streamlit run tracker/app.py
```
تُفتح لوحة العرض في المتصفح تلقائياً، على العنوان http://localhost:8501.
للإيقاف: **Ctrl + C** في نافذة الأوامر.

## تجربة اللوحة على الملف التجريبي
1. من القائمة الجانبية: **رفع ملف**.
2. تفعيل خانة **«استخدام الملف التجريبي (بيانات مصطنعة)»**.
3. نوع التحليل: **هاشتاج أو حدث**. العنوان: أي اسم.
4. **ابدأ التحليل**. يظهر شريط التقدّم، ثم صفحة النتيجة كاملة.
5. النتائج تُحفظ، وتظهر لاحقاً في **النتائج السابقة**.

## تجربة التصنيف وحده (اختياري)
```
python -m tracker.analysis.classifier
```

## عند ظهور رسائل خطأ
- `503 UNAVAILABLE`: ضغط مؤقت على النموذج من جهة Google. الأداة تنتظر وتعيد المحاولة تلقائياً. إن استمر، يُرجى إعادة التشغيل بعد دقائق، والتأكد من أن مشروع Gemini على الخطة المدفوعة.
- `429` أو `quota`: الحصة أو الدفع غير مفعّل على مشروع Gemini.
- إذا فشلت كل المحاولات، تظهر المنشورات بعلامة «تصنيف غير مؤكد»، ويُكتب ملخص قالبي من الأرقام. لا يُخترع أي تصنيف.

## للمطوّرين
```
python -m pytest -q
python -m flake8 .
```
