"""Check the model gateway settings:  uv run python -m app.check_llm

Sends one small, made-up request per configured profile and reports whether the reply
matched the expected JSON schema. Never prints the API key or any user data.
"""

import asyncio
import sys
import time

from pydantic import BaseModel

from app.core.config import get_settings
from app.services import llm


class _Plan(BaseModel):
    title: str
    steps: list[str]


async def _check(profile: llm.Profile) -> bool:
    started = time.monotonic()
    try:
        reply = await llm.complete_json(
            profile,
            "You plan short days out. Give a title and exactly three short steps.",
            "A rainy afternoon in an imaginary town called Exampleton.",
            _Plan,
        )
    except llm.LLMError as exc:
        cause = exc.__cause__
        detail = f" ({type(cause).__name__}: {cause})" if cause else ""
        print(f"  {profile}: FAILED — {exc}{detail}")
        return False
    secs = time.monotonic() - started
    print(f"  {profile}: OK in {secs:.1f}s — “{reply.title}”, {len(reply.steps)} steps")
    return True


async def main() -> int:
    s = get_settings()
    if not llm.is_configured("general"):
        print("No model configured. Set LLM_BASE_URL and LLM_MODEL_GENERAL in backend/.env.")
        return 1
    print(f"Endpoint: {s.llm_base_url}")
    general, fast = s.llm_model_general or "(fast)", s.llm_model_fast or "(general)"
    print(f"Models:   general={general}  fast={fast}")
    print(f"API key:  {'set' if s.llm_api_key else 'not set'}")
    ok = await _check("general")
    if s.llm_model_fast and s.llm_model_fast != s.llm_model_general:
        ok = await _check("fast") and ok
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
