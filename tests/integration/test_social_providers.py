"""Bentuk request nyata ke platform, lewat transport tiruan. Bukan bukti bahwa akun asli berfungsi."""
import json
from urllib.parse import parse_qs

import httpx2 as httpx
import pytest

from influencer.agent.errors import NotConfigured, OutcomeUnknown, ProviderError
from influencer.providers.base import PublishRequest
from influencer.providers.meta import Facebook, Instagram
from influencer.providers.tiktok import INIT, TikTok

OPT = {"base_url": "https://graph.facebook.com", "api_version": "v27.0"}


def form(r): return {k: v[0] for k, v in parse_qs(r.content.decode()).items()}


@pytest.fixture(autouse=True)
def creds(monkeypatch):
    for k, v in {"INSTAGRAM_USER_ID": "ig1", "INSTAGRAM_ACCESS_TOKEN": "igtoken99", "FACEBOOK_PAGE_ID": "pg1", "FACEBOOK_PAGE_ACCESS_TOKEN": "fbtoken99",
                 "TIKTOK_CLIENT_KEY": "ck", "TIKTOK_CLIENT_SECRET": "cs", "TIKTOK_ACCESS_TOKEN": "old", "TIKTOK_REFRESH_TOKEN": "r1"}.items():
        monkeypatch.setenv(k, v)


@pytest.fixture
def video(tmp_path):
    f = tmp_path / "v.mp4"
    f.write_bytes(b"0123456789")
    return f


def ig_server(state, publish=lambda: httpx.Response(200, json={"id": "media1"})):
    def h(r):
        p = r.url.path
        if p.endswith("content_publishing_limit"):
            return httpx.Response(200, json={"data": [{"quota_usage": state.get("used", 0), "config": {"quota_total": 100}}]})
        if p.endswith("media_publish"):
            return publish()
        if p.endswith("/ig1/media") and r.method == "POST":
            state["n"] = state.get("n", 0) + 1
            return httpx.Response(200, json={"id": f"c{state['n']}", "uri": f"https://rupload.facebook.com/ig-api-upload/v27.0/c{state['n']}"})
        if p.endswith("/media1"):
            return httpx.Response(200, json={"id": "media1", "permalink": "https://instagram.com/p/x"})
        if "rupload" in r.url.host:
            return httpx.Response(200, json={"success": True})
        state["polls"] = state.get("polls", 0) + 1
        return httpx.Response(200, json={"status_code": "FINISHED" if state["polls"] > 1 else "IN_PROGRESS"})
    return h


def test_instagram_reel(web, video):
    http, sent = web(ig_server({}))
    marks = []
    r = Instagram(http, **OPT).publish_video(PublishRequest("reel", "halo", [video]), marks.append)
    assert (r.status, r.remote_id, r.url) == ("published", "media1", "https://instagram.com/p/x") and marks == ["c1"]
    create = form(sent[1])
    assert create["media_type"] == "REELS" and create["upload_type"] == "resumable" and create["is_ai_generated"] == "true"
    up = next(x for x in sent if x.url.host == "rupload.facebook.com")
    assert up.headers["file_size"] == "10" and up.headers["offset"] == "0" and up.headers["authorization"] == "OAuth igtoken99" and up.content == b"0123456789"
    assert all("igtoken99" not in str(x.url) for x in sent)


def test_instagram_carousel_labels_parent_only(web):
    http, sent = web(ig_server({}))
    Instagram(http, **OPT).publish_post(PublishRequest("carousel", "halo", [], ["https://a/1.jpg", "https://a/2.jpg"]), lambda h: None)
    forms = [form(x) for x in sent if x.method == "POST" and x.url.path.endswith("/ig1/media")]
    assert [f.get("is_carousel_item") for f in forms] == ["true", "true", None]
    assert forms[2]["children"] == "c1,c2" and forms[2]["is_ai_generated"] == "true" and "is_ai_generated" not in forms[0]


def test_instagram_timeout_on_publish_is_unknown_and_never_resent(web, video):
    def boom(): raise httpx.ReadTimeout("putus")
    http, sent = web(ig_server({}, boom))
    with pytest.raises(OutcomeUnknown):
        Instagram(http, **OPT).publish_video(PublishRequest("reel", "halo", [video]), lambda h: None)
    assert sum(x.url.path.endswith("media_publish") for x in sent) == 1


def test_instagram_quota(web, video):
    http, sent = web(ig_server({"used": 100}))
    with pytest.raises(ProviderError, match="Kuota"):
        Instagram(http, **OPT).publish_video(PublishRequest("reel", "x", [video]), lambda h: None)
    assert len(sent) == 1


def test_instagram_reconcile_finds_post_by_caption(web):
    http, _ = web(lambda r: httpx.Response(200, json={"data": [{"id": "m9", "caption": "halo", "permalink": "u"}]} if r.url.path.endswith("/media") else {"status_code": "PUBLISHED"}))
    r = Instagram(http, **OPT).get_post_status("c1", "halo")
    assert (r.status, r.remote_id) == ("published", "m9")


def test_instagram_insights_missing_is_none(web):
    http, sent = web(lambda r: httpx.Response(200, json={"data": [{"name": "views", "values": [{"value": 50}]}, {"name": "ig_reels_avg_watch_time", "values": [{"value": 4200}]}]}
                                              if r.url.path.endswith("insights") else {"media_product_type": "REELS"}))
    m = Instagram(http, **OPT).get_analytics("m1")
    assert (m.views, m.saves, m.avg_watch_seconds) == (50, None, 4.2)


def test_facebook_photos_stay_unpublished_until_feed(web):
    ids = iter(["p1", "p2"])
    http, sent = web(lambda r: httpx.Response(200, json={"id": next(ids)} if r.url.path.endswith("photos") else {"id": "pg1_9", "permalink_url": "https://fb/9"}))
    marks = []
    r = Facebook(http, **OPT).publish_post(PublishRequest("carousel", "halo", [], ["https://a/1", "https://a/2"]), marks.append)
    assert [form(x)["published"] for x in sent[:2]] == ["false", "false"] and marks == ["feed"]
    assert json.loads(form(sent[2])["attached_media"]) == [{"media_fbid": "p1"}, {"media_fbid": "p2"}]
    assert (r.status, r.remote_id) == ("published", "pg1_9")


def test_facebook_reel(web, video):
    polls = iter(["in_progress", "published"])
    def h(r):
        if r.url.host == "rupload.facebook.com":
            return httpx.Response(200, json={"success": True})
        if r.method == "POST":
            return httpx.Response(200, json={"video_id": "v1", "upload_url": "https://rupload.facebook.com/video-upload/v27.0/v1"} if form(r)["upload_phase"] == "start" else {"success": True})
        return httpx.Response(200, json={"status": {"publishing_phase": {"publish_status": next(polls)}}, "permalink_url": "/reel/v1"})
    http, sent = web(h)
    r = Facebook(http, **OPT).publish_video(PublishRequest("reel", "halo", [video], title="t"), lambda h: None)
    assert r.status == "published" and r.url == "https://www.facebook.com/reel/v1"
    fin = form([x for x in sent if x.method == "POST"][-1])
    assert fin["upload_phase"] == "finish" and fin["video_state"] == "PUBLISHED" and fin["is_ai_generated"] == "true"


def tk(http, tmp_path, **o): return TikTok(http, tmp_path / "s" / "t.json", **o)


def test_tiktok_draft_never_claims_published(web, tmp_path, video):
    def h(r):
        if r.method == "PUT":
            return httpx.Response(201)
        if "status/fetch" in r.url.path:
            return httpx.Response(200, json={"data": {"status": "SEND_TO_USER_INBOX"}, "error": {"code": "ok"}})
        return httpx.Response(200, json={"data": {"publish_id": "p1", "upload_url": "https://open-upload.tiktokapis.com/x"}, "error": {"code": "ok"}})
    http, sent = web(h)
    r = tk(http, tmp_path).publish_video(PublishRequest("reel", "halo", [video]), lambda h: None)
    assert r.status == "awaiting_human" and sent[0].url.path == "/v2/post/publish/inbox/video/init/"
    assert json.loads(sent[0].content)["source_info"] == {"source": "FILE_UPLOAD", "video_size": 10, "chunk_size": 10, "total_chunk_count": 1}
    assert sent[1].headers["content-range"] == "bytes 0-9/10"


def test_tiktok_direct_requires_consent_and_valid_privacy(web, tmp_path, video):
    http, sent = web(lambda r: httpx.Response(200, json={"data": {"privacy_level_options": ["SELF_ONLY"]}, "error": {"code": "ok"}}))
    with pytest.raises(NotConfigured, match="owner_consent"):
        tk(http, tmp_path, mode="direct", privacy_level="PUBLIC_TO_EVERYONE")
    t = tk(http, tmp_path, mode="direct", privacy_level="PUBLIC_TO_EVERYONE", owner_consent=True)
    with pytest.raises(NotConfigured, match="tidak tersedia"):
        t.publish_video(PublishRequest("reel", "halo", [video]), lambda h: None)
    assert len(sent) == 1


def test_tiktok_direct_photo_labels_ai(web, tmp_path):
    def h(r):
        if "creator_info" in r.url.path:
            d = {"privacy_level_options": ["SELF_ONLY"], "comment_disabled": True}
        elif "status" in r.url.path:
            d = {"status": "PUBLISH_COMPLETE", "publicaly_available_post_id": [777]}
        else:
            d = {"publish_id": "p1"}
        return httpx.Response(200, json={"data": d, "error": {"code": "ok"}})
    http, sent = web(h)
    marks = []
    r = tk(http, tmp_path, mode="direct", privacy_level="SELF_ONLY", owner_consent=True).publish_post(PublishRequest("carousel", "halo", [], ["https://a/1.jpg"], "judul"), marks.append)
    body = json.loads(sent[1].content)
    assert body["post_info"]["is_aigc"] is True and body["post_info"]["disable_comment"] is True and body["media_type"] == "PHOTO"
    assert marks == [INIT, "p1"] and (r.status, r.remote_id) == ("published", "777")


def test_tiktok_refreshes_token_once_and_stores_privately(web, tmp_path):
    def h(r):
        if r.url.path.endswith("oauth/token/"):
            return httpx.Response(200, json={"access_token": "new", "refresh_token": "r2"})
        if r.headers["authorization"] == "Bearer old":
            return httpx.Response(401, json={"error": {"code": "access_token_invalid"}})
        return httpx.Response(200, json={"data": {"user": {"follower_count": 5}}, "error": {"code": "ok"}})
    http, sent = web(h)
    t = tk(http, tmp_path)
    assert t.get_followers() == 5 and len(sent) == 3
    assert json.loads(t.token_file.read_text())["refresh_token"] == "r2" and oct(t.token_file.stat().st_mode)[-3:] == "600"
