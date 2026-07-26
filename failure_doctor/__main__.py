import sys
from failure_doctor.cli import main


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--external-recorder-worker":
        from failure_doctor.console.external_recorder_worker import main as worker_main

        sys.argv.pop(1)
        raise SystemExit(worker_main())
    if len(sys.argv) == 1:
        sys.argv.extend(["console", "--open"])
    raise SystemExit(main())
