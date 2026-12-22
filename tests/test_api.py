"""Real FastAPI, Chroma and graph with isolated Mongo and model substitutes."""
from uuid import uuid4
import chromadb
import mongomock
import pytest
from fastapi.testclient import TestClient

from main import create_app
from storage import Store
from workflow import Draft, Plan


class Embeddings:
    def embed_query(self, text):
        return [1., 0.] if "retry" in text.lower() else [0., 1.]

    def embed_documents(self, texts):
        return [self.embed_query(t) for t in texts]


class FakeModel:
    def plan(self, request):
        return Plan(task="qa", query="token")

    def draft(self, task, request, rows):
        if request == "unknown" or not any("Retry" in r["text"] for r in rows):
            return Draft(claims=[], follow_up="retry")
        i = next(i for i, r in enumerate(rows, 1) if "Retry" in r["text"])
        quote = "Invented text" if request == "bad" else "Retry twice"
        return Draft(claims=[dict(statement="Two retries", evidence=[
            dict(source=i, quote=quote)])], follow_up="")


@pytest.fixture
def api():
    client = chromadb.EphemeralClient()
    collection = client.create_collection("test-" + uuid4().hex, embedding_function=None)
    store = Store(mongomock.MongoClient().ynexora, collection, Embeddings())
    with TestClient(create_app(store, FakeModel())) as session:
        result = session.post("/documents", files={"file": ("a.txt", b"Token info\fRetry twice")})
        assert result.status_code == 201
        yield session
    client.delete_collection(collection.name)


def test_replan(api):
    result = api.post("/tasks", json={"request": "limits", "k": 1}).json()
    assert result["task"] == "qa"
    assert result["retrieval_rounds"] == 2
    assert result["claims"][0]["citations"][0]["page"] == 2
    assert api.get("/tasks/" + result["_id"]).json()["status"] == "ok"


@pytest.mark.parametrize("task", ["summarize", "analyze", "qa"])
def test_modes(api, task):
    response = api.post("/tasks", json={"request": "retry", "task": task, "k": 1}).json()
    assert response["task"] == task and response["status"] == "ok"


def test_scoped_search(api):
    uid = api.post("/documents", files={"file": ("b.md", b"Other data")}).json()["_id"]
    assert api.get("/documents/" + uid).json()["chunk_count"] == 1
    result = api.post("/tasks", json={"request": "retry", "task": "search",
                                     "document_ids": [uid], "k": 1}).json()
    assert [p["document_id"] for p in result["passages"]] == [uid]


@pytest.mark.parametrize("question", ["unknown", "bad"])
def test_abstain(api, question):
    data = api.post("/tasks", json={"request": question, "task": "qa", "k": 2}).json()
    assert data["status"] == "insufficient_evidence"
    assert data["retrieval_rounds"] <= 2


def test_reject(api):
    assert api.post("/documents", files={"file": ("empty.txt", b"")}).status_code == 422
    assert api.post("/tasks", json={"request": "x", "document_ids": ["missing"]}).status_code == 404
    assert api.post("/tasks", json={"request": "x", "k": 0}).status_code == 422


def test_local_clients(monkeypatch):
    """Run real LangChain adapters with simulated HTTP replies, without model weights."""
    import json
    import httpx
    from langchain_ollama import OllamaEmbeddings
    from workflow import Model

    monkeypatch.setenv("OLLAMA_URL", "http://localhost:11434")
    monkeypatch.setenv("CHAT_MODEL", "qwen2.5:3b")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    replies = iter([{"task": "qa", "query": "retry"}, {"claims": [], "follow_up": "read"}])

    def respond(self, request, **kwargs):
        data = json.loads(request.read())
        assert request.url.host == "localhost"
        if request.url.path == "/api/embed":
            assert data["model"] == "embeddinggemma"
            payload = {"model": data["model"], "embeddings": [[1.0, 0.0]]}
        else:
            assert request.url.path == "/api/chat"
            assert data["model"] == "qwen2.5:3b" and data["format"]["type"] == "object"
            payload = {"model": data["model"], "done": True,
                       "message": {"role": "assistant", "content": json.dumps(next(replies))}}
        return httpx.Response(200, json=payload, request=request)

    monkeypatch.setattr(httpx.Client, "send", respond)
    model = Model()
    assert model.plan("retry").task == "qa"
    assert model.draft("qa", "retry", []).follow_up == "read"
    vectors = OllamaEmbeddings(model="embeddinggemma", base_url="http://localhost:11434",
                               client_kwargs={"timeout": 600})
    assert vectors.embed_query("retry") == [1.0, 0.0]
