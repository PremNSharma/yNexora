"""Mongo owns document visibility. Chroma is a derived index."""
import os
from uuid import uuid4

import chromadb
from langchain_text_splitters import RecursiveCharacterTextSplitter
from pymongo import MongoClient


class Store:
    def __init__(self, db, vectors, embeddings):
        self.db = db
        self.vectors = vectors
        self.embeddings = embeddings
        self.splitter = RecursiveCharacterTextSplitter(chunk_size=1100, chunk_overlap=140)

    @classmethod
    def connect(cls):
        from langchain_ollama import OllamaEmbeddings
        client = MongoClient(os.getenv("MONGO_URI", "mongodb://localhost:27017"),
                             serverSelectionTimeoutMS=5000)
        client.admin.command("ping")
        chroma = chromadb.PersistentClient(path=os.getenv("CHROMA_PATH", "./data/chroma"))
        vectors = chroma.get_or_create_collection(
            name="ynexora_embeddinggemma_v1", embedding_function=None,
            metadata={"hnsw:space": "cosine"})
        return cls(client.ynexora_local, vectors, OllamaEmbeddings(
            model="embeddinggemma", base_url=os.getenv("OLLAMA_URL", "http://localhost:11434"), client_kwargs={"timeout": 600}))

    def ingest(self, name, pages):
        uid = uuid4().hex
        chunks = [{"document_id": uid, "name": name, "page": page, "text": chunk}
                  for page, text in pages for chunk in self.splitter.split_text(text)]
        info = {"_id": uid, "name": name, "pages_with_text": len(pages),
                "chunk_count": len(chunks)}
        texts = [c["text"] for c in chunks]
        vectors = self.embeddings.embed_documents(texts)
        try:
            self.vectors.add(ids=[f"{uid}-{i}" for i in range(len(chunks))],
                             embeddings=vectors, documents=texts,
                             metadatas=[{k: v for k, v in c.items() if k != "text"}
                                        for c in chunks])
            self.db.documents.insert_one({**info, "chunks": chunks})
        except Exception:
            self.vectors.delete(where={"document_id": uid})
            raise
        return info

    def search(self, question, ids, k):
        if not ids:
            return []
        result = self.vectors.query(
            query_embeddings=[self.embeddings.embed_query(question)],
            where={"document_id": {"$in": ids}}, n_results=k,
            include=["documents", "metadatas", "distances"])
        return [dict(meta, text=text, distance=distance)
                for meta, text, distance in zip(result["metadatas"][0],
                                                result["documents"][0],
                                                result["distances"][0])]

    def read_all(self, ids):
        return [row for doc in self.db.documents.find({"_id": {"$in": ids}})
                for row in doc["chunks"]]
