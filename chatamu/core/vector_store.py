from functools import lru_cache
from uuid import uuid4

from chatamu.config.settings import settings
from chatamu.core.text_processor import split_documents


@lru_cache
def client():
    import chromadb
    return chromadb.PersistentClient(path=settings.CHROMA_DB_PATH)


def collection(name):
    return client().get_or_create_collection(name=name, metadata={"hnsw:space": "cosine"})


def index_documents(name, documents):
    chunks = split_documents(documents)
    if not chunks:
        raise ValueError("Empty index")
    store = collection(name)
    previous = store.get(where={"source": {"$in": [d.metadata["source"] for d in documents]}},
                         include=[])["ids"]
    added = []
    try:
        for offset in range(0, len(chunks), 128):
            batch = chunks[offset:offset+128]
            ids = [uuid4().hex for _ in batch]
            added.extend(ids)
            store.add(ids=ids, documents=[d.page_content for d in batch],
                      metadatas=[d.metadata for d in batch])
    except Exception:
        if added:
            store.delete(ids=added)
        raise
    if previous:
        store.delete(ids=previous)
    return len(chunks)


def search_documents(name, question):
    store = collection(name)
    return store.query(query_texts=[question], n_results=min(5, store.count()))
