"""Video gratis: gerak kamera pelan di atas foto yang sudah lolos QC, lewat ffmpeg."""
from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

from ..agent.errors import ProviderError
from .base import Job, VideoProvider, VideoRequest


def run_ffmpeg(args: list[str], timeout: int = 600) -> None:
    try:
        r = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args],
                           capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError as e:
        raise ProviderError("ffmpeg tidak terpasang") from e
    except subprocess.TimeoutExpired as e:
        raise ProviderError("ffmpeg melewati batas waktu") from e
    if r.returncode:
        raise ProviderError(f"ffmpeg gagal: {r.stderr[-500:]}")


class LocalMotion(VideoProvider):
    key = "local_motion"
    capabilities = {"text_to_video": False, "async": False, "audio": False, "note": "hanya gerak kamera, subjek diam"}

    def __init__(self, preset: str = "veryfast"):
        self.preset = preset

    def estimate(self, req: VideoRequest) -> float:
        return 0.0

    def generate_video(self, req: VideoRequest) -> Job:
        raise ProviderError("local_motion tidak mendukung text-to-video")

    def check_status(self, job_id: str) -> Job:
        return Job(job_id, "failed", error="local_motion selalu sinkron")

    def image_to_video(self, req: VideoRequest) -> Job:
        frames = req.seconds * 30
        zoom = (f"scale=2160:3840:force_original_aspect_ratio=increase,crop=2160:3840,"
                f"zoompan=z='1+0.10*on/{frames}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=1080x1920:fps=30")
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "o.mp4"
            run_ffmpeg(["-i", str(req.image), "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo", "-vf", zoom,
                        "-t", str(req.seconds), "-c:v", "libx264", "-preset", self.preset, "-pix_fmt", "yuv420p", "-c:a", "aac", str(out)])
            return Job("local", "done", data=out.read_bytes())
