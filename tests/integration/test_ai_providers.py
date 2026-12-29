import base64
import json

import httpx2 as httpx
import pytest
from PIL import Image

from influencer.agent.errors import NotConfigured, ProviderError
from influencer.agent.llm import ClaudeLLM
from influencer.agent.schemas import PersonalityOut
from influencer.providers.base import ImageRequest, VideoRequest
from influencer.providers.gemini import GeminiImage, GeminiOmniVideo


@pytest.fixture(autouse=True)
def key(monkeypatch): monkeypatch.setenv("GEMINI_API_KEY", "gk-rahasia")


@pytest.fixture
def ref(tmp_path):
    f = tmp_path / "ref.png"
    Image.new("RGB", (60, 60), "red").save(f)
    return f


def test_gemini_image(web, ref):
    http, sent = web(lambda r: httpx.Response(200, json={"id": "i1", "status": "completed", "steps": [
        {"type": "user_input", "content": [{"type": "image", "data": "eA=="}]},
        {"type": "model_output", "content": [{"type": "text", "text": "ok"}, {"type": "image", "data": base64.b64encode(b"PIX").decode()}]}]}))
    j = GeminiImage(http, "gemini-3.1-flash-image", "2K", 0.1).generate_image(ImageRequest("p", "4:5", [ref]))
    b = json.loads(sent[0].content)
    assert j.data == b"PIX" and b["input"][0]["type"] == "image" and b["input"][-1] == {"type": "text", "text": "p"}
    assert b["response_format"] == {"type": "image", "aspect_ratio": "4:5", "image_size": "2K"} and sent[0].headers["x-goog-api-key"] == "gk-rahasia"


def test_gemini_blocked_output_is_failure(web):
    http, _ = web(lambda r: httpx.Response(200, json={"id": "i", "status": "completed", "steps": []}))
    assert GeminiImage(http, "m", "1K", 0.1).generate_image(ImageRequest("p")).status == "failed"


def test_omni_video_async_and_download_host_check(web, ref, tmp_path):
    def h(r):
        if r.method == "POST":
            return httpx.Response(200, json={"id": "v1", "status": "in_progress"})
        if r.url.path.endswith("/v1"):
            return httpx.Response(200, json={"id": "v1", "status": "completed", "steps": [{"type": "model_output", "content": [
                {"type": "video", "uri": "https://generativelanguage.googleapis.com/v1beta/files/f:download"}]}]})
        return httpx.Response(200, content=b"MP4")
    http, sent = web(h)
    p = GeminiOmniVideo(http, "gemini-omni-1.2-flash", "1080p", 0.1)
    j = p.image_to_video(VideoRequest("gerak", 5, "9:16", ref))
    b = json.loads(sent[0].content)
    assert j.status == "running" and b["background"] is True and b["generation_config"]["video_config"]["task"] == "image_to_video"
    assert b["response_format"]["duration"] == "5s"
    j = p.check_status("v1")
    assert p.retrieve_result(j, tmp_path / "o.mp4").read_bytes() == b"MP4"
    j.uri = "https://jahat.example/x"
    with pytest.raises(ProviderError, match="host"):
        p.retrieve_result(j, tmp_path / "o.mp4")
    assert len(sent) == 3


def claude(app, handler):
    """SDK Anthropic asli di atas transport tiruan: membuktikan argumen diterima SDK."""
    import anthropic
    sent = []

    def rec(r):
        sent.append(json.loads(r.content))
        return handler(len(sent))
    c = anthropic.Anthropic(api_key="k", max_retries=0, http_client=anthropic.DefaultHttpxClient(transport=httpx.MockTransport(rec)))
    return ClaudeLLM(app.settings.agent.llm, app.skills, app.identity, app.budget, c), sent


def msg(content, stop="end_turn", **usage):
    return httpx.Response(200, json={"id": "m", "type": "message", "role": "assistant", "model": "claude-opus-5-6", "content": content, "stop_reason": stop,
                                     "stop_sequence": None, "usage": {"input_tokens": 1000, "output_tokens": 500, **usage}})


GOOD = json.dumps({"verdicts": [{"index": 0, "brand_consistency": 12, "veto": False, "reason": "ok"}]})


def test_claude_structured_call_cost_and_clamping(app, ref):
    llm, sent = claude(app, lambda n: msg([{"type": "text", "text": GOOD}]))
    out = llm.ask("personality", "nilai", {"ideas": []}, PersonalityOut, images=[ref])
    assert out.verdicts[0].brand_consistency == 10
    b = sent[0]
    assert b["model"] == "claude-opus-5-6" and b["fallbacks"] == "default" and "thinking" not in b and "temperature" not in b
    assert b["output_config"]["format"]["type"] == "json_schema" and b["output_config"]["effort"] == "medium"
    assert b["messages"][0]["content"][0]["type"] == "image" and "penjaga karakter" in b["system"][1]["text"] and "Nara Kirana" in b["system"][0]["text"]
    assert app.budget.summary()["hari_ini"] == pytest.approx((1000 * 4 + 500 * 20) / 1e6)


def test_claude_retries_bad_output_once_then_fails(app):
    llm, sent = claude(app, lambda n: msg([{"type": "text", "text": '{"verd'}], "max_tokens") if n == 1 else msg([{"type": "text", "text": GOOD}]))
    assert llm.ask("personality", "t", {}, PersonalityOut).verdicts and len(sent) == 2
    llm, sent = claude(app, lambda n: msg([], "refusal"))
    with pytest.raises(ProviderError, match="menolak"):
        llm.ask("personality", "t", {}, PersonalityOut)
    assert len(sent) == 1


def test_claude_auth_error_is_free(app):
    llm, _ = claude(app, lambda n: httpx.Response(401, json={"type": "error", "error": {"type": "authentication_error", "message": "x"}}))
    with pytest.raises(NotConfigured):
        llm.ask("personality", "t", {}, PersonalityOut)
    assert app.budget.summary()["hari_ini"] == 0


def test_claude_web_research_resumes_pause_turn(app):
    result = [{"type": "server_tool_use", "id": "s1", "name": "web_search", "input": {"query": "q"}},
              {"type": "web_search_tool_result", "tool_use_id": "s1", "content": [{"type": "web_search_result", "url": "https://x.id/a", "title": "a", "encrypted_content": "e", "page_age": None}]}]
    llm, sent = claude(app, lambda n: msg(result, "pause_turn", server_tool_use={"web_search_requests": 1, "web_fetch_requests": 0}) if n == 1
                       else msg([{"type": "text", "text": "temuan"}]))
    assert llm.web_research("research", "tren?", 2) == ("temuan", ["https://x.id/a"])
    assert sent[1]["messages"][1]["role"] == "assistant" and sent[0]["tools"][0]["type"] == "web_search_20260318"
    assert app.budget.summary()["hari_ini"] == pytest.approx(2 * 0.014 + 0.01)
