"""Feature: core, also used by F7 (cost by step).

List prices for cost estimates (handout, Section 4.2, "Analysis row").

Estimated cost = input tokens x input price + output tokens x output price.
Prices are copied by hand from the provider's pricing page; a model that is not listed
gets the cost "unavailable" instead of a guess.
"""

PRICES_USD_PER_MILLION: dict[str, dict[str, float]] = {
    # paid tier, standard; output price includes thinking tokens
    "gemini-3.5-flash-lite": {"input": 0.30, "output": 2.50},
}
PRICE_SOURCE = (
    "Gemini Developer API pricing page (ai.google.dev/gemini-api/docs/pricing), "
    "paid tier standard, checked 2026-11-28"
)


def cost_usd(model: str | None, input_tokens: float, output_tokens: float) -> float | None:
    price = PRICES_USD_PER_MILLION.get(model or "")
    if not price:
        return None
    return (input_tokens * price["input"] + output_tokens * price["output"]) / 1_000_000
