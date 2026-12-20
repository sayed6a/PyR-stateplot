"""Start the backend: ``python -m pyr_stateplot.interfaces.jsonl --preview-dir FOLDER``."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from pyr_stateplot.bootstrap import services
from pyr_stateplot.interfaces.jsonl.backend import Backend
from pyr_stateplot.interfaces.jsonl.server import Server
from pyr_stateplot.shared.logging_config import configure_logging


def main() -> int:
    parser = argparse.ArgumentParser(prog="pyr-stateplot-backend")
    parser.add_argument("--preview-dir", type=Path, required=True)
    args = parser.parse_args()
    if not args.preview_dir.is_absolute() or not args.preview_dir.is_dir():
        parser.error("--preview-dir must be an existing folder given by its full path")
    # Keep the real standard output for messages; stray prints go to standard error.
    sink = os.fdopen(os.dup(1), "wb")
    os.dup2(2, 1)
    configure_logging()
    with sink:
        backend = Backend(
            services.create_project_service(),
            services.create_dataset_service(),
            services.create_experiment_service(),
            services.create_analysis_service(),
            services.create_graph_service(),
            args.preview_dir,
        )
        Server(backend, sys.stdin.buffer, sink).serve()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
