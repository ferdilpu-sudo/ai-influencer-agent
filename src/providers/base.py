"""Kontrak provider. Ganti layanan = tulis satu kelas baru + daftarkan di registry.py."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Literal


@dataclass
class ImageRequest:
    prompt: str
    aspect_ratio: str = "4:5"
    references: list[Path] = field(default_factory=list)


@dataclass
class VideoRequest:
    prompt: str
    seconds: int = 5
    aspect_ratio: str = "9:16"
    image: Path | None = None


@dataclass
class Job:
    id: str
    status: Literal["running", "done", "failed"]
    data: bytes | None = None
    uri: str | None = None
    error: str = ""


class MediaProvider(ABC):
    key: str
    capabilities: dict[str, Any] = {}

    @abstractmethod
    def check_status(self, job_id: str) -> Job: ...

    def retrieve_result(self, job: Job, dest: Path) -> Path:
        if job.data is None:
            raise ValueError("job tidak membawa data")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(job.data)
        return dest


class ImageProvider(MediaProvider):
    @abstractmethod
    def estimate(self, req: ImageRequest) -> float: ...
    @abstractmethod
    def generate_image(self, req: ImageRequest) -> Job: ...

    def edit_image(self, image: Path, instruction: str, aspect_ratio: str = "4:5") -> Job:
        return self.generate_image(ImageRequest(instruction, aspect_ratio, [image]))

    def generate_variations(self, req: ImageRequest, n: int) -> list[Job]:
        """Pemanggil wajib mencadangkan anggaran n x estimate()."""
        return [self.generate_image(req) for _ in range(n)]


class VideoProvider(MediaProvider):
    @abstractmethod
    def estimate(self, req: VideoRequest) -> float: ...
    @abstractmethod
    def generate_video(self, req: VideoRequest) -> Job: ...
    @abstractmethod
    def image_to_video(self, req: VideoRequest) -> Job: ...


class ResearchProvider(ABC):
    key: str

    @abstractmethod
    def search_trends(self, niche: str, max_searches: int) -> dict[str, Any]: ...
    @abstractmethod
    def search_competitors(self, handles: list[str], niche: str, max_searches: int) -> dict[str, Any]: ...
    @abstractmethod
    def analyze_content(self, topic: str, max_searches: int) -> dict[str, Any]: ...


@dataclass
class PublishRequest:
    format: Literal["image", "carousel", "reel"]
    caption: str
    media: list[Path]
    urls: list[str] = field(default_factory=list)   # URL publik, sejajar dengan media
    title: str = ""
    meta: dict[str, Any] = field(default_factory=dict)


PostState = Literal["published", "awaiting_human", "processing", "failed", "unknown"]


@dataclass
class PostResult:
    status: PostState
    remote_id: str | None = None
    url: str | None = None
    detail: str = ""


@dataclass
class Metrics:
    """None = platform tidak menyediakan."""
    views: int | None = None
    reach: int | None = None
    likes: int | None = None
    comments: int | None = None
    shares: int | None = None
    saves: int | None = None
    avg_watch_seconds: float | None = None
    raw: dict[str, Any] = field(default_factory=dict)


Mark = Callable[[str], None]


class SocialProvider(ABC):
    """`mark(handle)` WAJIB dipanggil sebelum langkah yang bisa membuat posting terbit.
    Tidak ada handle tersimpan = dijamin belum terbit = aman dicoba lagi."""
    platform: str
    needs_public_url: frozenset[str] = frozenset()   # format yang butuh URL publik

    @abstractmethod
    def publish_post(self, req: PublishRequest, mark: Mark) -> PostResult: ...
    @abstractmethod
    def publish_video(self, req: PublishRequest, mark: Mark) -> PostResult: ...
    @abstractmethod
    def get_post_status(self, handle: str, caption: str = "") -> PostResult: ...
    @abstractmethod
    def get_analytics(self, remote_id: str) -> Metrics: ...
    @abstractmethod
    def get_followers(self) -> int | None: ...

    def self_check(self) -> str:
        """Panggilan baca-saja untuk `doctor --online`."""
        return f"followers={self.get_followers()}"
