"""One voice for everything the merchant reads: the Personality step of the challenge diagram."""

import re

from app.agents.common import TEMPLATES, TEMPLATES_PT
from app.llm.degraded import TEXT
from app.prompts import load_prompt


def test_agents_that_write_to_the_merchant_share_the_personality_prompt():
    _, voice = load_prompt("personality")
    for agent in ("knowledge", "support", "synthesizer"):
        version, text = load_prompt(agent)
        assert text.startswith(voice) and version.endswith("+personality-v1"), agent
    for agent in ("router", "verifier"):  # they classify and check; the merchant never reads them
        assert voice not in load_prompt(agent)[1]


def test_fixed_answers_follow_the_voice():
    fixed = [*TEMPLATES.values(), *TEMPLATES_PT.values()]
    fixed += [v for lang in TEXT.values() for v in lang.values() if len(v) > 20]
    greeting = re.compile(r"^(hi|hello|dear|olá|ola|oi|prezad)", re.I)
    jargon = re.compile(r"\b(agent node|tool call|passage|LLM)\b", re.I)
    for text in fixed:
        assert not greeting.match(text) and not jargon.search(text), text
        assert len(re.findall(r"[.!?](?:\s|$)", text)) <= 3, text  # short
