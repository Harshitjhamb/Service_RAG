"""Runs all services in one container (see Dockerfile). If one stops, all stop, and the host starts them again."""
import gc
import os
import signal
import subprocess
import sys

PORTS = {"api-gateway": 8000, "document-service": 8001, "tree-service": 8002, "query-service": 8003,
         "chat-service": 8004, "storage-service": 8005, "cache-service": 8006, "settings-service": 8007}


def load_libraries():
    """Loaded once, before the services split off, so that they share the memory"""
    import fastapi, httpx, openai, pymupdf, socketio, tiktoken, uvicorn  # noqa: E401, F401
    gc.freeze()  # cleaning up would touch this memory, and then each service needs its own copy


def start(folder: str, port: int) -> int:
    pid = os.fork()
    if pid == 0:
        import uvicorn
        os.chdir(folder)
        sys.path[0] = os.getcwd()
        uvicorn.run("main:app", port=port)
        sys.exit()
    return pid


def main():
    for folder in ("uploads", "storage", "settings"):
        os.makedirs(f"/data/{folder}", exist_ok=True)
    for folder, port in PORTS.items():
        os.environ[f"{folder.split('-')[0].upper()}_SERVICE_URL"] = f"http://127.0.0.1:{port}"
    os.environ.setdefault("ALLOWED_ORIGINS", os.getenv("RENDER_EXTERNAL_URL", ""))

    load_libraries()
    running = {start(folder, port) for folder, port in PORTS.items()}
    # The host ends HTTPS and sends visitors to this one port
    address = {"DOMAIN": f":{os.getenv('PORT', '10000')}", "GATEWAY": "127.0.0.1:8000", "CHAT": "127.0.0.1:8004"}
    caddy = subprocess.Popen(["caddy", "run", "--config", "frontend/Caddyfile"], env={**os.environ, **address})
    running.add(caddy.pid)

    def stop(*_):
        for pid in running:
            os.kill(pid, signal.SIGTERM)

    signal.signal(signal.SIGTERM, stop)
    running.remove(os.wait()[0])  # waits until the first one stops
    stop()
    while running:
        running.remove(os.wait()[0])
    sys.exit(1)


if __name__ == "__main__":  # the tree service can start helper processes, which load this file again
    main()
