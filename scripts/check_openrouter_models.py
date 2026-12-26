"""Time the free OpenRouter models with live calls and list the three fastest."""

import time

from tools.openrouter import generate_content, list_models
from tools.printer import printer as pr

TEST_PROMPT = "Say 'hi'"
SYSTEM_INSTRUCTION = "Be brief."


def check_models() -> None:
    """Test all free OpenRouter models for responsiveness with a 10s timeout."""
    free_models = list_models(free_only=True)
    if not free_models:
        pr.amber("No free models found or API error.")
        return

    pr.yellow_title(f"Testing {len(free_models)} free models for responsiveness")

    results: list[tuple[str, float]] = []
    for model in free_models:
        pr.green(model)
        pr.bip()
        start = time.time()
        try:
            # Using a tight timeout to find truly responsive ones
            generate_content(
                contents=TEST_PROMPT,
                system_instruction=SYSTEM_INSTRUCTION,
                model=model,
                timeout=10,
            )
        except Exception:
            # generate_content logs the error itself; skip this model
            pr.no("failed")
            continue
        results.append((model, time.time() - start))
        pr.yes("ok")

    pr.yellow_title("Top 3 most responsive models")
    results.sort(key=lambda x: x[1])
    for i, (model, duration) in enumerate(results[:3], 1):
        pr.white(f"{i}. {model}: {duration:.2f}s")

    pr.white("To update the test models, edit test_models in tools/ai_models.json")


if __name__ == "__main__":
    check_models()
