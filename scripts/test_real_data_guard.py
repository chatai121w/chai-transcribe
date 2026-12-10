# -*- coding: utf-8 -*-
"""בדיקות לשומר של קובצי ההכרעות האמיתיים (real_data_guard.py): שהוא באמת חוסם ורושם כתיבה של הבדיקות, שהוא
לא מפריע לקריאה ולכתיבה במקום אחר, ושכתיבה מתהליך אחר (המשתמש) לא נספרת. הכול על תיקיות זמניות."""
from __future__ import annotations

import io
import os
import shutil
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import real_data_guard as guard  # noqa: E402


@pytest.fixture
def area(tmp_path, monkeypatch):
    """תיקייה "שמורה" עם קובץ אחד, תיקייה חופשית, והשומר מותקן על השמורה."""
    kept, free = tmp_path / "kept", tmp_path / "free"
    (kept / "sub").mkdir(parents=True)
    free.mkdir()
    (kept / "sub" / "decisions.json").write_text('{"a": 1}', encoding="utf-8")
    hits = guard.install(monkeypatch, protected=(str(kept),))
    return kept, free, hits


def test_every_way_of_changing_a_protected_file_is_refused_and_recorded(area):
    kept, free, hits = area
    target = str(kept / "sub" / "decisions.json")
    (free / "new.json").write_text("{}", encoding="utf-8")
    attempts = [lambda: open(target, "w"), lambda: io.open(target, "a", encoding="utf-8"), lambda: open(target, "r+"),
                lambda: open(str(kept / "brand-new.json"), "x"), lambda: (kept / "sub" / "p.json").write_text("x"),
                lambda: os.remove(target), lambda: os.unlink(target), lambda: os.rmdir(str(kept / "sub")),
                lambda: os.replace(str(free / "new.json"), target), lambda: os.rename(target, str(free / "moved.json")),
                lambda: shutil.copy(str(free / "new.json"), target), lambda: shutil.rmtree(str(kept))]
    for n, attempt in enumerate(attempts, 1):
        with pytest.raises(PermissionError):
            attempt()
        assert len(hits) == n                                      # כל ניסיון נרשם, גם אם הקוד היה בולע את השגיאה
    assert all(os.path.normcase(str(kept)) in os.path.normcase(path) for _, path in hits)
    assert open(target, encoding="utf-8").read() == '{"a": 1}'    # הקובץ השמור נשאר בדיוק כמו שהיה
    assert sorted(os.listdir(kept)) == ["sub"] and os.path.exists(free / "new.json")


def test_reading_and_writing_elsewhere_are_untouched(area):
    kept, free, hits = area
    assert open(str(kept / "sub" / "decisions.json"), encoding="utf-8").read() == '{"a": 1}'
    assert io.open(str(kept / "sub" / "decisions.json"), "rb").read() == b'{"a": 1}'
    shutil.copy(str(kept / "sub" / "decisions.json"), str(free / "copy.json"))      # העתקה החוצה: קריאה בלבד
    with open(str(free / "copy.json"), "a", encoding="utf-8") as fh:
        fh.write("\n")
    os.replace(str(free / "copy.json"), str(free / "copy2.json"))
    os.remove(str(free / "copy2.json"))
    # תיקייה ששמה רק מתחיל כמו התיקייה השמורה אינה שמורה
    (kept.parent / "kept-other").mkdir()
    (kept.parent / "kept-other" / "x.json").write_text("{}", encoding="utf-8")
    assert hits == []


def test_a_change_made_by_another_process_is_not_counted(area):
    """כמו המשתמש שמכריע בזמן שהבדיקות רצות: הקובץ משתנה, אבל לא הבדיקות שינו אותו."""
    kept, _free, hits = area
    target = str(kept / "sub" / "decisions.json")
    subprocess.run([sys.executable, "-c", "import sys; open(sys.argv[1], 'w', encoding='utf-8').write('{\"a\": 2}')", target],
                   check=True)
    assert open(target, encoding="utf-8").read() == '{"a": 2}' and hits == []


def test_the_real_folders_are_the_ones_protected_by_default():
    names = [os.path.relpath(p, guard.HERE).replace(os.sep, "/") for p in guard.PROTECTED]
    assert names == ["benchmark_private/zilberman", "benchmark_private/references"]


def test_after_the_test_everything_is_back(tmp_path, monkeypatch):
    import builtins
    before = (builtins.open, io.open, os.replace, os.rename, os.remove, os.unlink, os.rmdir)
    with monkeypatch.context() as m:
        guard.install(m, protected=(str(tmp_path),))
        assert builtins.open is not before[0] and os.replace is not before[2]
    assert (builtins.open, io.open, os.replace, os.rename, os.remove, os.unlink, os.rmdir) == before
