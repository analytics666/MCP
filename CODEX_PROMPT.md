ROLE
You are a senior Python engineer. Work on the project in the folder `project/` (next to this file). Fix the problems listed below, test everything, and report back. Keep the code SIMPLE: short functions, plain names, comments only where the reason is not obvious, no new frameworks, no new dependencies unless a problem truly needs one (if you add one, say why).

PROJECT
"Aviro": a Streamlit app (hosted on Streamlit Community Cloud) for a solar company.
- ui/app.py          Streamlit UI: login, chat, bill upload, quotation form dialog
- ui/auth.py         Login with User ID + Password (users come from the secret LOGIN_USERS="user:pass,user2:pass2", read from st.secrets first, then the .env file)
- src/multi_mcp/client/mcp_client.py   one MCP client; starts 3 MCP servers (rag, quotation, price) once and shares them between ALL users
- src/multi_mcp/client/llm_manager.py  creates Gemini/Groq models, with fallbacks
- src/multi_mcp/servers/quotation/   tools.py + services/ (bill_info_extractor, solar_calculator, PvWATT_api_req, chart_generator, pptx_generation)
- check_llm.py       checks every model with a tiny call

FLOW: user uploads a bill image -> analyze_bill (Gemini vision reads the bill) -> form -> continue_quotation -> generate_solar_analysis (PVWatts + 3 charts) -> create_quotation (PPTX from template) -> user downloads the PPTX.

NOTE: quotation_template.pptx is NOT in the zip. The PPTX step needs it next to services/pptx_generation.py. If it is missing, create a tiny placeholder template only for your tests (do not commit it as the real one) and say so in the report.

ALREADY DONE (check it still works, do not redo it)
- Bill reading failed with "504 DEADLINE_EXCEEDED". Cause: timeout=60 was sent to Google as the request deadline. Fixed with TIMEOUTS={"VISION":180} in llm_manager.py and a 3-try retry loop in bill_info_extractor.py (waits 3s, 6s), plus shrinking images larger than 2000px. This was only tested with a fake model, never against the real Google API.
- Login page added (ui/auth.py) with a 5-wrong-attempts / 60-second block. Tested only with a stand-in Streamlit, not the real one.

PROBLEM 1 (MOST IMPORTANT): TWO OR MORE USERS AT THE SAME TIME CLASH
All users share ONE quotation server process and fixed file names, so they overwrite each other:
a) ui/app.py saves the upload as temp/<uploaded_file.name>. Same file name from two users = wrong bill is read. The original name is also untrusted (could contain ../).
b) chart_generator.py always saves the 3 charts to the same 3 files in "services/sample chats/", and pptx_generation.py reads them in a LATER tool call. User A can get a quotation with user B's charts.
c) pptx_generation.py always saves to quotation_output.pptx. User A can download user B's quotation. This leaks customer name, address and consumer number.
d) quotation_states/ files are named by quotation_id; check they cannot collide either.

Required fix, in the simplest way you can find:
- Create one unique id per request (uuid4().hex) when the bill is uploaded, and pass it through every step (analyze_bill -> continue_quotation -> generate_solar_analysis -> create_quotation). It can travel inside the dicts that already move between the steps.
- Save the upload as temp/<id>.<safe extension> (do not use the user's file name).
- Save charts in a per-id folder (for example work/<id>/) and read them from there.
- Save the output as quotation_<id>.pptx in a per-id location.
- Delete the per-id temp files after the PPTX bytes have been read by the UI, and delete files older than 1 hour on app start, so Streamlit Cloud disk does not fill up. Do not crash if a file is already gone.
- The tool signatures must stay valid for MCP/pydantic validation (check how fastmcp exposes them).
- Also check that matplotlib is used in a thread-safe way (use the object-oriented API, or a lock, or Agg backend; make sure figures are closed so memory does not grow).

PROBLEM 2: THE 504 / AI RELIABILITY
- Re-read the bill-reading code and llm_manager. Confirm the timeout and retry logic is correct and simple.
- Retry only errors that can succeed on a retry (504, 503, 429, timeout, wrong month count). Do not retry for a wrong API key or a missing file.
- Make sure the final error shown in the UI is short and readable, not a raw Python repr.
- The model names in PROFILES in llm_manager.py (for example gemini-3.8-flash, gemini-3.1-pro) may not exist for the user's key. Do not guess new names. Keep them configurable through environment variables (VISION_MODELS etc., also from st.secrets on Streamlit Cloud, because .env does not exist there), and make check_llm.py print a clear message for a model that does not exist.
- Make sure API keys (GOOGLE_API_KEY, GROQ_API_KEY) also work when they are only in st.secrets on Streamlit Cloud. Note: _server() in mcp_client.py passes dict(os.environ) to the MCP servers, so keys that exist only in st.secrets must be copied to os.environ before the servers start. Verify that top-level secrets really reach the subprocess.

PROBLEM 3: SHARED MCP CLIENT WITH MANY USERS
Review mcp_client.py for multi-user safety: the global asyncio.Lock created at import time, get_session() ping and restart logic (one user must not kill a session that another user is using), timeouts (180/300/900 s), and what happens when a server dies in the middle of a request. Fix only real problems, keep it simple.

PROBLEM 4: FIND OTHER ERRORS
Do a full audit of every .py file and report anything else that can break in production, even if you do not fix it. Specifically check:
- Streamlit rerun behaviour: pending state, the dialog, file upload being processed twice on rerun, st.session_state use, memory growth of st.session_state.messages (PPTX bytes stored per message)
- input validation: file type and size limit of the upload (set a sensible limit), empty or non-image files, huge images, corrupt images
- bill reading output: None or missing values, category/phase values outside the allowed list, 12-month check, division by zero in required_capacity
- external calls without timeout or error handling (PVWatts / requests, city not found)
- hard-coded paths, relative paths that depend on the current folder (temp/, quotation_states/), things that do not survive a Streamlit Cloud restart
- missing quotation_template.pptx in the repo
- requirements.txt: every pinned version must exist on PyPI and work together on Python 3.11+ (check with pip index versions / pip install --dry-run if you have network). Remove unused packages (for example the Google Drive / docx ones if nothing imports them), because they slow down Streamlit Cloud deploys.
- secrets: no password or API key in the code, no secret printed in logs, .gitignore contains .env, .streamlit/secrets.toml, temp/, work/, quotation_states/, *.pptx outputs
- login: ui/auth.py works with st.secrets, the wrong-password block, logout, and that NO part of the app (including the sidebar and any dialog) renders before login.

TESTING (do all of it, do not skip)
1. Static: python -m compileall, and ruff/pyflakes if available. Fix every warning that is a real problem.
2. Unit tests (pytest, in tests/, small and fast), using FAKE models, no real API calls:
   - bill reading: success, 504 then success, always 504, 11 months then 12, missing month, big image, PNG, corrupt image
   - auth: right/wrong password, unknown user, lock after 5 attempts, no users configured, users from st.secrets and from the environment
   - file safety: a user file name like "../../x.jpg" or "bill.jpeg" from two users never collides or escapes the folder
3. Concurrency test (the most important test): run the quotation tools with 3 different fake bills AT THE SAME TIME (asyncio.gather or threads), with different data and different charts. Prove that each of the 3 PPTX files contains ONLY its own customer data and its own charts, and that no file is overwritten. The test must FAIL on the old code and PASS on the new code. Show both results.
4. Streamlit UI test with streamlit.testing.v1.AppTest: not logged in shows only the login; wrong password; right password; logout clears the chat; upload flow with the MCP calls mocked.
5. If network and API keys are available, run one real end-to-end test with temp/bill.jpeg (real Gemini call, real PVWatts) and record the time it took. If they are NOT available, say so clearly and do not pretend; list exactly what was not tested against the real services.
6. Run the full test suite at the end and paste the final result.

RULES
- Do not rewrite the project. Make the smallest changes that fix the problem. Keep the folder layout and the public function names.
- Do not change what the user sees (UI text, flow), except for clearer error messages and the new login.
- Every change must be explained in one line.
- If something is unclear or needs a decision from the owner, make the safest choice, say what you chose, and continue. Do not stop to ask.

FINAL REPORT (in this order, short)
1. Root cause of each problem, in plain words.
2. Files changed, with one line each.
3. Test results: the commands you ran, pass/fail counts, and the before/after proof for the concurrency test.
4. Other errors found (table: file, problem, severity High/Medium/Low, fixed yes/no).
5. What could NOT be tested here and what I must test myself on Streamlit Cloud (steps, in order).
6. Settings to add on Streamlit Cloud (Secrets), with an example that has no real values.
