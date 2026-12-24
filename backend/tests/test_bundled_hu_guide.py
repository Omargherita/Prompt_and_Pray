from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "backend"))


def test_bundled_hu_registration_guide_replaces_northfield_and_uses_jordan_4_0():
    from app.data_loader import BUNDLED_HU_GUIDE_PATH, load_bundled_hu_guide_articles

    assert BUNDLED_HU_GUIDE_PATH.exists()
    raw_text = BUNDLED_HU_GUIDE_PATH.read_text(encoding="utf-8")

    # Zero fictional Northfield references
    assert "نورثفيلد" not in raw_text
    assert "northfield" not in raw_text.lower()
    assert "الجامعة الهاشمية" in raw_text

    articles = load_bundled_hu_guide_articles()
    by_num = {a["article_number"]: a for a in articles}
    assert len(articles) == 20
    assert set(range(1, 21)) == set(by_num.keys())

    # Art. 3 regular min 9, Art. 4 summer max 9 & overload 21, Art. 5 probation 12
    assert "9 ساعات" in by_num[3]["body"]
    assert "18 ساعة" in by_num[4]["body"] and "21 ساعة" in by_num[4]["body"] and "9 ساعات" in by_num[4]["body"]
    assert "12 ساعة" in by_num[5]["body"]

    # Art. 15 uses official jordan_4_0 quarter-step scale
    art15 = by_num[15]["body"]
    for expected_token in ("A+ = 4.00", "A = 3.75", "C = 2.25", "D = 1.50", "F = 0.00", "99", "3.50"):
        assert expected_token in art15, f"Missing '{expected_token}' in Art. 15"
