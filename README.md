# Travel Campaign Agent

Generate a five-slide Instagram carousel, a caption, a WhatsApp message, and a 1080 × 1350 flyer from an approved trip brief. Review the copy and its sources, then approve the campaign version to enable downloads.

See the [architecture guide](docs/architecture.md) for diagrams, the campaign lifecycle, and a map of the codebase.

## Run locally

Install `uv` and open a terminal in the folder containing `streamlit_app.py`. The app selects Python 3.14 through `.python-version`. [Install uv](https://docs.astral.sh/uv/getting-started/installation/)

### 1. Install and create your configuration

```text
uv sync --locked
```

`uv sync` creates `.venv`, installs Python 3.14 if needed, and installs the versions in `uv.lock`.

If `.env` is missing, copy `.env.example` to `.env` with `Copy-Item .env.example .env` in PowerShell or `cp .env.example .env` on macOS or Linux. Paste your OpenAI API key after `OPENAI_API_KEY=`. Git ignores `.env`.

Set `TRAVEL_CHAT_MODEL` or `TRAVEL_EMBEDDING_MODEL` in `.env` if you use different compatible OpenAI models. Nonempty file values take precedence. Blank or absent values fall back to shell variables, then model defaults.

### 2. Start the app

```text
uv run --locked streamlit run streamlit_app.py
```

Open `http://localhost:8501` if the browser does not open automatically. Press `Ctrl+C` in the terminal to stop the app. Repeat only this launch step on future runs.

## Use the app

1. Select a fictional trip brief and click **Generate**. Try **Lisbon & Coast Group Trip** or **Swiss Alps by Rail Group Trip** for a priced campaign, or select the Japan missing-price variant to exercise the pricing pause.
2. Review the Instagram copy, WhatsApp message, flyer preview, and sources. The app loads the exact brief by ID and searches its itinerary alongside brand guidance and archived examples.
3. Approve the current version and download the Markdown copy and PNG flyer, or request changes. Keep the campaign ID from the sidebar to reopen a saved campaign after restarting the app.

SQLite checkpoints live in `.local/campaigns.sqlite`. The embedding index lives in `.local/retrieval/` and is rebuilt when the indexed material changes. The app sends the campaign context needed for retrieval and writing to OpenAI. Both SQLite and the index stay in the local workspace.

## Verify

```text
uv run --locked pytest -q
```

The tests use local fixtures and test doubles. For a live check with credentials, run the complete Japan brief twice and time Generate to preview. The target is under five minutes on both runs. Confirm five slides, caption, message, a legible 1080 × 1350 flyer, and approved sources. Approve and check that both downloads match the preview. Restart during a missing-price pause and reopen the campaign by ID. Try a supplied price and an omitted price in separate campaigns.

## Manage dependencies

Use `uv add <package>` for app dependencies and `uv add --dev <package>` for development tools. Commit `pyproject.toml` and `uv.lock` together when dependencies change.
