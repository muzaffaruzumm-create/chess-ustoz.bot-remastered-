import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("BOT_TOKEN", "123456:TEST_TOKEN_FOR_TESTS")
os.environ.setdefault("DISABLE_BOT", "1")
os.environ.setdefault("WEBHOOK_SECRET", "testsecret")

import pytest


@pytest.fixture(autouse=True)
def _fresh_engines():
    """Har test o'z hodisalar siklida ishlaydi: dvigatel jarayonlari testlar orasida aralashmasin."""
    from app.engine import analyzer, engine
    engine.reset(); analyzer.reset()
    yield
    engine.reset(); analyzer.reset()
