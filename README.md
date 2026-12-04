# Aviro - solar quotation assistant

## Run locally
    pip install -r requirements.txt
    streamlit run ui/app.py

## Settings (Streamlit Cloud: App -> Settings -> Secrets; local: `.env` or `.streamlit/secrets.toml`)
    GROQ_API_KEY   = "..."
    GOOGLE_API_KEY = "..."
    PvWATT_API_KEY = "..."
    LOGIN_USERS    = "admin:StrongPass1,rahul:AnotherPass2"   # userid:password, comma between users

Top-level secrets are also available to the MCP servers as environment variables.

## Needed file
`src/multi_mcp/servers/quotation/services/quotation_template.pptx` (your PowerPoint template with
`{{placeholders}}`, charts go on slide 7). It is not part of the code, add it yourself.

## How users are kept apart
Each bill gets its own work folder (`multi_mcp/workdir.py`): bill picture, charts and the PPTX live
there and are deleted when the quotation is downloaded (or after 2 hours). Two people can use the
app at the same time without mixing up files.

## Checks
    python check_llm.py     # calls every AI model once and shows which one fails
    pytest                  # unit + integration tests (no real API calls)
