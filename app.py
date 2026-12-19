from __future__ import annotations
import base64, io, json, os, re
from html.parser import HTMLParser
from urllib.parse import urlparse, urljoin
import requests
from dotenv import load_dotenv
from flask import Flask, jsonify, request, send_from_directory
from openai import OpenAI
from PIL import Image, ImageOps

load_dotenv()
ROOT = os.path.dirname(os.path.abspath(__file__))
app = Flask(__name__, static_folder=os.path.join(ROOT, "static"))
app.config["MAX_CONTENT_LENGTH"] = int(os.getenv("MAX_UPLOAD_MB", "35")) * 1024 * 1024
API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
MODEL = os.getenv("OPENAI_MODEL", "gpt-4.1").strip()
TAVILY_KEY = os.getenv("TAVILY_API_KEY", "").strip()
ai = OpenAI(api_key=API_KEY) if API_KEY else None

BOARDS = {
    "Pearson Edexcel": {
        "domains": ["qualifications.pearson.com"],
        "finder": "https://qualifications.pearson.com/en/support/support-topics/exams/past-papers.html"
    },
    "Cambridge International": {
        "domains": ["cambridgeinternational.org", "cie.org.uk"],
        "finder": "https://www.cambridgeinternational.org/programmes-and-qualifications/"
    },
    "AQA": {
        "domains": ["aqa.org.uk", "filestore.aqa.org.uk"],
        "finder": "https://www.aqa.org.uk/past-papers-and-mark-schemes-finder"
    }
}

def err(message, code=400):
    return jsonify({"status":"ERROR","error":message}), code

def image_data(file):
    raw = file.read()
    if not raw:
        raise ValueError("An uploaded photo is empty.")
    im = ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert("RGB")
    im.thumbnail((2600, 2600))
    out = io.BytesIO()
    im.save(out, format="JPEG", quality=90, optimize=True)
    return "image/jpeg", base64.b64encode(out.getvalue()).decode()

def parse_response(res):
    raw = getattr(res, "output_text", "") or ""
    try:
        return json.loads(raw)
    except Exception:
        m = re.search(r"\{.*\}", raw, re.S)
        if m:
            return json.loads(m.group(0))
        raise ValueError("The AI response could not be read. Please try again.")

def official_url(url, domains):
    host = (urlparse(url).hostname or "").lower()
    return any(host == d or host.endswith("." + d) for d in domains)

class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.items = []
    def handle_starttag(self, tag, attrs):
        if tag == "a":
            href = dict(attrs).get("href", "")
            if href:
                self.items.append(href)

def find_scheme(identity):
    board = identity.get("exam_board", "")
    cfg = BOARDS.get(board)
    if not cfg or not TAVILY_KEY:
        return None, []
    terms = [identity.get("qualification"), identity.get("subject"), identity.get("paper_code"),
             identity.get("component"), identity.get("exam_series"), identity.get("year"), "mark scheme PDF"]
    query = " ".join(str(x) for x in terms if x)
    try:
        sr = requests.post("https://api.tavily.com/search", json={
            "api_key": TAVILY_KEY, "query": query, "search_depth": "advanced",
            "max_results": 8, "include_domains": cfg["domains"]
        }, timeout=20)
        sr.raise_for_status()
        candidates = []
        for item in sr.json().get("results", []):
            url = item.get("url", "")
            title = item.get("title", "")
            if not official_url(url, cfg["domains"]):
                continue
            if "mark scheme" not in (title + " " + item.get("content", "")).lower() and not url.lower().split("?")[0].endswith(".pdf"):
                continue
            candidates.append({"title": title or "Official mark scheme", "url": url, "snippet": item.get("content", "")[:500]})
        for c in candidates:
            urls = [c["url"]]
            if not c["url"].lower().split("?")[0].endswith(".pdf"):
                page = requests.get(c["url"], timeout=15, headers={"User-Agent":"PaperMark/1.0"})
                if official_url(page.url, cfg["domains"]):
                    parser = Links()
                    parser.feed(page.text[:1500000])
                    urls += [urljoin(c["url"], h) for h in parser.items if h.lower().split("?")[0].endswith(".pdf")]
            for u in urls:
                if not official_url(u, cfg["domains"]):
                    continue
                resp = requests.get(u, timeout=20, headers={"User-Agent":"PaperMark/1.0"})
                if not official_url(resp.url, cfg["domains"]) or not resp.content.startswith(b"%PDF"):
                    continue
                if len(resp.content) <= 20 * 1024 * 1024:
                    c["pdf_bytes"] = resp.content
                    c["url"] = u
                    return c, candidates
        return None, candidates
    except Exception as exc:
        app.logger.warning("Official mark-scheme search failed: %s", exc)
        return None, []

def identify(images, cover, selected_board):
    content = [{"type":"input_text","text":
        "Identify this exact exam paper from the uploaded question and answer photographs. Read exam board, qualification, subject, paper code, component, exam series and year. Do not guess. Return JSON keys: exam_board, qualification, subject, paper_code, component, exam_series, year, question_numbers (array), confidence (0-1), needs_front_cover (boolean), missing_details (array)."
    }]
    for index, (mime, data) in enumerate(images, 1):
        content += [{"type":"input_text","text":"Student question/answer photo " + str(index)},
                    {"type":"input_image","image_url":"data:"+mime+";base64,"+data}]
    if cover:
        mime, data = cover
        content += [{"type":"input_text","text":"Front cover of the exam paper."},
                    {"type":"input_image","image_url":"data:"+mime+";base64,"+data}]
    if selected_board and selected_board != "Auto-detect":
        content.append({"type":"input_text","text":"Student selected exam board: "+selected_board+". Verify against the page."})
    res = ai.responses.create(model=MODEL, input=[{"role":"user","content":content}],
                              text={"format":{"type":"json_object"}})
    ident = parse_response(res)
    b = str(ident.get("exam_board","")).lower()
    if "edexcel" in b or "pearson" in b: ident["exam_board"] = "Pearson Edexcel"
    elif "cambridge" in b or b == "cie": ident["exam_board"] = "Cambridge International"
    elif "aqa" in b: ident["exam_board"] = "AQA"
    else: ident["exam_board"] = "Unknown"
    return ident

def mark(images, identity, scheme_file=None, found=None):
    content = [{"type":"input_text","text":
        "Act as a careful GCSE/IGCSE/A-level examiner. Mark ONLY against the attached official mark scheme. First verify exact exam board, qualification, subject, paper/component, session and year. If it does not match exactly or cannot be verified, return status NEEDS_INFO and award zero marks. Never invent marking points or use remembered answers. Apply method marks, follow-through, alternatives and units exactly as instructed. Read handwriting carefully; flag illegible content. Return JSON only with keys: status (MARKED or NEEDS_INFO), identification, scheme_verification (matched, reason, scheme_title, scheme_url), questions (question_number, awarded, available, parts: part_label, awarded, available, marks_awarded array, marks_missed array, examiner_feedback, model_answer), total_awarded, total_available, strengths, improvements, examiner_summary, overall_model_answer, confidence_note."
    }, {"type":"input_text","text":"Detected paper identity to verify against the attached mark scheme: "+json.dumps(identity, ensure_ascii=False)}]
    for index,(mime,data) in enumerate(images,1):
        content += [{"type":"input_text","text":"Student answer photo "+str(index)},
                    {"type":"input_image","image_url":"data:"+mime+";base64,"+data}]
    file_id = None
    try:
        if scheme_file and scheme_file.filename:
            raw = scheme_file.read()
            if not raw.startswith(b"%PDF"):
                raise ValueError("The mark scheme must be a PDF.")
            uploaded = ai.files.create(file=(scheme_file.filename, raw), purpose="user_data")
            file_id = uploaded.id
        elif found and found.get("pdf_bytes"):
            uploaded = ai.files.create(file=("official-mark-scheme.pdf", found["pdf_bytes"]), purpose="user_data")
            file_id = uploaded.id
        if not file_id:
            return {"status":"NEEDS_INFO","identification":identity,
                    "message":"I could not verify and retrieve the exact official mark scheme. Please upload the matching PDF.",
                    "requested_upload":"markscheme","scheme_links":[{"title":identity.get("exam_board","Official")+" official past-paper finder","url":BOARDS.get(identity.get("exam_board"),{}).get("finder","")}]}
        content += [{"type":"input_file","file_id":file_id},
                    {"type":"input_text","text":"Check this exact mark scheme before awarding any marks."}]
        res = ai.responses.create(model=MODEL,input=[{"role":"user","content":content}],
                                  text={"format":{"type":"json_object"}})
        out = parse_response(res)
        out.setdefault("identification",identity)
        matched = out.get("scheme_verification",{}).get("matched") is True
        if out.get("status") != "MARKED" or not matched:
            out["status"] = "NEEDS_INFO"
        else:
            total = float(out.get("total_available",0) or 0)
            awarded = float(out.get("total_awarded",0) or 0)
            if total <= 0 or awarded < 0 or awarded > total:
                out["status"] = "NEEDS_INFO"
                out["scheme_verification"]["reason"] = "The score totals could not be validated."
            elif scheme_file and scheme_file.filename:
                out["scheme_source"] = {"type":"uploaded","title":scheme_file.filename}
            else:
                out["scheme_source"] = {"type":"official_auto_retrieval","title":found.get("title"),"url":found.get("url")}
        return out
    finally:
        if file_id:
            try: ai.files.delete(file_id)
            except Exception: pass

@app.get("/")
def home():
    return send_from_directory(app.static_folder,"index.html")

@app.get("/manifest.json")
def manifest():
    return send_from_directory(app.static_folder,"manifest.json",mimetype="application/manifest+json")

@app.get("/sw.js")
def sw():
    r = send_from_directory(app.static_folder,"sw.js",mimetype="application/javascript")
    r.headers["Service-Worker-Allowed"] = "/"
    r.headers["Cache-Control"] = "no-cache"
    return r

@app.get("/api/health")
def health():
    return jsonify({"ok":True,"ai_ready":bool(ai),"automatic_scheme_search":bool(TAVILY_KEY),
                    "model":MODEL if ai else None,"boards":list(BOARDS)})

@app.post("/api/mark")
def api_mark():
    if not ai:
        return err("AI marking is not configured. The site owner must add OPENAI_API_KEY on the server.",503)
    files = request.files.getlist("questions")
    if not files:
        return err("Upload at least one photograph showing the question and your written answer.")
    try:
        images = [image_data(f) for f in files]
        if sum(len(d)*3//4 for _,d in images) > 28*1024*1024:
            return err("Your photos are too large. Upload fewer or smaller images.",413)
        cover_file = request.files.get("cover")
        cover = image_data(cover_file) if cover_file and cover_file.filename else None
        scheme = request.files.get("markscheme")
        identity = identify(images,cover,request.form.get("exam_board","Auto-detect"))
        board = identity.get("exam_board","Unknown")
        complete = bool(identity.get("subject") and (identity.get("paper_code") or identity.get("component"))
                        and identity.get("year") and board in BOARDS)
        if (identity.get("needs_front_cover") or not complete) and not cover and not (scheme and scheme.filename):
            return jsonify({"status":"NEEDS_INFO","identification":identity,
                            "message":"I couldn't identify the exact paper. Please take a photo of its front cover showing the exam board, subject, paper code and exam session.",
                            "requested_upload":"front_cover",
                            "scheme_links":[{"title":b,"url":v["finder"]} for b,v in BOARDS.items()]})
        found, candidates = (None, [])
        if not (scheme and scheme.filename) and complete:
            found, candidates = find_scheme(identity)
        out = mark(images,identity,scheme,found)
        if out.get("status") == "NEEDS_INFO":
            out["scheme_candidates"] = [{k:v for k,v in x.items() if k != "pdf_bytes"} for x in candidates]
            out["scheme_search_configured"] = bool(TAVILY_KEY)
        return jsonify(out)
    except ValueError as exc:
        return err(str(exc),400)
    except Exception as exc:
        app.logger.exception("Marking error")
        return err("Marking failed. Check the server API configuration and try again. "+str(exc)[:220],502)

@app.errorhandler(413)
def too_large(_):
    return err("Upload too large. Try fewer or smaller photos.",413)

if __name__ == "__main__":
    app.run(host="0.0.0.0",port=int(os.getenv("PORT","10000")))
