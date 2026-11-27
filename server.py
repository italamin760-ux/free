"""
Backend for the downloader. Requires: Python 3.9+, ffmpeg installed.
    pip install flask flask-cors yt-dlp
    python server.py
"""
import os, re, tempfile, shutil
from flask import Flask, request, jsonify, send_file, after_this_request
from flask_cors import CORS
import yt_dlp

app = Flask(__name__)
CORS(app)  # In production, restrict to your own domain

ALLOWED = re.compile(
    r"^https?://([\w-]+\.)?(youtube\.com|youtu\.be|instagram\.com|facebook\.com|fb\.watch)/", re.I
)

def valid(url):
    return bool(url and ALLOWED.match(url))

COOKIE_SRC = "/etc/secrets/cookies.txt"  # Render "Secret File"

def base_opts(tmp=None):
    """Common yt-dlp options: JS runtime for YouTube + optional cookies."""
    opts = {"quiet": True, "noplaylist": True, "js_runtimes": {"node": {}}}
    if os.path.exists(COOKIE_SRC):
        # copy because /etc/secrets is read-only and yt-dlp may rewrite the file
        dst = os.path.join(tmp or tempfile.gettempdir(), "cookies.txt")
        shutil.copyfile(COOKIE_SRC, dst)
        opts["cookiefile"] = dst
    return opts

def friendly(e):
    msg = str(e)
    if "not a bot" in msg or "Sign in" in msg:
        return "YouTube blocked the server (bot check). Add cookies.txt or use a different host."
    return "Error: " + re.sub(r"\x1b\[[0-9;]*m", "", msg)[-300:]

@app.get("/api/info")
def info():
    url = request.args.get("url", "")
    if not valid(url):
        return jsonify(error="Only YouTube, Instagram and Facebook links are supported."), 400
    try:
        with yt_dlp.YoutubeDL(base_opts()) as ydl:
            d = ydl.extract_info(url, download=False)
    except Exception as e:
        app.logger.error("info failed: %s", e)
        return jsonify(error=friendly(e)), 400

    heights = sorted({f["height"] for f in d.get("formats", [])
                      if f.get("height") and f.get("vcodec") != "none"}, reverse=True)
    qualities = [{"id": str(h), "label": f"{h}p (MP4)"} for h in heights[:6]]
    qualities.append({"id": "audio", "label": "Audio only (MP3)"})
    return jsonify(title=d.get("title"), thumbnail=d.get("thumbnail"),
                   uploader=d.get("uploader"), duration=d.get("duration"),
                   qualities=qualities)

@app.get("/api/download")
def download():
    url = request.args.get("url", "")
    q = request.args.get("q", "")
    if not valid(url):
        return jsonify(error="Unsupported link."), 400

    tmp = tempfile.mkdtemp()
    opts = base_opts(tmp)
    opts["outtmpl"] = os.path.join(tmp, "%(title).80s.%(ext)s")
    if q == "audio":
        opts.update(format="bestaudio/best",
                    postprocessors=[{"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "192"}])
    elif q.isdigit():
        opts.update(format=f"bestvideo[height<={q}]+bestaudio/best[height<={q}]", merge_output_format="mp4")
    else:
        opts.update(format="bestvideo+bestaudio/best", merge_output_format="mp4")

    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.download([url])
    except Exception as e:
        app.logger.error("download failed: %s", e)
        shutil.rmtree(tmp, ignore_errors=True)
        return jsonify(error=friendly(e)), 500

    files = [f for f in os.listdir(tmp) if f != "cookies.txt"]
    path = os.path.join(tmp, files[0])

    @after_this_request
    def cleanup(resp):
        shutil.rmtree(tmp, ignore_errors=True)
        return resp

    return send_file(path, as_attachment=True)

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
