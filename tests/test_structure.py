# tests/test_structure.py
"""اختبار بسيط: التأكد من أن الحزم قابلة للاستيراد."""
import importlib

import pytest


@pytest.mark.parametrize("mod", [
    "tracker.core.config", "tracker.sources.normalize",
    "tracker.analysis.classifier", "tracker.pipeline.jobs", "tracker.ui.texts",
])
def test_import(mod):
    assert importlib.import_module(mod)
