import base64
import glob
import os
import re
import time
import uuid
from flask import Flask, Response, jsonify, request, send_from_directory, abort

import pdfparse
import exportpdf

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "tmp_uploads")
PDF_DIR = os.path.join(BASE_DIR, "tmp_pdfs")
os.makedirs(DATA_DIR, exist_ok=True)
os.makedirs(PDF_DIR, exist_ok=True)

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


def _cleanup_old_pdfs():
    now = time.time()
    for p in glob.glob(os.path.join(PDF_DIR, "*.pdf")):
        try:
            if now - os.path.getmtime(p) > 3600:
                os.remove(p)
        except OSError:
            pass


@app.post("/api/prepare-pdf")
def api_prepare_pdf():
    if not _check_auth():
        return jsonify(ok=False, error="unauthorized"), 403
    body = request.get_json(silent=True) or {}
    pdf_bytes = exportpdf.build(body)
    _cleanup_old_pdfs()
    token = uuid.uuid4().hex
    out_path = os.path.join(PDF_DIR, f"{token}.pdf")
    with open(out_path, "wb") as f:
        f.write(pdf_bytes)
    from datetime import datetime
    today_str = datetime.now().strftime("%Y-%m-%d")
    fname = f"제안서-담보별-비교표-{today_str}.pdf"
    return jsonify(ok=True, token=token, filename=fname)


@app.get("/api/pdf/<token>")
def api_get_pdf(token):
    if not _check_auth():
        return jsonify(ok=False, error="unauthorized"), 403
    clean = re.sub(r"[^a-f0-9]", "", token or "")
    path = os.path.join(PDF_DIR, f"{clean}.pdf")
    if not clean or not os.path.exists(path):
        return jsonify(ok=False, error="not_found"), 404
    with open(path, "rb") as f:
        pdf_bytes = f.read()
    from datetime import datetime
    from urllib.parse import quote
    today_str = datetime.now().strftime("%Y-%m-%d")
    fname = f"제안서-담보별-비교표-{today_str}.pdf"
    encoded_fname = quote(fname)
    disp = "attachment" if request.args.get("download") == "1" else "inline"
    return Response(
        pdf_bytes,
        mimetype="application/pdf",
        headers={
            "Content-Disposition": f"{disp}; filename=proposal-comparison.pdf; filename*=UTF-8''{encoded_fname}"
        },
    )


@app.get("/view-pdf/<token>")
def view_pdf(token):
    if not _check_auth():
        return "접근 권한이 없습니다.", 403
    clean = re.sub(r"[^a-f0-9]", "", token or "")
    path = os.path.join(PDF_DIR, f"{clean}.pdf")
    if not clean or not os.path.exists(path):
        return "PDF 파일이 만료되었거나 존재하지 않습니다. 계산기에서 다시 생성해 주세요.", 404
    from datetime import datetime
    today_str = datetime.now().strftime("%Y-%m-%d")
    fname = f"제안서-담보별-비교표-{today_str}.pdf"
    key = request.args.get("key", BRANCH_KEY)
    inline_url = f"/api/pdf/{clean}?key={key}"
    dl_url = f"/api/pdf/{clean}?key={key}&download=1"
    html = f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>{fname}</title>
<style>
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; background: #1e293b; color: #f8fafc; display: flex; flex-direction: column; height: 100vh; }}
  header {{ display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 12px 20px; background: #0f172a; border-bottom: 1px solid #334155; flex-shrink: 0; }}
  .title {{ font-size: 15px; font-weight: 700; color: #f8fafc; }}
  .btns {{ display: flex; gap: 10px; }}
  .btn {{ display: inline-flex; align-items: center; gap: 6px; padding: 8px 16px; border-radius: 8px; font-size: 13px; font-weight: 600; text-decoration: none; cursor: pointer; border: 1px solid #475569; background: #1e293b; color: #f8fafc; }}
  .btn.primary {{ background: #2563eb; border-color: #2563eb; color: #fff; }}
  .btn.primary:hover {{ background: #1d4ed8; }}
  .btn:hover {{ background: #334155; }}
  iframe {{ flex: 1; width: 100%; border: 0; background: #334155; }}
</style>
</head>
<body>
<header>
  <div class="title">📄 {fname}</div>
  <div class="btns">
    <a class="btn primary" href="{dl_url}" download="{fname}">💾 PDF 파일 다운로드</a>
    <button type="button" class="btn" onclick="printPdf()">🖨️ 인쇄</button>
  </div>
</header>
<iframe id="pdfFrame" src="{inline_url}"></iframe>
<script>
  function printPdf() {{
    const f = document.getElementById('pdfFrame');
    try {{
      f.contentWindow.focus();
      f.contentWindow.print();
    }} catch (e) {{
      window.print();
    }}
  }}
  // 페이지 열릴 때 자동 다운로드 시도
  window.addEventListener('DOMContentLoaded', () => {{
    const a = document.createElement('a');
    a.href = {dl_url!r};
    a.download = {fname!r};
    document.body.appendChild(a);
    a.click();
    setTimeout(() => a.remove(), 500);
  }});
</script>
</body>
</html>"""
    return Response(html, mimetype="text/html; charset=utf-8")


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8080))
    app.run(host="0.0.0.0", port=port, debug=False)
