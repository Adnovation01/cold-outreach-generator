from __future__ import annotations
import io
import json
import os
import sys
import tempfile
import threading
import time
import uuid
import zipfile
from pathlib import Path

from dotenv import load_dotenv
from flask import (Flask, Response, jsonify, redirect, render_template,
                   request, send_file, url_for)

load_dotenv()

# Ensure the src package is importable when running from project root
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024 * 1024  # 16 MB upload limit
app.secret_key = os.environ.get("FLASK_SECRET", "cold-outreach-dev-secret")

UPLOAD_DIR = Path(tempfile.gettempdir()) / "co_uploads"
OUTPUT_DIR = Path(tempfile.gettempdir()) / "co_output"
UPLOAD_DIR.mkdir(exist_ok=True)
OUTPUT_DIR.mkdir(exist_ok=True)

# In-memory job store  {job_id: job_dict}
jobs: dict[str, dict] = {}
jobs_lock = threading.Lock()

# ─────────────────────────────────────────────────────────────────────────────
# Routes
# ─────────────────────────────────────────────────────────────────────────────

@app.route("/")
def index():
    return render_template("index.html")


@app.route("/upload", methods=["POST"])
def upload():
    file = request.files.get("excel_file")
    if not file or not file.filename:
        return render_template("index.html", error="No file selected.")
    if not file.filename.lower().endswith((".xlsx", ".xls")):
        return render_template("index.html", error="Please upload an Excel file (.xlsx or .xls).")

    job_id = str(uuid.uuid4())
    upload_path = UPLOAD_DIR / f"{job_id}.xlsx"
    file.save(str(upload_path))

    from cold_outreach.errors import InputValidationError
    from cold_outreach.excel_reader import load_excel

    try:
        prospects, offer = load_excel(str(upload_path))
    except InputValidationError as e:
        upload_path.unlink(missing_ok=True)
        return render_template("index.html", errors=e.issues)

    if not prospects:
        upload_path.unlink(missing_ok=True)
        return render_template("index.html", error="No prospects found in the Prospects sheet.")

    job_output = OUTPUT_DIR / job_id
    job_output.mkdir(exist_ok=True)

    with jobs_lock:
        jobs[job_id] = {
            "status": "running",
            "prospects": prospects,
            "offer": offer,
            "events": [],
            "sequences": [],
            "errors_list": [],
            "output_dir": str(job_output),
            "excel_path": None,
            "csv_path": None,
        }

    threading.Thread(target=_run_job, args=(job_id,), daemon=True).start()
    return redirect(url_for("generating", job_id=job_id))


@app.route("/generating/<job_id>")
def generating(job_id):
    with jobs_lock:
        job = jobs.get(job_id)
    if not job:
        return redirect(url_for("index"))
    return render_template("generating.html",
                           job_id=job_id,
                           total=len(job["prospects"]),
                           prospects=job["prospects"],
                           offer=job["offer"])


@app.route("/stream/<job_id>")
def stream(job_id):
    def event_gen():
        last = 0
        while True:
            with jobs_lock:
                job = jobs.get(job_id)
            if not job:
                yield f"data: {json.dumps({'type': 'error', 'error': 'Job not found'})}\n\n"
                return
            chunk = job["events"][last:]
            for ev in chunk:
                yield f"data: {json.dumps(ev)}\n\n"
            last += len(chunk)
            if job["status"] in ("done", "error"):
                return
            time.sleep(0.4)

    return Response(event_gen(), mimetype="text/event-stream",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.route("/results/<job_id>")
def results(job_id):
    with jobs_lock:
        job = jobs.get(job_id)
    if not job:
        return redirect(url_for("index"))
    if job["status"] != "done":
        return redirect(url_for("generating", job_id=job_id))
    return render_template("results.html",
                           job_id=job_id,
                           sequences=job["sequences"],
                           errors_list=job["errors_list"],
                           offer=job["offer"])


@app.route("/download/<job_id>/excel")
def download_excel(job_id):
    with jobs_lock:
        job = jobs.get(job_id)
    if not job or not job.get("excel_path"):
        return "Not ready", 404
    return send_file(job["excel_path"], as_attachment=True, download_name="sequences.xlsx")


@app.route("/download/<job_id>/csv")
def download_csv(job_id):
    with jobs_lock:
        job = jobs.get(job_id)
    if not job or not job.get("csv_path"):
        return "Not ready", 404
    return send_file(job["csv_path"], as_attachment=True, download_name="sequences.csv")


@app.route("/download/<job_id>/markdown")
def download_markdown(job_id):
    with jobs_lock:
        job = jobs.get(job_id)
    if not job:
        return "Not ready", 404
    md_dir = Path(job["output_dir"]) / "markdown"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in sorted(md_dir.glob("*.md")):
            zf.write(f, f.name)
    buf.seek(0)
    return send_file(buf, as_attachment=True, download_name="sequences_markdown.zip",
                     mimetype="application/zip")


@app.route("/status/<job_id>")
def status(job_id):
    with jobs_lock:
        job = jobs.get(job_id)
    if not job:
        return jsonify({"status": "not_found"}), 404
    return jsonify({"status": job["status"],
                    "done": len(job["sequences"]),
                    "total": len(job["prospects"])})


# ─────────────────────────────────────────────────────────────────────────────
# Background job
# ─────────────────────────────────────────────────────────────────────────────

def _add_event(job_id: str, event: dict) -> None:
    with jobs_lock:
        jobs[job_id]["events"].append(event)


def _run_job(job_id: str) -> None:
    with jobs_lock:
        job = jobs[job_id]
    prospects = job["prospects"]
    offer = job["offer"]
    output_dir = Path(job["output_dir"])

    try:
        from cold_outreach import config
        from cold_outreach.errors import PipelineError
        from cold_outreach.models import ProspectError
        from cold_outreach.output_writer import write_csv, write_excel, write_markdown
        from cold_outreach.pipeline import SequencePipeline

        client = config.make_client()
        pipeline = SequencePipeline(client=client, offer=offer)

        sequences = []
        errors_list = []

        for i, prospect in enumerate(prospects, 1):
            _add_event(job_id, {
                "type": "progress",
                "current": i,
                "total": len(prospects),
                "name": prospect.first_name,
                "company": prospect.company_name,
                "title": prospect.job_title,
            })
            try:
                seq = pipeline.generate(prospect)
                sequences.append(seq)
                _add_event(job_id, {
                    "type": "prospect_done",
                    "name": prospect.first_name,
                    "company": prospect.company_name,
                })
            except PipelineError as e:
                errors_list.append(ProspectError(prospect=prospect, error=e))
                _add_event(job_id, {
                    "type": "prospect_error",
                    "name": prospect.first_name,
                    "company": prospect.company_name,
                    "error": str(e),
                })

        excel_path = write_excel(sequences, errors_list, output_dir)
        csv_path = write_csv(sequences, output_dir)
        write_markdown(sequences, output_dir)

        with jobs_lock:
            jobs[job_id]["status"] = "done"
            jobs[job_id]["sequences"] = sequences
            jobs[job_id]["errors_list"] = errors_list
            jobs[job_id]["excel_path"] = str(excel_path)
            jobs[job_id]["csv_path"] = str(csv_path)

        _add_event(job_id, {
            "type": "done",
            "sequences": len(sequences),
            "errors": len(errors_list),
            "job_id": job_id,
        })

    except Exception as e:
        with jobs_lock:
            jobs[job_id]["status"] = "error"
        _add_event(job_id, {"type": "fatal", "error": str(e)})


# ─────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False, threaded=True)
