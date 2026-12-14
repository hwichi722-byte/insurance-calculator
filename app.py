import base64
import os
import re
from flask import Flask, Response, jsonify, request, send_from_directory, abort

import pdfparse
import exportpdf

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "tmp_uploads")
os.makedirs(DATA_DIR, exist_ok=True)

# 디테일 지점 전용 접근 토큰 (URL 쿼리스트링 `?key=...` 또는 헤더 `X-Branch-Key`로 인증)
BRANCH_KEY = os.environ.get("BRANCH_KEY", "detail-branch-297ace58")

app = Flask(__name__, static_folder=BASE_DIR)
app.json.sort_keys = False


@app.after_request
def add_headers(response):
    # 노션(notion.so) iframe 임베드 허용
    response.headers["X-Frame-Options"] = "ALLOWALL"
    response.headers["Content-Security-Policy"] = "frame-ancestors *;"
    response.headers["Access-Control-Allow-Origin"] = "*"
    return response


def _check_auth():
    key = request.args.get("key") or request.headers.get("X-Branch-Key")
    # Referer에 key가 포함되어 있거나 쿠키/헤더 확인
    if not key:
        referer = request.headers.get("Referer", "")
        if f"key={BRANCH_KEY}" in referer:
            return True
    return key == BRANCH_KEY


def _safe_path(upload_id: str) -> str:
    clean = re.sub(r"[^a-zA-Z0-9_-]", "", upload_id or "tmp")[:64]
    return os.path.join(DATA_DIR, f"upload_{clean}.pdf")


@app.get("/")
def index():
    if not _check_auth():
        return (
            """<!DOCTYPE html>
<html lang="ko">
<head><meta charset="utf-8"><title>접근 제한</title>
<style>
body { font-family: -apple-system, sans-serif; display: flex; align-items: center; justify-content: center; height: 100vh; margin: 0; background: #f8fafc; color: #334155; }
.card { background: white; padding: 32px; border-radius: 12px; box-shadow: 0 4px 12px rgba(0,0,0,0.06); text-align: center; max-width: 400px; }
h2 { color: #0f172a; margin-top: 0; }
p { font-size: 14px; line-height: 1.6; color: #64748b; }
</style>
</head>
<body>
<div class="card">
<h2>🔒 디테일 지점 전용 서비스</h2>
<p>이 서비스는 <strong>어센틱금융그룹 디테일 지점</strong> 노션 페이지를 통해서만 이용하실 수 있습니다.</p>
</div>
</body>
</html>""",
            403,
            {"Content-Type": "text/html; charset=utf-8"},
        )
    return send_from_directory(BASE_DIR, "index.html")


@app.get("/api/load")
def load():
    if not _check_auth():
        return jsonify(ok=False, error="unauthorized"), 403
    return jsonify(ok=True, has_backend=True, cloud=True)


@app.post("/api/upload-chunk")
def upload_chunk():
    if not _check_auth():
        return jsonify(ok=False, error="unauthorized"), 403
    body = request.get_json(silent=True) or {}
    upload_id = body.get("upload_id", "")
    chunk_index = int(body.get("chunk_index", 0))
    data_b64 = body.get("data_b64", "")
    if not upload_id or not data_b64:
        return jsonify(ok=False, error="missing_params"), 400
    path = _safe_path(upload_id)
    raw = base64.b64decode(data_b64)
    mode = "wb" if chunk_index == 0 else "ab"
    with open(path, mode) as f:
        f.write(raw)
    return jsonify(ok=True, bytes_written=len(raw))


@app.post("/api/parse-pdf")
def parse_pdf():
    if not _check_auth():
        return jsonify(ok=False, error="unauthorized"), 403
    import pymupdf

    body = request.get_json(silent=True) or {}
    upload_id = body.get("upload_id", "")
    filename = body.get("filename", "제안서.pdf")
    path = _safe_path(upload_id)
    if not os.path.exists(path):
        return jsonify(ok=False, error="file_not_found"), 404

    try:
        doc = pymupdf.open(path)
        pages = [page.get_text("text") for i, page in enumerate(doc) if i < 40]
        doc.close()
    finally:
        try:
            os.remove(path)
        except OSError:
            pass

    parsed = pdfparse.parse_proposal(pages, filename)
    return jsonify(ok=True, **parsed)


@app.post("/api/export-pdf")
def api_export_pdf():
    if not _check_auth():
        return jsonify(ok=False, error="unauthorized"), 403
    import json
    from urllib.parse import quote
    body = request.get_json(silent=True)
    if body is None:
        raw_payload = request.form.get("payload", "")
        if raw_payload:
            try:
                body = json.loads(raw_payload)
            except Exception:
                body = {}
    body = body or {}
    pdf_bytes = exportpdf.build(body)
    from datetime import datetime
    today_str = datetime.now().strftime("%Y-%m-%d")
    fname = f"제안서-담보별-비교표-{today_str}.pdf"
    encoded_fname = quote(fname)
    return Response(
        pdf_bytes,
        mimetype="application/pdf",
        headers={
            "Content-Disposition": f"attachment; filename=proposal-comparison.pdf; filename*=UTF-8''{encoded_fname}"
        },
    )


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8080))
    app.run(host="0.0.0.0", port=port, debug=False)
