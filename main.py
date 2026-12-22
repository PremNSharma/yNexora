import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Literal
from uuid import uuid4

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, ConfigDict

from core import pages
from storage import Store
from workflow import Model, Task, SummaryTooLarge, build_graph


class Request(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    request: str = Field(min_length=1, max_length=2000)
    task: Literal["auto", Task] = "auto"
    document_ids: list[str] | None = Field(default=None, min_length=1, max_length=20)
    k: int = Field(default=5, ge=1, le=10)


def create_app(store=None, model=None):
    @asynccontextmanager
    async def lifespan(app):
        nonlocal store
        owned = store is None
        if owned:
            load_dotenv()
            os.environ.setdefault("ANONYMIZED_TELEMETRY", "False")
            os.environ.setdefault("LANGSMITH_TRACING", "false")
            store = Store.connect()
        app.state.graph = build_graph(store, model or Model())
        try:
            yield
        finally:
            if owned:
                store.db.client.close()
                store = None

    app = FastAPI(title="yNexora", version="1.0.0", lifespan=lifespan)

    @app.exception_handler(Exception)
    async def unavailable(request, exc):
        return JSONResponse(status_code=503, content={
            "detail": "Processing failed. Check storage, Ollama and downloaded models."})

    @app.get("/health")
    def health():
        store.db.command("ping")
        return {"status": "ok", "indexed_chunks": store.vectors.count()}

    @app.post("/documents", status_code=201)
    def upload(file: UploadFile):
        name = (file.filename or "").replace(chr(92), "/").split("/")[-1][:200]
        data = file.file.read(10_000_001)
        if len(data) > 10_000_000:
            raise HTTPException(413, "Maximum upload is 10 MB.")
        try:
            extracted = pages(name, data)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        return store.ingest(name, extracted)

    @app.get("/documents")
    def documents():
        return list(store.db.documents.find({}, {"chunks": 0}))

    @app.get("/documents/{uid}")
    def document(uid: str):
        doc = store.db.documents.find_one({"_id": uid})
        if not doc:
            raise HTTPException(404, "Document not found.")
        return doc

    @app.post("/tasks")
    def process(body: Request):
        scope = {} if body.document_ids is None else {"_id": {"$in": body.document_ids}}
        ids = [d["_id"] for d in store.db.documents.find(scope, {"_id": 1})]
        if not ids or (body.document_ids and set(ids) != set(body.document_ids)):
            raise HTTPException(404, "Upload documents first or check the document IDs.")
        if len(ids) > 20:
            raise HTTPException(422, "Select at most 20 documents.")
        try:
            state = app.state.graph.invoke(dict(request=body.request, ids=ids,
                                                task=body.task, k=body.k))
        except SummaryTooLarge as exc:
            raise HTTPException(422, "Select a smaller scope (12 chunks maximum).") from exc
        result = {"_id": uuid4().hex, "created_at": datetime.now(timezone.utc),
                  "task": state["task"], "document_ids": ids,
                  "retrieval_rounds": state["attempts"]}
        if state["task"] == "search":
            result["passages"] = state["rows"]
            result["status"] = "ok" if state["rows"] else "no_matches"
        else:
            result["claims"] = state.get("claims", [])
            result["status"] = "ok" if result["claims"] else "insufficient_evidence"
        store.db.tasks.insert_one(result.copy())
        return result

    @app.get("/tasks/{uid}")
    def previous(uid: str):
        item = store.db.tasks.find_one({"_id": uid})
        if not item:
            raise HTTPException(404, "Task not found.")
        return item

    return app


app = create_app()
