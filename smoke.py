"""Optional live test. Uses local Ollama models and persists sample data."""
from pathlib import Path
import httpx

with httpx.Client(base_url="http://127.0.0.1:8000", timeout=1200) as api:
    print(api.get("/health").raise_for_status().json())
    ids = []
    for path in sorted(Path(__file__).with_name("examples").glob("*")):
        response = api.post("/documents", files={"file": (path.name, path.read_bytes())})
        ids.append(response.raise_for_status().json()["_id"])
    for mode, request in [
        ("search", "retry a failed read"),
        ("qa", "How many times may I retry a failed Orion read?"),
        ("summarize", "Summarize the two manuals."),
        ("analyze", "Compare Orion read retries with Atlas transient failure handling."),
        ("auto", "How long do access tokens last?"),
    ]:
        data = api.post("/tasks", json=dict(request=request, task=mode,
                                            document_ids=ids)).raise_for_status().json()
        print(mode, data)
        assert data["status"] == "ok"
        if mode == "qa":
            assert any(c["page"] == 2 and c["name"] == "gateway.txt"
                       for claim in data["claims"] for c in claim["citations"])
        assert api.get("/tasks/" + data["_id"]).raise_for_status().json()["_id"] == data["_id"]
