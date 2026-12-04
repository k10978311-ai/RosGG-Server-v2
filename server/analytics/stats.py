"""Pure percentile helper. No I/O."""


def percentile(sorted_values, pct):
    """Nearest-rank percentile of an ascending list (pct in 0..100); None for an empty list."""
    try:
        if not sorted_values:
            return None
        if pct <= 0:
            return sorted_values[0]
        rank = -(-pct * len(sorted_values) // 100)  # ceil(pct/100 * n)
        return sorted_values[min(int(rank), len(sorted_values)) - 1]
    except (TypeError, ValueError, IndexError, ArithmeticError):
        return None
