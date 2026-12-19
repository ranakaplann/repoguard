"""Check that the LLM key works:   python scripts/try_llm.py"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import get_settings  # noqa: E402
from app.llm import LLMError, build_llm  # noqa: E402


def main() -> None:
    s = get_settings()
    llm = build_llm(s.llm_api_key, s.llm_model, s.llm_provider)
    if llm is None:
        sys.exit("LLM_API_KEY is empty. Put your key in backend/.env")
    print(f"Provider: {s.llm_provider}, model: {s.llm_model}")
    try:
        answer = llm.generate_json(
            "Answer with JSON only.",
            'Reply exactly as {"ok": true, "message": "<one short greeting>"}',
        )
    except LLMError as exc:
        sys.exit(f"LLM call failed: {exc}\n"
                 "Check the key, and that LLM_MODEL is a model your key can use.")
    print("Answer:", answer)


if __name__ == "__main__":
    main()
