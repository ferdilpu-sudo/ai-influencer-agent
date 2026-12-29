"""Pemeriksaan teknis dan penyiapan berkas. Tanpa LLM, tanpa biaya."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

from PIL import Image, ImageOps, ImageStat, UnidentifiedImageError

from ..agent.config import QualityConfig
from ..providers.local_motion import run_ffmpeg

SIZES = {"4:5": (1080, 1350), "9:16": (1080, 1920), "1:1": (1080, 1080)}


def check_image(path: Path, q: QualityConfig, aspect: str) -> list[str]:
    try:
        with Image.open(path) as im:
            im.load()
            w, h = im.size
            std = max(ImageStat.Stat(im.convert("L").resize((256, 256))).stddev)
    except (UnidentifiedImageError, OSError) as e:
        return [f"gambar rusak: {e}"]
    issues, want = [], SIZES[aspect][0] / SIZES[aspect][1]
    if w < q.image.min_width * 0.75:     # sedikit di bawah target masih bisa diperbesar tanpa terlihat
        issues.append(f"lebar {w}px terlalu kecil")
    if std < q.image.min_stddev:
        issues.append("gambar nyaris polos")
    if abs(w / h - want) / want > 0.15:
        issues.append(f"rasio {w}x{h} jauh dari {aspect}")
    return issues


def finalize_image(src: Path, dest: Path, aspect: str) -> Path:
    """JPEG sRGB ukuran tepat (Instagram hanya menerima JPEG)."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(src) as im:
        ImageOps.fit(im.convert("RGB"), SIZES[aspect], Image.Resampling.LANCZOS).save(dest, "JPEG", quality=92, optimize=True)
    return dest


def probe(path: Path) -> dict:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
                       capture_output=True, text=True, timeout=60)
    if r.returncode:
        return {}
    d = json.loads(r.stdout)
    v = next((s for s in d.get("streams", []) if s["codec_type"] == "video"), None)
    a = next((s for s in d.get("streams", []) if s["codec_type"] == "audio"), None)
    if not v:
        return {}
    return {"width": v["width"], "height": v["height"], "vcodec": v["codec_name"], "pix_fmt": v.get("pix_fmt"),
            "acodec": a["codec_name"] if a else None, "seconds": float(d["format"].get("duration", 0))}


def check_video(path: Path, q: QualityConfig, final: bool) -> list[str]:
    p = probe(path)
    if not p:
        return ["video tidak bisa dibaca"]
    issues = []
    if p["seconds"] < q.video.min_seconds - 0.3 or p["seconds"] > q.video.max_seconds:
        issues.append(f"durasi {p['seconds']:.1f} detik di luar batas")
    if p["height"] <= p["width"]:
        issues.append("video tidak vertikal")
    if final:
        if (p["width"], p["height"]) != (q.video.width, q.video.height):
            issues.append(f"resolusi {p['width']}x{p['height']}")
        if p["vcodec"] != "h264" or p["acodec"] != "aac" or p["pix_fmt"] != "yuv420p":
            issues.append(f"codec {p['vcodec']}/{p['acodec']}/{p['pix_fmt']}")
    return issues


def assemble(clips: list[Path], dest: Path, q: QualityConfig, preset: str = "medium") -> Path:
    """Samakan format tiap klip lalu gabungkan. Klip tanpa audio diberi trek hening."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    args: list[str] = []
    for c in clips:
        args += ["-i", str(c)]
    chains, n, silent = [], len(clips), len(clips)
    for i, c in enumerate(clips):
        info = probe(c)
        chains.append(f"[{i}:v]scale={q.video.width}:{q.video.height}:force_original_aspect_ratio=increase,"
                      f"crop={q.video.width}:{q.video.height},setsar=1,fps=30,format=yuv420p[v{i}]")
        if info.get("acodec"):
            chains.append(f"[{i}:a]aresample=44100,aformat=channel_layouts=stereo[a{i}]")
        else:
            args += ["-f", "lavfi", "-t", f"{info['seconds']:.3f}", "-i", "anullsrc=r=44100:cl=stereo"]
            chains.append(f"[{silent}:a]anull[a{i}]")
            silent += 1
    chains.append("".join(f"[v{i}][a{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=1[v][a]")
    run_ffmpeg([*args, "-filter_complex", ";".join(chains), "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", preset,
                "-crf", "20", "-maxrate", "6M", "-bufsize", "12M", "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(dest)])
    return dest


def frames(video: Path, folder: Path, count: int = 4) -> list[Path]:
    folder.mkdir(parents=True, exist_ok=True)
    dur, out = probe(video)["seconds"], []
    for i in range(count):
        f = folder / f"{video.stem}_f{i}.jpg"
        run_ffmpeg(["-ss", f"{dur * (i + 0.5) / count:.2f}", "-i", str(video), "-frames:v", "1", "-q:v", "3", str(f)])
        out.append(f)
    return out
