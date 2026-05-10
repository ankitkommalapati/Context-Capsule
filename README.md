# Context Capsule

Context Capsule is a local-first handoff tool for moving work between LLM sessions. The first version is a Chrome extension backed by a FastAPI service and Groq summarization.

## What This MVP Does

- Creates and saves multiple context capsules.
- Captures manual pasted context.
- Captures selected text from the active browser tab.
- Extracts visible chat/page text from LLM pages with generic heuristics.
- Extracts loaded Claude conversations with Claude-specific page heuristics.
- Uploads files into the active capsule.
- Imports Claude exports, preserves the original export, writes a normalized Markdown transcript, and summarizes it into the capsule.
- Uses Groq to summarize raw context into a portable state.
- Generates a handoff prompt for another LLM.
- Exports Markdown, JSON, and ZIP bundles.
- Stores everything locally under `data/capsules/`.
- Saves version snapshots whenever a capsule changes.

## Backend Setup

```bash
cd "/Users/ankitkommalapati/Documents/Context Capsule"
python3 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
cp .env.example .env
```

Edit `.env`:

```bash
GROQ_API_KEY=your_groq_api_key_here
GROQ_MODEL=your_groq_chat_model_here
APP_ORIGIN=http://127.0.0.1:8000
```

Start the backend:

```bash
uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 8000
```

Check that it is running:

```bash
curl http://127.0.0.1:8000/
```

## Chrome Extension Setup

1. Open Chrome.
2. Go to `chrome://extensions`.
3. Enable Developer Mode.
4. Click **Load unpacked**.
5. Select:

```text
/Users/ankitkommalapati/Documents/Context Capsule/extension
```

The extension expects the backend at `http://127.0.0.1:8000`.

## Claude Import

Claude exports can be requested from Claude Settings > Privacy > Export data. The import flow accepts a Claude ZIP or JSON export, looks for conversation, project, and memory data, and saves two artifacts:

- the original imported file
- a normalized Markdown transcript

Then it asks Groq for a detailed capsule summary. The full normalized transcript remains stored locally as an artifact so details are not lost if a compact summary has to be generated.

## Current Limits

- The extension cannot access hidden LLM memory. It only stores text/files you provide or text visible in the browser page.
- Chat extraction is heuristic in this MVP. It supports common page structures but may need site-specific extractors later.
- Claude import is defensive because Anthropic does not document every export field shape. The importer preserves unknown attachment/file metadata instead of discarding it.
- Groq model availability can change, so the model is configured in `.env` instead of hard-coded.

## Suggested Next Steps

- Add explicit extractors for ChatGPT, Claude, Gemini, and Perplexity.
- Add import from exported chat files.
- Add search across capsules.
- Add local encryption for stored capsules.
- Add a React dashboard after the extension/backend workflow feels right.
