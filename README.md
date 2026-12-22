# yNexora | Agentic AI Document Intelligence System

A Python backend for working with technical manuals. Upload documents, ask a question, and check the quoted evidence behind each claim. Try the two fictional manuals in examples/ to see why a gateway's retry policy differs from a queue worker's.

## Run the full API with Docker Desktop

Use Linux containers. Open PowerShell inside the extracted yNexora directory, next to compose.yaml. Start Docker Desktop first.

```powershell
docker compose up --build -d
docker compose ps -a
```

No API key or .env is required. Leave Docker running while setup downloads Qwen2.5 3B and EmbeddingGemma into the models volume. Allow several GB for downloads and sufficient RAM. The CPU configuration may be slow. A setup exit code of 0 is normal. Check progress from a second terminal.

```powershell
docker compose logs -f setup
```

Open [interactive API docs](http://127.0.0.1:8000/docs). Wait for [health](http://127.0.0.1:8000/health) to report ok. This checks both stores, not model generation. Compose runs MongoDB on a private network and Chroma inside the API process. Both have persistent volumes. Use `docker compose down` to stop without removing stored data.

## First document and question

1. In /docs expand POST /documents, choose **Try it out**, select examples/gateway.txt and click **Execute**. Copy the returned _id. Repeat with examples/worker.md.
2. In POST /tasks click **Try it out** and replace the entire example body with one of the JSON objects below. Omit document_ids to include all uploaded documents. To limit scope, add `"document_ids": ["actual ID from upload"]` to the object.
3. Check the statement, citations, document_id, name, page and verbatim quote. For the first question expect gateway.txt page 2 and “Retry a failed read at most three times.” The worker's five retries apply to a different operation.
4. Use GET /documents for IDs, GET /documents/{uid} for extracted chunks, and GET /tasks/{uid} for a saved result using the task's own _id.

```json
{"task":"qa","request":"How many times can I retry a failed Orion read?"}
```
```json
{"task":"search","request":"handling duplicate payments","k":3}
```
```json
{"task":"analyze","request":"Compare retry policies and explain the risks when replaying payments."}
```
```json
{"task":"summarize","request":"Summarize each manual for an on-call engineer."}
```
```json
{"task":"auto","request":"How long are access tokens valid?"}
```

PowerShell alternative after uploading the samples:

```powershell
$body = @{task="qa"; request="How many times can I retry a failed Orion read?"} | ConvertTo-Json
Invoke-RestMethod -Uri http://127.0.0.1:8000/tasks -Method Post -ContentType application/json -Body $body | ConvertTo-Json -Depth 10
```

## Run directly with Python 3.11

Start MongoDB on port 27017 and Ollama on port 11434. Run `ollama pull qwen2.5:3b` and `ollama pull embeddinggemma`. Defaults work without .env. Copy .env.example to .env only for overrides. This version uses the ynexora_local database and a distinct Chroma collection. Upload documents again if migrating.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python -m uvicorn main:app --host 127.0.0.1 --port 8000
```

On Linux/macOS use python3.11 and .venv/bin/python. Run one worker per local index. In the commands below use the virtual environment's Python for dependency-based tests.

## Tests and demo

| Command | What runs |
| --- | --- |
| `python demo.py` | Python-only keyword lookup over sample pages. Pass your own search terms after the filename. No model or vector database. |
| `python -m unittest discover -s tests -p test_core.py -v` | Standard-library page extraction and citation checks |
| `python -m pytest -q` | Core plus API tests with real LangGraph, FastAPI and ephemeral Chroma, simulated MongoDB and deterministic model and embedding substitutes |
| `docker compose run --rm --build --no-deps api python -m pytest -q` | Same suite in Docker, no API key needed |
| `docker compose exec api python smoke.py` | Live test against the running Compose service. Uploads two samples, checks all routes and verifies a page reference. Runs local inference and leaves data in the stores. |

For a native running server, use `python smoke.py` in another terminal. The live test uses localhost and checks five task modes. Repeated uploads receive separate IDs.

## How the résumé features work

- **Agentic RAG** — workflow.py builds a LangGraph state machine. LangChain prompts and a local Ollama chat model produce typed plans and evidence. Auto mode decides which operation to run and rewrites the search query. Explicit tasks skip planning. If the model asks for more evidence with no valid answer, the graph performs one additional search and considers both result sets.
- **Semantic retrieval and grounding** — core.py extracts one-based PDF pages or form-feed-delimited text pages. storage.py splits each page separately into chunks of up to 1,100 characters with overlap up to 140. EmbeddingGemma vectors go to a cosine Chroma collection. Search returns nearest passages with lower distances indicating closer matches. Answers use source indices and exact quotes. The server resolves each index to its stored file and page. Invalid evidence rejects the whole draft. A failed check or lack of support can yield insufficient_evidence.
- **FastAPI and MongoDB** — main.py validates uploads and scopes queries to existing document IDs. MongoDB stores metadata, page chunks and completed task results including the chosen route. Chroma holds the derived index. Summaries read all selected chunks from MongoDB to avoid omitting pages through top-k retrieval. Analysis and QA use semantic retrieval. A search returns passages without generation.

## Limits and troubleshooting

- Designed for trusted local use. No authentication, tenant isolation, background queue, deletion endpoint or hardened file sandbox. Do not expose publicly. Text goes to your local Ollama server for embedding and selected passages go to the model. Use non-sensitive documents. Originals are not archived. Keep both stores together when backing up. Writes across them are not transactional.
- UTF-8 TXT and Markdown use a form feed (U+000C) between logical pages. Without separators they have one page. PDFs use physical page positions, including blank pages in the count. Blank pages are skipped. No OCR, image interpretation or guaranteed table layout.
- Maximum 10 MB, 100 pages and 300,000 extracted characters per upload. Select up to 20 documents. Summaries accept up to 12 chunks. The writer sees at most 12 rows across both passes. Large inputs may exceed the 16,384-token model context. Search k is 1–10 per round. Retrieval can miss relevant evidence. Exact quote matching does not prove that a claim follows from its quote. Review citations, especially for inferred conclusions.
- 404 means missing IDs or an empty scope. For 422 check file format, scope and request fields. For 503 inspect local service logs, MongoDB availability, Ollama connectivity, available memory and installed models. If the API exits on startup, check .env and restart with docker compose up --build. Dependency ranges are provided, without a frozen lockfile.
