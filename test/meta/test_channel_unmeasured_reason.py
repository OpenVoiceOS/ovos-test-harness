"""The SKIPPED row of an unmeasured suite names the suite.

pytest folds rows with an equal reason into one summary row, so the reason
must carry the suite path for each suite to have its own row.
"""
import importlib.util
import os

import pytest

import test.channel_compat.gaps as gaps

SUITE = "test/conformance/test_fake_unimportable.py"


def test_skip_reason_names_suite_and_import_error(tmp_path, monkeypatch):
    (tmp_path / "fakechan.txt").write_text(f"[modules]\n{SUITE}\n")
    monkeypatch.setattr(gaps, "GAPS_DIR", str(tmp_path))
    monkeypatch.setenv("OVOS_CHANNEL", "fakechan")
    path = os.path.join(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))), "test_channel_gaps.py")
    spec = importlib.util.spec_from_file_location("_fake_channel_gaps", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    with pytest.raises(pytest.skip.Exception) as info:
        mod.test_listed_module_is_not_measured_here(SUITE)

    assert str(info.value) == (
        f"{SUITE} not measured on the fakechan channel: "
        "No module named 'test.conformance.test_fake_unimportable'")
