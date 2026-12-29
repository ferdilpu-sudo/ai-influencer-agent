# Skill

`skills/<nama>/SKILL.md` dibaca dua pihak: agen Python memakai isinya sebagai instruksi LLM, dan Claude Code menemukannya lewat tautan di `.claude/skills/`. Mengubah file itu langsung mengubah perilaku agen.

| Brief | Skill | Kode |
|---|---|---|
| Master | influencer-director | `agent/director.py`, `decision_engine/policy.py` |
| 01 | research | `skillset/research.py` |
| 02 | strategy | `skillset/strategy.py` |
| 03 | personality | `skillset/personality.py` (bisa memveto ide) |
| - | ideation | `skillset/ideation.py` |
| 04 | creative-director | `skillset/creative.py` |
| 05 | image-producer | `skillset/image_producer.py` |
| 06 | video-producer | `skillset/video_producer.py` |
| 07 | publisher | `skillset/copywriter.py`, `skillset/scheduler_skill.py`, `publishing/` |
| 08 | analyst | `analytics/`, `skillset/analyst.py` |
| 09 | growth-optimizer | `skillset/growth.py` (statistik; SKILL.md menjelaskan batasnya) |
