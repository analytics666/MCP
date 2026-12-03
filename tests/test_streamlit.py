import subprocess
from pathlib import Path

from streamlit.testing.v1 import AppTest

import streamlit as st

import auth
from multi_mcp.client import mcp_client

APP = Path(__file__).resolve().parents[1] / "ui/app.py"


def login(app, password):
    app.text_input[0].input("sales")
    app.text_input[1].input(password)
    return app.button[0].click().run()


def test_auth_and_logout(monkeypatch):
    monkeypatch.setenv("LOGIN_USERS", "sales:example")
    app = AppTest.from_file(str(APP)).run()
    assert not app.exception
    assert len(app.chat_input) == 0
    assert len(app.sidebar.button) == 0
    assert not auth.check_login("unknown", "example", auth.get_users())
    app = login(app, "wrong")
    assert "Wrong" in app.error[0].value
    app = login(app, "example")
    assert not app.exception
    assert len(app.chat_input) == 1
    app.session_state["messages"] = [{"role": "user", "content": "Previous chat"}]
    app.sidebar.button[0].click().run()
    assert len(app.chat_input) == 0
    assert "messages" not in app.session_state


def test_lockout_from_secrets(monkeypatch):
    monkeypatch.delenv("LOGIN_USERS", raising=False)
    app = AppTest.from_file(str(APP))
    app.secrets["LOGIN_USERS"] = "sales:example"
    app.run()
    for _ in range(5):
        login(app, "wrong")
    assert "Too many wrong attempts" in app.error[0].value


def test_no_users(monkeypatch):
    monkeypatch.delenv("LOGIN_USERS", raising=False)
    app = AppTest.from_file(str(APP)).run()
    assert "No users" in app.error[0].value


def test_subprocess_config(monkeypatch):
    st.cache_resource.clear()
    monkeypatch.setenv("LOGIN_USERS", "sales:example")
    monkeypatch.delenv("VISION_MODELS", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    app = AppTest.from_file(str(APP))
    app.secrets["VISION_MODELS"] = "google_genai:test-model"
    app.secrets["GOOGLE_API_KEY"] = "example-key"
    app.run()
    login(app, "example")
    config = mcp_client._server("quotation/quotation.py")
    assert config["env"]["VISION_MODELS"] == "google_genai:test-model"
    subprocess.run(
        [config["command"], "-c",
         "import os; assert os.environ['GOOGLE_API_KEY'] == 'example-key'; "
         "assert os.environ['VISION_MODELS'] == 'google_genai:test-model'"],
        env=config["env"], check=True, timeout=10,
    )

def test_upload_flow(monkeypatch, tmp_path):
    from types import SimpleNamespace

    from multi_mcp import quotation_files

    st.cache_resource.clear()
    monkeypatch.setenv("LOGIN_USERS", "sales:example")
    monkeypatch.setattr(quotation_files, "ROOT", tmp_path)
    calls = []

    def chat_input(*args, **kwargs):
        if calls:
            return None
        return SimpleNamespace(text="", files=[
            SimpleNamespace(name="../../bill.jpeg", getbuffer=lambda: b"fake image"),
        ])

    async def analyze(server, name, args):
        calls.append((server, name, args))
        return {"status": "input_required", "request_id": args["request_id"],
                "bill_info": {}, "required_capacity": 3.1, "monthly_consumption": [200]*12}

    async def finish(*args):
        request_id = args[-1]
        output = quotation_files.work_dir(request_id) / f"quotation_{request_id}.pptx"
        output.parent.mkdir(parents=True)
        output.write_bytes(b"fake presentation")
        return {"status": "quotation_created", "path": str(output)}

    monkeypatch.setattr(st, "chat_input", chat_input)
    monkeypatch.setattr(mcp_client, "call_tool", analyze)
    monkeypatch.setattr(mcp_client, "resume_quotation", finish)
    app = AppTest.from_file(str(APP)).run()
    login(app, "example")
    assert not app.exception
    assert len(calls) == 1
    upload = Path(calls[0][2]["image_path"])
    assert upload.parent == tmp_path / "temp"
    assert upload.is_file()
    next(button for button in app.button if button.label == "Continue").click().run()
    assert not app.exception
    assert len(calls) == 1
    assert not upload.exists()
    assert app.session_state["pending"] is None
    assert app.session_state["messages"][-1]["file"] == b"fake presentation"
