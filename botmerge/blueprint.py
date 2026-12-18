"""Compile a small publication-specific prompt. Only trusted templates supply instructions."""

from hashlib import sha256

from .inference import PROMPTS, Profile

VERSION = 1


def compile_prompt(profile: dict) -> dict:
    validated = Profile.model_validate(profile)
    context = {
        "domain": validated.domain.model_dump(exclude_defaults=True),
        "terms": {term.entity: term.meaning for term in validated.terminology},
        "tasks": [j.task[:160] for j in validated.journeys],
        "topics": list(dict.fromkeys(f.topic for f in validated.facts)),
    }
    # Grants and their descriptions are always resolved via the current MCP registry.
    return {
        "version": VERSION,
        "templates": {
            name: sha256((PROMPTS / f"{name}.txt").read_bytes()).hexdigest()
            for name in ("profile", "mapping", "chat")
        },
        "context": {key: value for key, value in context.items() if value},
    }
