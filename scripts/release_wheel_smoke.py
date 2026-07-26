from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from importlib.metadata import version
from pathlib import Path


EXPECTED_VERSION = "6.3.1"


def run_cli(*args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        [sys.executable, "-m", "failure_doctor", *args],
        cwd=cwd,
        text=True,
        encoding="utf-8",
        capture_output=True,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"failure-doctor {' '.join(args)} failed with {result.returncode}\n"
            f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
    return result


def require(path: Path) -> None:
    if not path.exists():
        raise RuntimeError(f"Expected release-smoke artifact was not created: {path}")


def main() -> int:
    installed_version = version("agent-failure-doctor")
    if installed_version != EXPECTED_VERSION:
        raise RuntimeError(
            f"Installed version is {installed_version}; expected {EXPECTED_VERSION}"
        )

    with tempfile.TemporaryDirectory(prefix="failure-doctor-release-") as tmp:
        root = Path(tmp)
        failure = root / "failure"
        project = root / "project"
        failure.mkdir()
        project.mkdir()

        (failure / "error.log").write_text(
            "TimeoutError: locator.click: Timeout waiting for selector button.old\n",
            encoding="utf-8",
        )
        (project / "flow.py").write_text('LOCATOR = "button.old"\n', encoding="utf-8")
        (project / "verify.py").write_text(
            "from pathlib import Path\n"
            "raise SystemExit(0 if 'button.new' in Path('flow.py').read_text() else 8)\n",
            encoding="utf-8",
        )

        run_cli("--help")
        run_cli("doctor", "--workspace", str(root / "workspace"), "--json")

        diagnosis = root / "diagnosis"
        run_cli("diagnose", str(failure), "--out", str(diagnosis))
        require(diagnosis / "diagnosis.json")

        heal = root / "heal"
        run_cli(
            "heal",
            str(failure),
            "--project",
            str(project),
            "--target",
            "flow.py",
            "--old-locator",
            "button.old",
            "--new-locator",
            "button.new",
            "--out",
            str(heal),
            "--test-command",
            sys.executable,
            "verify.py",
        )
        heal_report = json.loads((heal / "heal_report.json").read_text(encoding="utf-8"))
        if heal_report.get("status") != "verified":
            raise RuntimeError(f"Installed heal smoke was not verified: {heal_report}")

        benchmark = root / "benchmark"
        run_cli("bench", "--out", str(benchmark))
        benchmark_report = json.loads(
            (benchmark / "benchmark_summary.json").read_text(encoding="utf-8")
        )
        if (
            benchmark_report.get("total_cases") != 8
            or benchmark_report.get("classification_accuracy") != 1.0
            or benchmark_report.get("evidence_contract_rate") != 1.0
        ):
            raise RuntimeError(f"Installed benchmark smoke failed: {benchmark_report}")

    print(
        "release wheel smoke passed: help, doctor, diagnose, verified heal, "
        "and lite-core benchmark"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
