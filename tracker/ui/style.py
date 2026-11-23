# tracker/ui/style.py
"""اتجاه RTL وخط عربي واضح وألوان الوسوم."""
from tracker.core import labels

# درجات لون واحد للوسوم الضارة الستة، ولونان محايدان للبقية
LABEL_COLORS = {
    "CALL_FOR_VIOLENCE": "#7f1d1d",
    "POLITICAL_VIOLENCE_INCITEMENT": "#991b1b",
    "SECTARIAN_RELIGIOUS_INCITEMENT": "#b91c1c",
    "HATE_SPEECH_GROUP": "#c2410c",
    "WAR_CRIMES_DENIAL_JUSTIFICATION": "#9f1239",
    "TOXIC_PERSONAL_ATTACK": "#b45309",
    "PROTECTED_POLITICAL_OPINION": "#1e40af",
    "NEUTRAL_OTHER": "#475569",
}
UNCERTAIN_COLOR = "#64748b"
FONT_URL = ("https://fonts.googleapis.com/css2?family=Noto+Kufi+Arabic:wght@400;600;700"
            "&display=swap")
FONT = "'Noto Kufi Arabic', 'Tajawal', 'Segoe UI', Tahoma, sans-serif"


def label_color(label_id):
    return LABEL_COLORS.get(label_id, UNCERTAIN_COLOR)


CSS = f"""
<style>
@import url('{FONT_URL}');
html, body, .stApp, [data-testid="stSidebar"], [data-testid="stMarkdownContainer"],
.stTextInput, .stSelectbox, .stMultiSelect, .stRadio, .stCheckbox, .stDateInput,
.stFileUploader, .stAlert, button, input, textarea, label {{
  direction: rtl; text-align: right; font-family: {FONT};
}}
[data-testid="stSidebar"] {{ border-left: 1px solid #e2e8f0; }}
/* في اتجاه RTL لا يخرج الشريط الجانبي المطويّ من الشاشة، فنخفيه صراحةً */
[data-testid="stSidebar"][data-collapsed="true"],
[data-testid="stSidebar"][aria-expanded="false"] {{
  display: none; }}
.js-plotly-plot, .js-plotly-plot * {{ direction: ltr; text-align: left; }}
[data-testid="stMetricValue"] {{ direction: rtl; }}
.tr-subtitle {{ color: #475569; margin-top: -0.6rem; font-size: 0.95rem; }}
.tr-summary {{ background: #f8fafc; border: 1px solid #e2e8f0; border-right: 5px solid #1e40af;
  border-radius: 10px; padding: 1rem 1.2rem; line-height: 2; font-size: 1.05rem; }}
.tr-disclaimer {{ color: #64748b; font-size: 0.8rem; margin-top: 0.4rem; }}
.tr-card {{ background: #ffffff; border: 1px solid #e2e8f0; border-radius: 10px;
  padding: 0.8rem 1rem; height: 100%; }}
.tr-card .k {{ color: #64748b; font-size: 0.85rem; }}
.tr-card .v {{ font-size: 1.6rem; font-weight: 700; color: #0f172a; }}
.tr-card .v.small {{ font-size: 1rem; line-height: 2.4rem; overflow-wrap: anywhere; }}
.tr-card .s {{ color: #64748b; font-size: 0.8rem; }}
.tr-post {{ border: 1px solid #e2e8f0; border-radius: 10px; padding: 0.9rem 1rem;
  margin-bottom: 0.3rem; background: #fff; }}
.tr-post.gap {{ border: 2px solid #ea580c; background: #fff7ed; }}
.tr-post .meta {{ color: #64748b; font-size: 0.8rem; margin-bottom: 0.4rem; }}
.tr-post .text {{ white-space: pre-wrap; line-height: 1.9; color: #0f172a; }}
.tr-post .eng {{ color: #475569; font-size: 0.8rem; margin-top: 0.4rem; }}
.tr-post .reason {{ color: #334155; font-size: 0.85rem; margin-top: 0.3rem; }}
.tr-badge {{ display: inline-block; color: #fff; border-radius: 999px; padding: 0.1rem 0.7rem;
  font-size: 0.8rem; margin-left: 0.3rem; }}
.tr-badge.outline {{ background: transparent !important; color: #475569;
  border: 1px dashed #94a3b8; }}
.tr-pill {{ display: inline-block; border-radius: 6px; padding: 0.05rem 0.5rem;
  font-size: 0.78rem; margin-left: 0.3rem; background: #f1f5f9; color: #334155; }}
.tr-pill.hot {{ background: #ffedd5; color: #9a3412; font-weight: 600; }}
.tr-comment {{ border-right: 3px solid #e2e8f0; padding: 0.3rem 0.7rem; margin: 0.35rem 0; }}
.tr-comment .text {{ white-space: pre-wrap; }}
.tr-gap-alert {{ background: #fff7ed; border: 1px solid #fdba74; border-radius: 8px;
  padding: 0.6rem 0.9rem; color: #9a3412; }}
</style>
"""


def harmful(label_id):
    return labels.is_harmful(label_id)
