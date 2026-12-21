from pathlib import Path

from streamlit.testing.v1 import AppTest

from agent import pipeline

APP = str(Path(__file__).resolve().parent.parent / "app.py")


def test_run_edit_approve_download(site_echo_client, mocker, monkeypatch, tmp_path):
    monkeypatch.setenv("DEMO_MODE", "false")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "fake-key-for-tests")
    monkeypatch.setattr(pipeline, "OUTPUT_DIR", tmp_path)
    mocker.patch("agent.pipeline.anthropic.Anthropic", return_value=site_echo_client)

    at = AppTest.from_file(APP, default_timeout=60).run()
    assert "Live mode" in at.sidebar.success[0].value
    at.sidebar.button[0].click().run()

    assert len(at.expander) == 15
    assert len(at.text_area) == 12 and len(at.error) == 3  # 3 broken sample sites
    assert [m.value for m in at.metric][:1] == ["12 of 15"]

    at.text_area[0].set_value("Hi Dana,\n\nEdited by me.\n\nBest,\nRep").run()
    for box in at.main.checkbox[:3]:
        box.check()
    at.run()

    button = at.get("download_button")[0].proto
    assert button.label == "Download approved drafts (CSV, 3)" and not button.disabled
    assert at.text_area[0].value.startswith("Hi Dana,\n\nEdited by me.")
    assert "Nothing is sent" in at.main.caption[-1].value
    assert "sample leads" in at.sidebar.caption[0].value  # no upload: the sample is used, and it says so


def test_demo_mode_without_recording_shows_reasons(monkeypatch, tmp_path):
    monkeypatch.setenv("DEMO_MODE", "true")
    monkeypatch.setattr(pipeline, "OUTPUT_DIR", tmp_path)
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert "Demo mode" in at.sidebar.info[0].value
    assert at.sidebar.selectbox[0].disabled  # the recording is replayed whatever model is picked
    at.sidebar.button[0].click().run()
    assert len(at.error) == 15 and len(at.text_area) == 0
    assert at.get("download_button")[0].proto.disabled
