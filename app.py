"""GrabVid muxing backend (own implementation, ytdown-style job flow).

POST /jobs {url, height} -> {job_id}
GET  /jobs/<id> -> {status: queued|running|done|failed, progress, error}
GET  /jobs/<id>/file -> merged MP4 (video+audio) download
GET  /health

yt-dlp extracts, ffmpeg merges. Files expire after 2 hours.
Allowlisted platforms only, no cookies, public videos only.
Deploy: Render free web service (Docker) — see README.md.
"""
import os, re, threading, time, uuid, subprocess, json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

ALLOWED = re.compile(r"^https://(www\.|m\.|music\.)?(youtube\.com|youtu\.be|instagram\.com|facebook\.com|fb\.watch|tiktok\.com|x\.com|twitter\.com)/", re.I)
JOBS = {}
JOB_DIR = "/tmp/grabvid-jobs"
os.makedirs(JOB_DIR, exist_ok=True)
MAX_HEIGHTS = {144, 240, 360, 480, 720, 1080}
sem = threading.Semaphore(2)  # free tier is tiny; queue the rest

def run_job(job_id, url, height):
    job = JOBS[job_id]
    with sem:
        job["status"] = "running"
        out = os.path.join(JOB_DIR, job_id + ".mp4")
        fmt = (f"bv*[height<={height}][ext=mp4]+ba[ext=m4a]/"
               f"bv*[height<={height}]+ba/b[height<={height}]/b")
        cmd = ["yt-dlp", "--no-playlist", "--no-warnings",
               "--extractor-args", "youtube:player_client=android_vr,visionos,web",
               "--retries", "3", "--fragment-retries", "3", "-f", fmt,
               "--merge-output-format", "mp4", "--newline",
               "--progress-template", "PROGRESS %(progress._percent_str)s",
               "-o", out, url]
        try:
            p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            deadline = time.time() + 600
            for line in p.stdout:
                if time.time() > deadline:
                    p.kill(); raise TimeoutError("job timed out")
                m = re.search(r"PROGRESS\s+([\d.]+)%", line)
                if m: job["progress"] = float(m.group(1))
                job["log"] = line.strip()[-200:]
            if p.wait() != 0 or not os.path.exists(out):
                raise RuntimeError(job.get("log") or "yt-dlp failed")
            job.update(status="done", progress=100, file=out,
                       size=os.path.getsize(out), expires=time.time() + 7200)
        except Exception as e:
            job.update(status="failed", error=str(e)[:300])

def cleanup():
    while True:
        time.sleep(600)
        now = time.time()
        for jid, j in list(JOBS.items()):
            if j.get("expires", now + 1) < now:
                try: os.remove(j.get("file", ""))
                except OSError: pass
                JOBS.pop(jid, None)

class H(BaseHTTPRequestHandler):
    def _json(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Access-Control-Allow-Origin", "https://grabvid-app.vercel.app")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers(); self.wfile.write(body)
    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "https://grabvid-app.vercel.app")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()
    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/health": return self._json(200, {"ok": True})
        m = re.match(r"^/jobs/([a-f0-9]{32})(/file)?$", path)
        if not m or m.group(1) not in JOBS: return self._json(404, {"ok": False})
        job = JOBS[m.group(1)]
        if m.group(2):
            if job["status"] != "done": return self._json(409, {"ok": False, "status": job["status"]})
            data = open(job["file"], "rb")
            self.send_response(200)
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Content-Disposition", 'attachment; filename="grabvid.mp4"')
            self.send_header("Content-Length", str(job["size"]))
            self.end_headers()
            while chunk := data.read(1 << 20): self.wfile.write(chunk)
            return
        return self._json(200, {k: job.get(k) for k in ("status", "progress", "error", "size")})
    def do_POST(self):
        if urlparse(self.path).path != "/jobs": return self._json(404, {"ok": False})
        try:
            body = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length", 0)), 4096)))
            url, height = str(body["url"]), int(body.get("height", 720))
        except Exception: return self._json(400, {"ok": False, "error": "bad request"})
        if not ALLOWED.match(url) or height not in MAX_HEIGHTS:
            return self._json(400, {"ok": False, "error": "unsupported url or height"})
        job_id = uuid.uuid4().hex
        JOBS[job_id] = {"status": "queued", "progress": 0}
        threading.Thread(target=run_job, args=(job_id, url, height), daemon=True).start()
        return self._json(202, {"ok": True, "job_id": job_id})
    def log_message(self, *a): pass

if __name__ == "__main__":
    threading.Thread(target=cleanup, daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0", int(os.environ.get("PORT", 7860))), H).serve_forever()
