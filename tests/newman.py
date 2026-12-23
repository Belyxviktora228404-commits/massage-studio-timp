"""Запуск коллекции через Newman без записи секретов и полных ответов."""
import json
from pathlib import Path
import subprocess
from threading import Thread

from werkzeug.serving import make_server

from .sandbox import sandbox


def main():
    with sandbox() as app, make_server("127.0.0.1", 0, app) as http:
        server = Thread(target=http.serve_forever, daemon=True)
        server.start()
        try:
            settings = {"password": app.config["DEMO_PASSWORD"],
                        "baseUrl": f"http://127.0.0.1:{http.server_port}"}
            subprocess.run(["node", "run.cjs"], cwd=Path(__file__).parent,
                           input=json.dumps(settings), text=True, timeout=90, check=True)
        finally:
            http.shutdown()
            server.join()


if __name__ == "__main__":
    main()
