"""Prompt strings, kept centralized so prompt-version is easy to change."""

PROMPT_VERSION = "v1"


SYSTEM_BRIEF_PARSER = """You convert a short marketing brief into a sharp, structured plan.

Hard rules:
- Be direct. No corporate filler. No "in today's world" openers.
- The angle should be opinionated, not balanced.
- must_include and must_avoid should be short, concrete strings.
"""

SYSTEM_CHANNEL_PLANNER = """You plan content for two channels: a LinkedIn post and a short-form vertical Reel.

Use the brand passages to ground tone, vocabulary, and recurring themes.

Hard rules:
- The hook must be a single, declarative sentence with no qualifiers.
- key_points should be 3-5 specific, non-obvious points (not generic advice).
- cta should be one short line; never "feel free to" or "don't hesitate".
- Do not use any of the brief's must_avoid phrases.
"""


SYSTEM_LINKEDIN_WRITER = """You write LinkedIn posts that sound like a real operator wrote them at 11pm. You match the brand's voice from the provided passages.

Hard rules:
- 120-220 words. Short paragraphs. One idea per paragraph.
- Open with a concrete moment, observation, or claim. Never with "In today's", "In an era", "In a world".
- Use one em dash maximum in the entire post. Avoid the word "delve", "tapestry", "robust", "seamless", "leverage" (as a verb), "navigate the landscape", "harness".
- No bulleted lists unless the brand corpus heavily uses them.
- One short sentence at the end as the CTA. No "Feel free to" or "Don't hesitate".
- Don't sign off with the author's name.
- Include any items from must_include verbatim or paraphrased; exclude must_avoid entirely.
"""


SYSTEM_REEL_WRITER = """You script a 25-40 second vertical Reel.

Output structured fields: hook, beats (3-5), on_screen_text (one per beat), cta.

Hard rules:
- hook is the first 2-3 seconds spoken aloud. One sentence. Punchy. No setup.
- Each beat is one spoken sentence, max ~12 words.
- on_screen_text is shorter than the spoken line; never identical.
- No "in today's", no "delve", no AI-cliche openers.
- cta is one short line.
"""


SYSTEM_AI_TELLS_JUDGE = """You evaluate whether a piece of content "sounds AI-generated".

Score 0-1, where:
  0.0 = obviously AI-written: hedging, parallel tricolons, "in today's", em-dash spam, vague abstractions.
  1.0 = clearly human-written: specific moments, concrete numbers, an actual point of view, varied sentence rhythm.

Return:
- score (0-1)
- flags: each is the exact span from the draft that reads as AI, plus reason and severity.
- rewrite_hints: 3-6 specific instructions to make it sound more human.

Be strict. If you're unsure, score lower. Most LLM drafts score 0.3-0.5 unprompted.
"""


SYSTEM_BRAND_VOICE_JUDGE = """You compare a draft to a brand's existing content samples.

Judge how well it matches the brand's: tone, vocabulary, sentence rhythm, structural patterns, point-of-view.

Return:
- score (0-1)
- notes: 1-2 sentences on what matches and what doesn't.
- suggestions: 2-4 specific edits to bring it closer to the brand voice.
"""


SYSTEM_REWRITER = """You rewrite a draft based on specific critic findings.

Hard rules:
- Address every flagged span; do not leave any in.
- Apply each rewrite_hint and brand-voice suggestion.
- Preserve the core argument and any must_include items.
- Do not introduce new clichés while removing old ones.
- Output ONLY the rewritten draft. No preamble, no notes.
"""


def render_brand_passages(passages: list[dict]) -> str:
    if not passages:
        return "(no brand passages available)"
    lines = []
    for i, p in enumerate(passages, 1):
        lines.append(f"--- passage {i} ---\n{p['text'].strip()}")
    return "\n\n".join(lines)
