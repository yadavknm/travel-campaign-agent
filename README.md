# Travel Campaign Agent

Generate a five-slide Instagram carousel, a caption, a WhatsApp message, and a 1080 × 1350 flyer from an approved trip brief. Review the copy and its sources, then approve the campaign version to enable downloads.

## Run on Windows

Use Python 3.14. From this folder in PowerShell, create a virtual environment and install the app with its test dependencies.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e '.[dev]'
```

Set `OPENAI_API_KEY` in the terminal environment before launching. The app uses `gpt-6.1-terra` for drafting and review and `text-embedding-3-small` for retrieval. Set `TRAVEL_CHAT_MODEL` if your account uses another compatible OpenAI model. The first generation checks model and embedding access.

```powershell
.\.venv\Scripts\python.exe -m streamlit run streamlit_app.py --server.address localhost --browser.gatherUsageStats false
```

## Use the app

1. Select a trip brief and click **Generate**. The two bundled Japan briefs contain fictional data. The missing-price variant pauses for an approved amount and currency code, or lets you omit pricing.
2. Review the Instagram copy, WhatsApp message, flyer preview, and sources. The app loads the exact brief by ID and searches its itinerary alongside brand guidance and archived examples.
3. Approve the current version and download the Markdown copy and PNG flyer, or request changes. Keep the campaign ID from the sidebar to reopen a saved campaign after restarting the app.

SQLite checkpoints live in `.local/campaigns.sqlite`. The embedding index lives in `.local/retrieval/` and is rebuilt when the indexed material changes. The app sends the campaign context needed for retrieval and writing to OpenAI. Both SQLite and the index stay in the local workspace.

## Verify

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

The tests use local fixtures and test doubles. For a live check with credentials, run the complete Japan brief twice and time Generate to preview. The target is under five minutes on both runs. Confirm five slides, caption, message, a legible 1080 × 1350 flyer, and approved sources. Approve and check that both downloads match the preview. Restart during a missing-price pause and reopen the campaign by ID. Try a supplied price and an omitted price in separate campaigns.
