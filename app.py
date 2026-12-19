import os
from flask import Flask, jsonify, send_from_directory

ROOT = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(ROOT, "static")
app = Flask(__name__, static_folder=STATIC)

@app.get("/")
def home():
    return send_from_directory(STATIC, "index.html")

@app.get("/manifest.json")
def manifest():
    return send_from_directory(STATIC, "manifest.json", mimetype="application/manifest+json")

@app.get("/sw.js")
def service_worker():
    response = send_from_directory(STATIC, "sw.js", mimetype="application/javascript")
    response.headers["Service-Worker-Allowed"] = "/"
    response.headers["Cache-Control"] = "no-cache"
    return response

@app.get("/api/health")
def health():
    return jsonify({"ok": True, "mode": "manual-free", "paid_apis": False})

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "10000")))
