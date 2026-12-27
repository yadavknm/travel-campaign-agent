# Travel Campaign Agent

Generate a five-slide Instagram carousel, a caption, a WhatsApp message, and a 1080 × 1350 flyer from an approved trip brief. Review the copy and its sources, then approve the campaign version to enable downloads.

## Run locally

Install Python 3.14 and open a terminal in the folder containing `streamlit_app.py`.

### 1. Install and create your configuration

**Windows (PowerShell)**

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
Copy-Item .env.example .env
```

**macOS or Linux**

```bash
python3.14 -m venv .venv
.venv/bin/python -m pip install -e .
cp .env.example .env
```

If `.env` already exists, skip the copy command. Open `.env` and paste your OpenAI API key after `OPENAI_API_KEY=`. The key stays in the ignored local file. The example includes the default chat and embedding models. Set `TRAVEL_CHAT_MODEL` or `TRAVEL_EMBEDDING_MODEL` there if you use different compatible OpenAI models. Nonempty settings in `.env` take precedence. The app falls back to shell variables and model defaults when a setting is blank or absent.

### 2. Start the app

Run this command in PowerShell.

```powershell
.\.venv\Scripts\python.exe -m streamlit run streamlit_app.py
```

Run this command on macOS or Linux.

```bash
.venv/bin/python -m streamlit run streamlit_app.py
```

Open `http://localhost:8501` if the browser does not open automatically. Press `Ctrl+C` in the terminal to stop the app. Repeat only this launch step on future runs.

## Use the app

1. Select a trip brief and click **Generate**. The two bundled Japan briefs contain fictional data. The missing-price variant pauses for an approved amount and currency code, or lets you omit pricing.
2. Review the Instagram copy, WhatsApp message, flyer preview, and sources. The app loads the exact brief by ID and searches its itinerary alongside brand guidance and archived examples.
3. Approve the current version and download the Markdown copy and PNG flyer, or request changes. Keep the campaign ID from the sidebar to reopen a saved campaign after restarting the app.

SQLite checkpoints live in `.local/campaigns.sqlite`. The embedding index lives in `.local/retrieval/` and is rebuilt when the indexed material changes. The app sends the campaign context needed for retrieval and writing to OpenAI. Both SQLite and the index stay in the local workspace.

## Verify

Install the test dependencies with `python -m pip install -e '.[dev]'` using your virtual environment, then run `python -m pytest -q` with that same interpreter. On Windows, use the commands below.

```powershell
.\.venv\Scripts\python.exe -m pip install -e '.[dev]'
.\.venv\Scripts\python.exe -m pytest -q
```

The tests use local fixtures and test doubles. For a live check with credentials, run the complete Japan brief twice and time Generate to preview. The target is under five minutes on both runs. Confirm five slides, caption, message, a legible 1080 × 1350 flyer, and approved sources. Approve and check that both downloads match the preview. Restart during a missing-price pause and reopen the campaign by ID. Try a supplied price and an omitted price in separate campaigns.
