"""
backend/app/cli/train_ml.py
Interfaz CLI aislada para ejecutar el pipeline batch de LightGBM fuera del proceso HTTP del POS.
No activa timers ni modifica recursos Cloud.

Uso:
    python -m app.cli.train_ml
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
from pathlib import Path
import sys
import tempfile
from typing import Iterator, Optional

from app.core.database import DatabaseUnavailableError
from app.ml.pipeline import run_ml_pipeline


@contextlib.contextmanager
def _batch_lock(lock_path: Path) -> Iterator[None]:
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a+b") as stream:
        try:
            if os.name == "nt":
                import msvcrt

                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise RuntimeError("Ya existe un proceso batch de entrenamiento ML en ejecución.") from None
        yield


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.cli.train_ml",
        description="Ejecución batch aislada del motor predictivo LightGBM.",
    )
    parser.add_argument(
        "--lock-file",
        type=Path,
        default=Path(tempfile.gettempdir()) / "minimarket-ml-batch.lock",
        help="Archivo de exclusión mutua local.",
    )
    args = parser.parse_args(argv)

    try:
        with _batch_lock(args.lock_file):
            result = run_ml_pipeline(allow_synthetic=False)
    except DatabaseUnavailableError as exc:
        sys.stderr.write(f"ERROR PostgreSQL no disponible: {exc.public_message}\n")
        return 4
    except RuntimeError as exc:
        sys.stderr.write(f"ERROR ejecución batch ML: {exc}\n")
        return 3

    print(json.dumps(result, ensure_ascii=False))
    return 0 if result.get("status") == "success" else 3


if __name__ == "__main__":
    raise SystemExit(main())
