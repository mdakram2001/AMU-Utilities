import json
import logging
from pathlib import Path
from secrets import compare_digest
from threading import Lock
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Request
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field, HttpUrl

from chatamu.config.settings import settings
from chatamu.core.crawler import crawl_website
from chatamu.core.rag import ask_question
from chatamu.core.vector_store import index_documents, client

router = APIRouter(include_in_schema=False)
templates = Jinja2Templates(directory="templates")
manifest = Path(settings.CHROMA_DB_PATH) / "active.json"
lock = Lock()
status = {"message": ""}


def hide_admin_path(record):
    if isinstance(record.args, tuple) and len(record.args) == 5:
        host, method, path, version, code = record.args
        if str(path).startswith("/admin/"):
            record.args = (host, method, "/admin/[hidden]", version, code)
    return True


logging.getLogger("uvicorn.access").addFilter(hide_admin_path)


def active():
    return json.loads(manifest.read_text()) if manifest.exists() else {}


def authorize(password):
    secret = settings.CHATAMU_ADMIN_PASSWORD
    if not secret or not compare_digest(password.encode(), secret.encode()):
        raise HTTPException(404)


def admin(x_admin_password: str = Header("")):
    authorize(x_admin_password)


@router.get("/admin/{password}")
def dashboard(request: Request, password: str):
    authorize(password)
    return templates.TemplateResponse(request=request, name="chat_amu.html", context={"admin": True},
                                      headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})


@router.get("/chat")
@router.get("/chat-amu")
def chat(request: Request):
    return templates.TemplateResponse(request=request, name="chat_amu.html")


@router.get("/chat/health")
@router.get("/chat-amu/health")
def health():
    return {"ready": bool(active() and settings.OPENROUTER_API_KEY)}


@router.get("/chat/manage", dependencies=[Depends(admin)])
def progress():
    return {**active(), **status, "busy": lock.locked(), "configured": bool(settings.OPENROUTER_API_KEY)}


class ImportRequest(BaseModel):
    mode: Literal["main", "additional"]
    url: HttpUrl


def build(url, single):
    try:
        old = active()
        docs, failed = crawl_website(url, single=single)
        if not docs:
            status["message"] = "No readable content found. Check the public URL and try again."
            return
        status["message"] = "Indexing content…"
        name = old["name"] if single else "chatamu_" + uuid4().hex
        count = index_documents(name, docs)
        if not single:
            temp = manifest.with_suffix(".tmp")
            temp.write_text(json.dumps({"name": name, "website": url}))
            temp.replace(manifest)
            if old:
                client().delete_collection(old["name"])
        status["message"] = f"Indexed {len(docs)} source(s) in {count} chunks. Skipped {failed}."
    except Exception as exc:
        logging.error("ChatAMU indexing error %s", type(exc).__name__)
        status["message"] = "Indexing failed. Check model availability and database access."
    finally:
        lock.release()


@router.post("/chat/manage", dependencies=[Depends(admin)], status_code=202)
def start(payload: ImportRequest, tasks: BackgroundTasks):
    single = payload.mode == "additional"
    if single and not active():
        raise HTTPException(409, "Index the main website first.")
    if not lock.acquire(blocking=False):
        raise HTTPException(409, "An import is already running.")
    status["message"] = "Reading page…" if single else "Crawling website…"
    tasks.add_task(build, str(payload.url), single)
    return status


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=1500, pattern=r"\S")


@router.post("/chat/ask")
def ask(payload: Question):
    current = active()
    if not current or not settings.OPENROUTER_API_KEY:
        raise HTTPException(503, "ChatAMU is awaiting setup.")
    try:
        return ask_question(current["name"], payload.question)
    except Exception as exc:
        logging.error("ChatAMU answer error %s", type(exc).__name__)
        raise HTTPException(502, "Unable to answer right now. Please try again later.") from exc
