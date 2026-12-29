"""TikTok Content Posting API + Display API.

mode draft : unggah ke inbox kreator, status awaiting_human sampai manusia menekan Post.
mode direct: terbit langsung; butuh owner_consent, privacy_level, dan aplikasi yang lolos audit untuk publik.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from ..agent.errors import NotConfigured, OutcomeUnknown, ProviderError
from .base import Metrics, PostResult, PublishRequest, SocialProvider
from .http import Http
from .meta import _env

API = "https://open.tiktokapis.com/v2"
MAX_SINGLE_CHUNK = 64 * 1024 * 1024
INIT = "init-tanpa-id"


class TikTok(SocialProvider):
    platform = "tiktok"
    needs_public_url = frozenset({"image", "carousel"})   # foto hanya PULL_FROM_URL dari domain terverifikasi

    def __init__(self, http: Http, token_file: Path, mode: str = "draft", privacy_level: str = "", owner_consent: bool = False):
        if mode not in {"draft", "direct"}:
            raise NotConfigured("tiktok.options.mode harus draft atau direct")
        if mode == "direct" and not (owner_consent and privacy_level):
            raise NotConfigured("TikTok direct butuh owner_consent: true dan privacy_level yang dipilih manusia")
        self.http, self.token_file, self.mode, self.privacy = http, token_file, mode, privacy_level

    # --- token (access token berumur ~24 jam; refresh token bisa berganti) ---
    def _token(self) -> str:
        if self.token_file.exists():
            return json.loads(self.token_file.read_text())["access_token"]
        return _env("TIKTOK_ACCESS_TOKEN")

    def _refresh(self) -> None:
        saved = json.loads(self.token_file.read_text()) if self.token_file.exists() else {}
        r = self.http.json("POST", f"{API}/oauth/token/", data={
            "client_key": _env("TIKTOK_CLIENT_KEY"), "client_secret": _env("TIKTOK_CLIENT_SECRET"),
            "grant_type": "refresh_token", "refresh_token": saved.get("refresh_token") or _env("TIKTOK_REFRESH_TOKEN")})
        if not r.get("access_token"):
            raise NotConfigured(f"Refresh token TikTok gagal: {r.get('error')}")
        self.token_file.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.token_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump({"access_token": r["access_token"],
                       "refresh_token": r.get("refresh_token") or saved.get("refresh_token") or _env("TIKTOK_REFRESH_TOKEN")}, f)

    def _call(self, method: str, path: str, body: dict | None = None, once_only=False, **params) -> dict[str, Any]:
        def go():
            return self.http.json(method, f"{API}/{path}", json=body, params=params, once_only=once_only,
                                  headers={"Authorization": f"Bearer {self._token()}"})
        try:
            r = go()
        except NotConfigured:       # 401 berarti ditolak, jadi aman diulang setelah refresh
            self._refresh()
            r = go()
        err = r.get("error") or {}
        if err.get("code") not in (None, "ok"):
            e = ProviderError(f"TikTok {err.get('code')}: {err.get('message')}", retryable=err.get("code") == "rate_limit_exceeded")
            e.rejected = once_only
            raise e
        return r.get("data") or {}

    # --- publikasi ---
    def _post_info(self, title_key: str, caption: str) -> dict[str, Any]:
        info = self._call("POST", "post/publish/creator_info/query/")
        if self.privacy not in info.get("privacy_level_options", []):
            raise NotConfigured(f"privacy_level {self.privacy} tidak tersedia; pilihan: {info.get('privacy_level_options')}")
        return {title_key: caption, "privacy_level": self.privacy, "disable_comment": bool(info.get("comment_disabled")),
                "brand_content_toggle": False, "brand_organic_toggle": False, "is_aigc": True}

    def _started(self, data: dict, mark) -> str:
        pid = data.get("publish_id")
        if not pid:
            raise OutcomeUnknown("TikTok tidak mengembalikan publish_id")
        mark(pid)
        return pid

    def publish_post(self, req: PublishRequest, mark) -> PostResult:
        info = self._post_info("description", req.caption) if self.mode == "direct" else {"description": req.caption}
        info["title"] = req.title[:90]
        mark(INIT)
        d = self._call("POST", "post/publish/content/init/", {
            "post_info": info, "post_mode": "DIRECT_POST" if self.mode == "direct" else "MEDIA_UPLOAD", "media_type": "PHOTO",
            "source_info": {"source": "PULL_FROM_URL", "photo_images": req.urls, "photo_cover_index": 0}}, once_only=True)
        return self.get_post_status(self._started(d, mark))

    def publish_video(self, req: PublishRequest, mark) -> PostResult:
        size = req.media[0].stat().st_size
        if size > MAX_SINGLE_CHUNK:
            raise ProviderError(f"Video {size / 1e6:.0f} MB melebihi batas satu potongan 64 MB")
        body: dict[str, Any] = {"source_info": {"source": "FILE_UPLOAD", "video_size": size, "chunk_size": size, "total_chunk_count": 1}}
        path = "post/publish/inbox/video/init/"
        if self.mode == "direct":
            body["post_info"], path = self._post_info("title", req.caption), "post/publish/video/init/"
        d = self._call("POST", path, body)      # init saja belum menerbitkan: videonya belum ada
        pid = self._started(d, mark)
        self.http.send("PUT", d["upload_url"], once_only=True, content=req.media[0].read_bytes(), headers={
            "Content-Type": "video/mp4", "Content-Range": f"bytes 0-{size - 1}/{size}"})
        return self.get_post_status(pid)

    def get_post_status(self, handle: str, caption: str = "") -> PostResult:
        if handle == INIT:
            return PostResult("unknown", detail="terputus saat init; periksa akun TikTok secara manual")
        d = self._call("POST", "post/publish/status/fetch/", {"publish_id": handle})
        st, ids = d.get("status"), d.get("publicaly_available_post_id") or []   # ejaan resmi dari TikTok
        if st == "PUBLISH_COMPLETE":
            return PostResult("published", str(ids[0]) if ids else None, None, "" if ids else "belum/ tidak publik")
        if st == "SEND_TO_USER_INBOX":
            return PostResult("awaiting_human", detail="buka notifikasi TikTok untuk menyelesaikan posting")
        if st == "FAILED":
            return PostResult("failed", detail=str(d.get("fail_reason")))
        return PostResult("processing", detail=str(st))

    # --- analitik (scope video.list, user.info.stats) ---
    def get_analytics(self, remote_id: str) -> Metrics:
        d = self._call("POST", "video/query/", {"filters": {"video_ids": [remote_id]}},
                       fields="id,share_url,view_count,like_count,comment_count,share_count")
        if not d.get("videos"):
            raise ProviderError("Video TikTok tidak ditemukan")
        v = d["videos"][0]
        return Metrics(v.get("view_count"), None, v.get("like_count"), v.get("comment_count"), v.get("share_count"), raw=v)

    def get_followers(self) -> int | None:
        return (self._call("GET", "user/info/", fields="follower_count").get("user") or {}).get("follower_count")
