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

@app.get("/api/info")
def info():
    url = request.args.get("url", "")
    if not valid(url):
        return jsonify(error="Only YouTube, Instagram and Facebook links are supported."), 400
    try:
        with yt_dlp.YoutubeDL({"quiet": True, "noplaylist": True}) as ydl:
            d = ydl.extract_info(url, download=False)
    except Exception:
        return jsonify(error="Could not read this video. It may be private or unavailable."), 400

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
    opts = {"quiet": True, "noplaylist": True, "outtmpl": os.path.join(tmp, "%(title).80s.%(ext)s")}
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
    except Exception:
        shutil.rmtree(tmp, ignore_errors=True)
        return jsonify(error="Download failed."), 500

    path = os.path.join(tmp, os.listdir(tmp)[0])

    @after_this_request
    def cleanup(resp):
        shutil.rmtree(tmp, ignore_errors=True)
        return resp

    return send_file(path, as_attachment=True)

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
