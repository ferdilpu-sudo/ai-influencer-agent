"""Instagram & Facebook Page lewat Graph API resmi.

Endpoint dan nama parameter dicocokkan dengan SDK resmi facebook_business 27.0.2 dan dokumentasi Meta.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from ..agent.errors import NotConfigured, OutcomeUnknown, ProviderError
from .base import Metrics, PostResult, PublishRequest, SocialProvider
from .http import Http


def _env(name: str) -> str:
    v = os.environ.get(name, "").strip()
    if not v:
        raise NotConfigured(f"{name} belum diisi")
    return v


class _Graph:
    token_env: str

    def __init__(self, http: Http, base_url: str, api_version: str, poll_seconds: float = 20, poll_timeout: float = 600):
        self.http, self.version = http, api_version
        self.base = f"{base_url.rstrip('/')}/{api_version}"
        self.poll_seconds, self.poll_timeout = poll_seconds, poll_timeout

    def _auth(self, scheme="Bearer") -> dict[str, str]:
        return {"Authorization": f"{scheme} {_env(self.token_env)}"}   # token di header, bukan URL

    def get(self, path: str, **params) -> dict[str, Any]:
        return self.http.json("GET", f"{self.base}/{path}", params=params, headers=self._auth())

    def post(self, path: str, once_only=False, **data) -> dict[str, Any]:
        form = {k: json.dumps(v) if isinstance(v, (bool, list, dict)) else str(v) for k, v in data.items() if v is not None}
        return self.http.json("POST", f"{self.base}/{path}", data=form, headers=self._auth(), once_only=once_only)

    def upload(self, url: str, file: Path) -> None:
        if not url.startswith("https://rupload.facebook.com/"):
            raise ProviderError("URL unggahan Meta tidak dikenal")
        self.http.send("POST", url, content=file.read_bytes(),
                       headers={**self._auth("OAuth"), "offset": "0", "file_size": str(file.stat().st_size)})


class Instagram(_Graph, SocialProvider):
    platform, token_env = "instagram", "INSTAGRAM_ACCESS_TOKEN"
    needs_public_url = frozenset({"image", "carousel"})

    @property
    def uid(self) -> str:
        return _env("INSTAGRAM_USER_ID")

    def _quota(self) -> None:
        rows = self.get(f"{self.uid}/content_publishing_limit", fields="quota_usage,config").get("data") or [{}]
        used, total = rows[0].get("quota_usage", 0), (rows[0].get("config") or {}).get("quota_total", 50)
        if used >= total:
            raise ProviderError(f"Kuota publikasi Instagram habis ({used}/{total} per 24 jam)", retryable=True)

    def _wait(self, container: str) -> None:
        waited = 0.0
        while True:
            r = self.get(container, fields="status_code,status")
            code = r.get("status_code")
            if code == "FINISHED":
                return
            if code in {"ERROR", "EXPIRED"}:
                raise ProviderError(f"Container Instagram {code}: {r.get('status')}")
            if waited >= self.poll_timeout:
                raise ProviderError("Container Instagram terlalu lama diproses", retryable=True)
            self.http.clock.sleep(self.poll_seconds)
            waited += self.poll_seconds

    def _publish(self, container: str, mark) -> PostResult:
        self._wait(container)
        mark(container)
        media_id = self.post(f"{self.uid}/media_publish", once_only=True, creation_id=container).get("id")
        if not media_id:
            raise OutcomeUnknown("media_publish tidak mengembalikan id")
        return self._verified(media_id)

    def _verified(self, media_id: str) -> PostResult:
        try:
            url = self.get(media_id, fields="id,permalink").get("permalink")
        except ProviderError as e:   # sudah terbit, hanya permalink yang gagal dibaca
            return PostResult("published", media_id, None, f"permalink belum terbaca: {e}")
        return PostResult("published", media_id, url)

    def publish_post(self, req: PublishRequest, mark) -> PostResult:
        self._quota()
        if req.format == "image":
            c = self.post(f"{self.uid}/media", image_url=req.urls[0], caption=req.caption, is_ai_generated=True)["id"]
            return self._publish(c, mark)
        children = []
        for u in req.urls:
            child = self.post(f"{self.uid}/media", image_url=u, is_carousel_item=True)["id"]
            self._wait(child)
            children.append(child)
        c = self.post(f"{self.uid}/media", media_type="CAROUSEL", children=",".join(children),
                      caption=req.caption, is_ai_generated=True)["id"]
        return self._publish(c, mark)

    def publish_video(self, req: PublishRequest, mark) -> PostResult:
        self._quota()
        r = self.post(f"{self.uid}/media", media_type="REELS", upload_type="resumable", caption=req.caption,
                      share_to_feed=True, is_ai_generated=True)
        self.upload(r.get("uri") or f"https://rupload.facebook.com/ig-api-upload/{self.version}/{r['id']}", req.media[0])
        return self._publish(r["id"], mark)

    def get_post_status(self, handle: str, caption: str = "") -> PostResult:
        code = self.get(handle, fields="status_code").get("status_code")
        if code == "PUBLISHED":
            for m in self.get(f"{self.uid}/media", fields="id,caption,permalink", limit=25).get("data", []):
                if caption and (m.get("caption") or "").strip() == caption.strip():
                    return PostResult("published", m["id"], m.get("permalink"))
            return PostResult("published", None, None, "terbit, tetapi media tidak ditemukan lewat caption")
        if code in {"ERROR", "EXPIRED"}:
            return PostResult("failed", detail=f"container {code}")
        return PostResult("unknown", detail=f"container {code}")

    def get_analytics(self, remote_id: str) -> Metrics:
        kind = self.get(remote_id, fields="media_product_type").get("media_product_type")
        names = "views,reach,likes,comments,shares,saved" + (",ig_reels_avg_watch_time" if kind == "REELS" else "")
        rows = self.get(f"{remote_id}/insights", metric=names).get("data", [])
        v = {r["name"]: (r["values"][0].get("value") if r.get("values") else (r.get("total_value") or {}).get("value")) for r in rows}
        watch = v.get("ig_reels_avg_watch_time")
        return Metrics(v.get("views"), v.get("reach"), v.get("likes"), v.get("comments"), v.get("shares"), v.get("saved"),
                       watch / 1000 if watch is not None else None, {"insights": rows})

    def get_followers(self) -> int | None:
        return self.get(self.uid, fields="followers_count").get("followers_count")


class Facebook(_Graph, SocialProvider):
    platform, token_env = "facebook", "FACEBOOK_PAGE_ACCESS_TOKEN"
    needs_public_url = frozenset({"image", "carousel"})

    @property
    def page(self) -> str:
        return _env("FACEBOOK_PAGE_ID")

    def publish_post(self, req: PublishRequest, mark) -> PostResult:
        # Foto diunggah tak terbit dulu; hanya /feed yang membuat posting terlihat.
        ids = [self.post(f"{self.page}/photos", url=u, published=False)["id"] for u in req.urls]
        mark("feed")
        post_id = self.post(f"{self.page}/feed", once_only=True, message=req.caption,
                            attached_media=[{"media_fbid": i} for i in ids]).get("id")
        if not post_id:
            raise OutcomeUnknown("feed tidak mengembalikan id")
        try:
            url = self.get(post_id, fields="permalink_url").get("permalink_url")
        except ProviderError:
            url = None
        return PostResult("published", post_id, url)

    def publish_video(self, req: PublishRequest, mark) -> PostResult:
        r = self.post(f"{self.page}/video_reels", upload_phase="start")
        vid = r["video_id"]
        self.upload(r["upload_url"], req.media[0])
        mark(f"video:{vid}")
        self.post(f"{self.page}/video_reels", once_only=True, upload_phase="finish", video_id=vid, video_state="PUBLISHED",
                  description=req.caption, title=req.title[:250] or None, is_ai_generated=True)
        waited = 0.0
        while True:
            res = self.get_post_status(f"video:{vid}")
            if res.status != "processing" or waited >= self.poll_timeout:
                return res
            self.http.clock.sleep(self.poll_seconds)
            waited += self.poll_seconds

    def get_post_status(self, handle: str, caption: str = "") -> PostResult:
        if handle.startswith("video:"):
            vid = handle[6:]
            r = self.get(vid, fields="status,permalink_url")
            st = r.get("status") or {}
            pub = st.get("publishing_phase") or {}
            url = r.get("permalink_url")
            if url and url.startswith("/"):
                url = "https://www.facebook.com" + url
            if pub.get("publish_status") == "published" or (pub.get("status") == "complete" and st.get("video_status") == "ready"):
                return PostResult("published", vid, url)
            if st.get("video_status") == "error" or "error" in {pub.get("status"), (st.get("processing_phase") or {}).get("status")}:
                return PostResult("failed", detail=str(st)[:500])
            return PostResult("processing", vid, detail=str(st)[:500])
        for p in self.get(f"{self.page}/posts", fields="id,message,permalink_url", limit=25).get("data", []):
            if caption and (p.get("message") or "").strip() == caption.strip():
                return PostResult("published", p["id"], p.get("permalink_url"))
        return PostResult("unknown", detail="posting tidak ditemukan di 25 terakhir")

    def get_analytics(self, remote_id: str) -> Metrics:
        is_video = "_" not in remote_id
        fields = "comments.summary(total_count).limit(0)," + (
            "likes.summary(total_count).limit(0)" if is_video else "reactions.summary(total_count).limit(0),shares")
        base = self.get(remote_id, fields=fields)
        total = lambda k: ((base.get(k) or {}).get("summary") or {}).get("total_count")
        try:   # nama metrik Page sering berubah: simpan mentah, jangan gagalkan sisanya
            rows = (self.get(f"{remote_id}/video_insights") if is_video else
                    self.get(f"{remote_id}/insights", metric="post_media_view,post_total_media_view_unique")).get("data", [])
        except NotConfigured:
            raise
        except ProviderError as e:
            rows = [{"name": "_error", "values": [{"value": str(e)[:300]}]}]
        v = {r["name"]: (r.get("values") or [{}])[0].get("value") for r in rows}
        pick = lambda *ns: next((v[n] for n in ns if isinstance(v.get(n), int)), None)
        return Metrics(views=pick("post_media_view", "fb_reels_total_plays", "blue_reels_play_count", "total_video_views"),
                       reach=pick("post_total_media_view_unique", "post_impressions_unique"),
                       likes=total("likes" if is_video else "reactions"), comments=total("comments"),
                       shares=None if is_video else (base.get("shares") or {}).get("count", 0), raw={"fields": base, "insights": rows})

    def get_followers(self) -> int | None:
        return self.get(self.page, fields="followers_count").get("followers_count")
