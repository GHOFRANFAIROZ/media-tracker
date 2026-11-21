# tracker/core/labels.py
"""الوسوم الثمانية (نفس منهجية التصنيف) وأسماؤها العربية والمجموعة الضارة."""

LABELS_AR = {
    "CALL_FOR_VIOLENCE": "دعوة إلى العنف",
    "SECTARIAN_RELIGIOUS_INCITEMENT": "تحريض طائفي أو ديني",
    "HATE_SPEECH_GROUP": "خطاب كراهية ضد جماعة",
    "POLITICAL_VIOLENCE_INCITEMENT": "تحريض على العنف السياسي",
    "WAR_CRIMES_DENIAL_JUSTIFICATION": "إنكار جرائم الحرب أو تبريرها",
    "TOXIC_PERSONAL_ATTACK": "هجوم شخصي مسيء",
    "PROTECTED_POLITICAL_OPINION": "رأي سياسي محمي",
    "NEUTRAL_OTHER": "محايد أو غير ذلك",
}

ALLOWED_LABELS = tuple(LABELS_AR)
HARMFUL_LABELS = frozenset(ALLOWED_LABELS[:6])
FALLBACK_LABEL = "NEUTRAL_OTHER"


def is_valid(label_id):
    return label_id in LABELS_AR


def is_harmful(label_id):
    return label_id in HARMFUL_LABELS


def label_ar(label_id):
    return LABELS_AR.get(label_id, LABELS_AR[FALLBACK_LABEL])
