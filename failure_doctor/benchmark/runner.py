from __future__ import annotations

from pathlib import Path
from time import perf_counter
from typing import Any

from .loader import load_suite
from .report import write_benchmark_report
from .scoring import score_case


def run_benchmark(suite: str, out: Path) -> dict[str, Any]:
    cases = load_suite(suite)
    results = []
    for case in cases:
        started = perf_counter()
        result = score_case(case)
        result["execution_ms"] = round((perf_counter() - started) * 1000, 3)
        results.append(result)
    return write_benchmark_report(Path(out), suite, results)
