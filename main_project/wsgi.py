"""Production entry point.

Run:  python wsgi.py
Serves the app with waitress (works on Windows and Linux). Put a reverse proxy
(Caddy / nginx / IIS / your host's load balancer) in front to provide HTTPS,
and set BEHIND_PROXY=1 in .env.

Do NOT use `python main_app.py` in production - that is Flask's development server.
"""
import logging
import os

from waitress import serve

from main_app import app

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

if __name__ == "__main__":
    if app.debug:
        raise SystemExit("Refusing to start in production with debug enabled (set FLASK_DEBUG=0).")
    host = os.environ.get("HOST", "127.0.0.1")  # only the local reverse proxy should reach the app
    port = int(os.environ.get("PORT", "8000"))
    logging.getLogger("oceo").info("Starting oCEO on http://%s:%s", host, port)
    serve(app, host=host, port=port, threads=int(os.environ.get("WAITRESS_THREADS", "8")))
