from pathlib import Path

from streamlit.testing.v1 import AppTest


def test_chat_survives_rerun_without_replaying_input():
    app = AppTest.from_file(Path(__file__).resolve().parents[1] / "app.py", default_timeout=15).run()
    assert not app.exception
    thread = app.session_state["thread_id"]
    app.chat_input[0].set_value("How do I configure VPN?").run()
    app.run()
    assert not app.exception
    assert app.session_state["thread_id"] == thread
    assert [item.name for item in app.chat_message] == ["user", "assistant"]
    assert app.chat_message[0].markdown[0].value == "How do I configure VPN?"
