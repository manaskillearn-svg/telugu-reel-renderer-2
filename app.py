import os
import re
import uuid
import shutil
import subprocess
from pathlib import Path
from typing import Optional

import requests
import cloudinary
import cloudinary.uploader
import edge_tts
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

app = FastAPI(title="Telugu Reel Renderer", version="1.0.0")

ROOT = Path("/tmp/reel-jobs")
ROOT.mkdir(parents=True, exist_ok=True)

API_KEY = os.getenv("RENDER_API_KEY", "")
PEXELS_API_KEY = os.getenv("PEXELS_API_KEY", "")
CLOUDINARY_CLOUD_NAME = os.getenv("CLOUDINARY_CLOUD_NAME", "")
CLOUDINARY_API_KEY = os.getenv("CLOUDINARY_API_KEY", "")
CLOUDINARY_API_SECRET = os.getenv("CLOUDINARY_API_SECRET", "")
DEFAULT_VOICE = os.getenv("TTS_VOICE", "te-IN-ShrutiNeural")
MAX_SCRIPT_CHARS = int(os.getenv("MAX_SCRIPT_CHARS", "3500"))

class RenderRequest(BaseModel):
    script_telugu: str = Field(min_length=10, max_length=3500)
    visual_keywords: list[str] = Field(default_factory=lambda: ["small business", "entrepreneurship"])
    voice_style: Optional[str] = "Telugu neural"
    format: str = "9:16"
    duration: int = Field(default=40, ge=15, le=90)
    subtitles: bool = True
    voice: Optional[str] = None

def run(cmd):
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if p.returncode != 0:
        raise RuntimeError((p.stderr or p.stdout)[-5000:])
    return p.stdout.strip()

def split_sentences(text):
    text = re.sub(r"\s+", " ", text).strip()
    parts = re.split(r"(?<=[.!?।])\s+|(?<=\n)", text)
    parts = [p.strip() for p in parts if p.strip()]
    if not parts:
        parts = [text]
    # Keep subtitle chunks manageable.
    chunks = []
    for p in parts:
        while len(p) > 95:
            cut = p.rfind(" ", 0, 90)
            if cut < 30:
                cut = 90
            chunks.append(p[:cut].strip())
            p = p[cut:].strip()
        if p:
            chunks.append(p)
    return chunks[:24]

def get_duration(path):
    out = run([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", str(path)
    ])
    return max(0.5, float(out))

def fetch_photos(keywords, folder, count):
    if not PEXELS_API_KEY:
        raise RuntimeError("PEXELS_API_KEY is missing")
    query = " ".join(keywords[:4]) if keywords else "small business marketing"
    resp = requests.get(
        "https://api.pexels.com/v1/search",
        headers={"Authorization": PEXELS_API_KEY},
        params={"query": query, "per_page": max(5, min(15, count)), "orientation": "portrait"},
        timeout=30
    )
    resp.raise_for_status()
    photos = resp.json().get("photos", [])
    if not photos:
        raise RuntimeError("Pexels returned no photos for the visual keywords")
    paths = []
    for i, photo in enumerate(photos[:count]):
        src = photo.get("src", {}).get("large2x") or photo.get("src", {}).get("large")
        if not src:
            continue
        r = requests.get(src, timeout=45)
        r.raise_for_status()
        path = folder / f"visual_{i:02d}.jpg"
        path.write_bytes(r.content)
        paths.append(path)
    if not paths:
        raise RuntimeError("Could not download Pexels photos")
    return paths

def srt_time(seconds):
    ms = int(round(seconds * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02}:{m:02}:{s:02},{ms:03}"

async def synthesize(text, out_path, voice):
    communicate = edge_tts.Communicate(text, voice)
    await communicate.save(str(out_path))

async def make_video(req: RenderRequest, job: Path):
    sentences = split_sentences(req.script_telugu)
    voice = req.voice or DEFAULT_VOICE

    # Download a portrait visual for each spoken sentence.
    photos = fetch_photos(req.visual_keywords, job, min(len(sentences), 12))

    audio_files = []
    durations = []
    for i, sentence in enumerate(sentences):
        audio = job / f"voice_{i:02d}.mp3"
        await synthesize(sentence, audio, voice)
        audio_files.append(audio)
        durations.append(get_duration(audio))

    total = sum(durations)
    if total < 3:
        raise RuntimeError("Generated narration is too short")

    segment_files = []
    for i, (sentence, audio, duration) in enumerate(zip(sentences, audio_files, durations)):
        image = photos[i % len(photos)]
        srt = job / f"subtitle_{i:02d}.srt"
        safe_sentence = sentence.replace("-->", "→")
        if req.subtitles:
            srt.write_text(
                f"1\n00:00:00,000 --> {srt_time(duration)}\n{safe_sentence}\n",
                encoding="utf-8"
            )
            vf = (
                "scale=1080:1920:force_original_aspect_ratio=increase,"
                "crop=1080:1920,"
                f"subtitles='{srt.as_posix()}':"
                "force_style='FontName=Noto Sans Telugu,FontSize=22,"
                "PrimaryColour=&H00FFFFFF,OutlineColour=&H80000000,"
                "BorderStyle=1,Outline=3,Shadow=1,Alignment=2,MarginV=130'"
            )
        else:
            vf = "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920"

        segment = job / f"segment_{i:02d}.mp4"
        run([
            "ffmpeg", "-y", "-loop", "1", "-i", str(image), "-i", str(audio),
            "-t", f"{duration:.3f}", "-vf", vf,
            "-r", "30", "-c:v", "libx264", "-preset", "veryfast",
            "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k",
            "-ar", "48000", "-shortest", "-movflags", "+faststart", str(segment)
        ])
        segment_files.append(segment)

    concat_file = job / "concat.txt"
    concat_file.write_text(
        "\n".join(f"file '{p.as_posix()}'" for p in segment_files),
        encoding="utf-8"
    )
    output = job / "final_reel.mp4"
    run([
        "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_file),
        "-c", "copy", "-movflags", "+faststart", str(output)
    ])

    if not all([CLOUDINARY_CLOUD_NAME, CLOUDINARY_API_KEY, CLOUDINARY_API_SECRET]):
        raise RuntimeError("Cloudinary credentials are missing")

    cloudinary.config(
        cloud_name=CLOUDINARY_CLOUD_NAME,
        api_key=CLOUDINARY_API_KEY,
        api_secret=CLOUDINARY_API_SECRET,
        secure=True
    )
    uploaded = cloudinary.uploader.upload(
        str(output),
        resource_type="video",
        folder="telugu-reels",
        public_id=f"reel_{uuid.uuid4().hex[:12]}",
        overwrite=False
    )
    return {
        "status": "completed",
        "video_url": uploaded["secure_url"],
        "public_id": uploaded.get("public_id"),
        "duration": round(get_duration(output), 2),
        "format": "1080x1920",
        "voice": voice,
        "subtitle_chunks": len(sentences)
    }

@app.get("/health")
def health():
    return {"ok": True, "service": "telugu-reel-renderer"}

@app.post("/render")
async def render(req: RenderRequest, authorization: Optional[str] = Header(default=None)):
    if not API_KEY:
        raise HTTPException(status_code=500, detail="Renderer API key is not configured")
    if authorization != f"Bearer {API_KEY}":
        raise HTTPException(status_code=401, detail="Unauthorized")
    if len(req.script_telugu) > MAX_SCRIPT_CHARS:
        raise HTTPException(status_code=413, detail="Script too long")

    job = ROOT / uuid.uuid4().hex
    job.mkdir(parents=True, exist_ok=True)
    try:
        result = await make_video(req, job)
        return result
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))
    finally:
        shutil.rmtree(job, ignore_errors=True)
