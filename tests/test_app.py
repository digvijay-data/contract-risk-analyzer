"""Smoke test for the Streamlit app (skipped if Streamlit isn't installed)."""

from pathlib import Path

import pytest

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402

APP = str(Path(__file__).resolve().parents[1] / "app" / "streamlit_app.py")


def test_app_renders_every_sample():
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert not at.exception
    for sample in at.sidebar.selectbox[0].options:
        at.sidebar.selectbox[0].set_value(sample).run()
        assert not at.exception, sample
        assert at.metric[0].label == "Issues found"


def test_app_paste_mode_prompts_for_input():
    at = AppTest.from_file(APP, default_timeout=60).run()
    at.sidebar.radio[0].set_value("Paste text").run()
    assert not at.exception
    assert any("Choose a sample" in i.value for i in at.info)
