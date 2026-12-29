"""Riset lewat web search Claude. Tidak ada scraping; TikTok/Instagram tidak menyediakan API tren umum."""
from __future__ import annotations

from typing import Any

from .base import ResearchProvider


class ClaudeWebResearch(ResearchProvider):
    key = "claude_web"

    def __init__(self, llm):
        self.llm = llm

    def _ask(self, question: str, n: int) -> dict[str, Any]:
        notes, sources = self.llm.web_research("research", question, n)
        return {"notes": notes, "sources": sources}

    def search_trends(self, niche, max_searches):
        return self._ask(f"Cari tren konten media sosial (Instagram, Facebook, TikTok) yang sedang naik 30 hari terakhir untuk niche: {niche}. "
                         "Sertakan topik, format, hashtag, kebutuhan audiens, dan URL sumber tiap temuan.", max_searches)

    def search_competitors(self, handles, niche, max_searches):
        who = ", ".join(handles) or "kreator menonjol di niche ini"
        return self._ask(f"Amati pola konten {who} untuk niche {niche}: format, ritme, hook, celah yang belum digarap. "
                         "Hanya informasi publik, dengan URL sumber.", max_searches)

    def analyze_content(self, topic, max_searches):
        return self._ask(f"Mengapa konten bertema '{topic}' menarik audiens? Sebutkan pola yang bisa dipelajari tanpa meniru.", max_searches)
