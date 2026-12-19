from __future__ import annotations

import json
import os
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse


ROOT = Path(__file__).resolve().parent
JOBS_PATH = ROOT / "data" / "verified_jobs.json"
DEMO_JOBS_PATH = ROOT / "data" / "demo_jobs.json"

run_lock = threading.Lock()
run_state = {
    "status": "idle",
    "message": "Pipeline ready",
    "output_count": 0,
}


def load_jobs() -> list[dict]:
    for path in (JOBS_PATH, DEMO_JOBS_PATH):
        if not path.exists():
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(payload, list) and payload:
                return payload
        except (json.JSONDecodeError, OSError):
            continue
    return []


def run_pipeline() -> None:
    global run_state
    with run_lock:
        if run_state["status"] == "running":
            return
        run_state = {
            "status": "running",
            "message": "Discovering and verifying live listings...",
            "output_count": len(load_jobs()),
        }

    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT / "src")
    try:
        completed = subprocess.run(
            [str(ROOT / ".venv" / "Scripts" / "python.exe"), "-m", "job_pipeline"],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            timeout=600,
        )
        jobs = load_jobs()
        if completed.returncode == 0:
            run_state = {
                "status": "complete",
                "message": "Pipeline completed successfully",
                "output_count": len(jobs),
            }
        else:
            detail = (completed.stderr or completed.stdout).strip().splitlines()
            run_state = {
                "status": "error",
                "message": detail[-1][:300] if detail else "Pipeline exited with an error",
                "output_count": len(jobs),
            }
    except subprocess.TimeoutExpired:
        run_state = {
            "status": "error",
            "message": "Pipeline timed out after 10 minutes",
            "output_count": len(load_jobs()),
        }
    except Exception as exc:
        run_state = {
            "status": "error",
            "message": str(exc),
            "output_count": len(load_jobs()),
        }


class DashboardHandler(BaseHTTPRequestHandler):
    server_version = "FresherJobsDashboard/1.0"

    def send_json(self, payload: object, status: int = 200) -> None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/api/jobs":
            self.send_json(load_jobs())
            return
        if path == "/api/status":
            state = dict(run_state)
            state["output_count"] = len(load_jobs())
            self.send_json(state)
            return
        if path == "/api/run":
            thread = threading.Thread(target=run_pipeline, daemon=True)
            thread.start()
            self.send_json({"status": "started"})
            return
        if path == "/" or path == "":
            path = "/viewer.html"

        if path.startswith("/"):
            relative = path.lstrip("/")
            file_path = (ROOT / relative).resolve()
            if ROOT not in file_path.parents or not file_path.is_file():
                self.send_error(404)
                return
            content_type = "text/html" if file_path.suffix == ".html" else "application/octet-stream"
            data = file_path.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", f"{content_type}; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    def do_POST(self) -> None:
        if urlparse(self.path).path != "/api/run":
            self.send_json({"error": "Not found"}, 404)
            return
        thread = threading.Thread(target=run_pipeline, daemon=True)
        thread.start()
        self.send_json({"status": "started"}, 202)

    def log_message(self, fmt: str, *args: object) -> None:
        print("%s - - [%s] %s" % (self.address_string(), self.log_date_time_string(), fmt % args))


if __name__ == "__main__":
    host = "127.0.0.1"
    port = int(os.getenv("PORT", "8000"))
    server = ThreadingHTTPServer((host, port), DashboardHandler)
    print(f"Dashboard: http://127.0.0.1:{port}")
    print(f"API: http://127.0.0.1:{port}/api/status")
    server.serve_forever()
