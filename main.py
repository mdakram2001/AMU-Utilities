import json
import os
import sys
import socket
import subprocess
import atexit
from amu_result import Student, get_result
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import Response, HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field
from typing import Optional
import base64

app = FastAPI(
    title="AMU Utilities",
    docs_url="/docs818",
    redoc_url="/redoc818",
    openapi_url="/openapi818.json",
)

# Mount static files and initialize templates
app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="templates")

FAVICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><circle cx="50" cy="50" r="46" fill="#6366f1"/><text x="50" y="58" font-size="30" font-weight="bold" fill="#ffffff" text-anchor="middle" font-family="sans-serif">AMU</text></svg>"""

@app.get("/favicon.ico", include_in_schema=False)
async def favicon():
    return Response(content=FAVICON_SVG, media_type="image/svg+xml")

# Tools & UI Routes
@app.get("/", response_class=HTMLResponse)
async def root(request: Request):
    return templates.TemplateResponse(request=request, name="index.html")

@app.get("/accenture", response_class=HTMLResponse)
async def accenture_home(request: Request):
    return templates.TemplateResponse(request=request, name="accenture_landing.html")

@app.get("/accenture/games", response_class=HTMLResponse)
async def accenture_games(request: Request):
    return templates.TemplateResponse(request=request, name="games_landing.html")

@app.get("/accenture/games/bubble-sort", response_class=HTMLResponse)
async def bubble_sort_game(request: Request):
    return templates.TemplateResponse(request=request, name="bubble_sort.html")

@app.get("/accenture/games/lock-and-key", response_class=HTMLResponse)
async def lock_and_key_game(request: Request):
    return templates.TemplateResponse(request=request, name="lock_and_key.html")

@app.get("/accenture/games/grid-path-builder", response_class=HTMLResponse)
async def grid_path_builder_game(request: Request):
    return templates.TemplateResponse(request=request, name="grid_path_builder.html")

# Streamlit integration for ChatAMU
STREAMLIT_PORT = int(os.environ.get("STREAMLIT_PORT", 8501))
_streamlit_process = None

def is_port_open(port: int, host: str = "127.0.0.1") -> bool:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(0.5)
            return s.connect_ex((host, port)) == 0
    except Exception:
        return False

def get_streamlit_command():
    for exe in [sys.executable, "python"]:
        try:
            res = subprocess.run([exe, "-m", "streamlit", "--version"], capture_output=True, timeout=2)
            if res.returncode == 0:
                return exe
        except Exception:
            continue
    return sys.executable

def ensure_streamlit_running():
    global _streamlit_process
    if is_port_open(STREAMLIT_PORT):
        return

    script_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "chat-amu.py")
    if not os.path.exists(script_path):
        return

    python_cmd = get_streamlit_command()
    cmd = [
        python_cmd,
        "-m",
        "streamlit",
        "run",
        script_path,
        "--server.port",
        str(STREAMLIT_PORT),
        "--server.headless",
        "true",
        "--server.enableCORS",
        "false",
        "--server.enableXsrfProtection",
        "false",
    ]
    try:
        _streamlit_process = subprocess.Popen(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            cwd=os.path.dirname(os.path.abspath(__file__))
        )
    except Exception as e:
        print(f"Warning: Could not start Streamlit process: {e}")

def cleanup_streamlit():
    global _streamlit_process
    if _streamlit_process and _streamlit_process.poll() is None:
        try:
            _streamlit_process.terminate()
        except Exception:
            pass

atexit.register(cleanup_streamlit)

# Backwards compatibility aliases
@app.get("/games/bubble-sort", response_class=HTMLResponse)
async def bubble_sort_legacy(request: Request):
    return templates.TemplateResponse(request=request, name="bubble_sort.html")

@app.get("/games/lock-and-key", response_class=HTMLResponse)
async def lock_and_key_legacy(request: Request):
    return templates.TemplateResponse(request=request, name="lock_and_key.html")

@app.get("/games/grid-path-builder", response_class=HTMLResponse)
async def grid_path_builder_legacy(request: Request):
    return templates.TemplateResponse(request=request, name="grid_path_builder.html")

# ChatAMU Routes
@app.get("/chat", response_class=HTMLResponse)
@app.get("/chat-amu", response_class=HTMLResponse)
async def chat_amu_page(request: Request):
    """
    Loads and renders the ChatAMU application (chat-amu.py).
    """
    ensure_streamlit_running()
    return templates.TemplateResponse(
        request=request,
        name="chat_amu.html",
        context={"port": STREAMLIT_PORT}
    )

@app.get("/chat/health")
@app.get("/chat-amu/health")
async def chat_amu_health():
    """
    Health check endpoint that verifies if Streamlit is running and starts it if needed.
    """
    ensure_streamlit_running()
    return {"ready": is_port_open(STREAMLIT_PORT), "port": STREAMLIT_PORT}

@app.get("/chat/direct", include_in_schema=False)
@app.get("/chat-amu/direct", include_in_schema=False)
async def chat_amu_direct(request: Request):
    """
    Redirects directly to the running Streamlit server.
    """
    ensure_streamlit_running()
    host = request.url.hostname or "localhost"
    return RedirectResponse(url=f"http://{host}:{STREAMLIT_PORT}", status_code=303)

@app.get('/aka818', operation_id='about_us')
async def about_us():
    """
    Returns information about AMU Utilities.
    """
    info = {
        "name": "AMU Utilities",
        "version": "1.0.0",
        "description": "An MCP Server that helps students of AMU to retrieve information easily.",
        "tools": ["get_result_pdf"],
        "author": "Md Ahmod Akram Choudhury",
        "profile": "https://www.linkedin.com/in/md-ahmod-akram-choudhury/"
    }
    return info

class ResultQuery(BaseModel):
    enrollment_no: Optional[str] = Field(None, description="Enrollment Number or Email of the student.")
    enrollment: Optional[str] = Field(None, description="Enrollment Number or Email of the student (alias).")
    password: str = Field(..., description="Password of the student for ccae-amucoe.com portal.")

@app.post('/aka819', operation_id='get_result_pdf')
async def get_result_pdf(
    payload: Optional[ResultQuery] = None,
    enrollment_no: Optional[str] = None,
    enrollment: Optional[str] = None,
    password: Optional[str] = None,
) -> dict:
    """
    Retrieve semester exam result PDF for an AMU student.
    Returns Base64-encoded PDF of the result.
    """
    enr = (payload.enrollment_no if payload and payload.enrollment_no else None) or \
          (payload.enrollment if payload and payload.enrollment else None) or \
          enrollment_no or enrollment
    pwd = (payload.password if payload and payload.password else None) or password

    if not enr or not pwd:
        raise HTTPException(
            status_code=400,
            detail="Both enrollment number (or email) and password are required."
        )

    try:
        student = Student(
            enrollment_no=enr.strip(),
            password=pwd
        )
        pdf_bytes = await get_result(student)
        encoded = base64.b64encode(pdf_bytes).decode('utf-8')

        safe_filename = enr.strip().replace('@', '_').replace('.', '_')
        return {
            "filename": f"{safe_filename}_result.pdf",
            "mime_type": "application/pdf",
            "content_base64": encoded
        }
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Server error: {str(e)}")


# Start the Server
# if __name__ == "__main__":
#     mcp.run(transport="http", host="0.0.0.0", port=8000)