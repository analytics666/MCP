"""A tiny stand-in for Streamlit, so the UI code can be tested without a browser.

It runs a script top to bottom like Streamlit does, keeps st.session_state between runs,
and re-runs the script when the code calls st.rerun(). Inputs of the "user" are scripted:

    st.script["chat"]              what st.chat_input() returns (used once)
    st.script["button:Login"]      True -> that button is "clicked"
    st.script["text:User ID"]      value of a text box
"""

import types
from contextlib import contextmanager


class Rerun(Exception):
    pass


class Stop(Exception):
    pass


class SessionState(dict):
    __getattr__ = dict.get          # missing key -> None, like reading an unset value

    def __setattr__(self, key, value):
        self[key] = value


class _Box:
    """Used for 'with st.form(...)', 'with st.sidebar', 'with st.chat_message(...)' ..."""
    def __init__(self, st): self.st = st
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def markdown(self, text, **k): self.st.shown.append(str(text))


class FakeStreamlit(types.ModuleType):
    def __init__(self):
        super().__init__("streamlit")
        self.reset()
        self.sidebar = _Box(self)

    def reset(self):
        self.session_state = SessionState()
        self.script = {}
        self.shown = []             # every text the page displayed
        self.downloads = []         # (label, bytes) of every download button

    # ---- running a script
    def run(self, path, max_reruns=5):
        self.shown.clear()
        self.downloads.clear()
        for _ in range(max_reruns):
            try:
                exec(compile(open(path, encoding="utf-8").read(), path, "exec"),
                     {"__file__": path, "__name__": "__main__"})
                return
            except Rerun:
                self.shown.clear()
                self.downloads.clear()
            except Stop:
                return
        raise RuntimeError("the script keeps re-running")

    def rerun(self): raise Rerun()
    def stop(self): raise Stop()

    # ---- output
    def _show(self, text, *a, **k): self.shown.append(str(text))
    title = subheader = write = markdown = error = info = caption = _show

    def download_button(self, label, data=None, **k): self.downloads.append((label, data))
    def chat_message(self, role): return _Box(self)
    def spinner(self, text=""): return _Box(self)
    def form(self, key, **k): return _Box(self)

    def dialog(self, title):          # @st.dialog("...") -> the function runs as it is
        return lambda func: func

    # ---- input
    def chat_input(self, *a, **k): return self.script.pop("chat", None)
    def button(self, label, **k): return self.script.get("button:" + label, False)
    form_submit_button = button
    def text_input(self, label, value="", **k): return self.script.get("text:" + label, value)
    def selectbox(self, label, options, **k): return options[0]

    def number_input(self, label, min_value=None, value=None, **k):
        return value if value is not None else (min_value if min_value is not None else 0)


st = FakeStreamlit()
