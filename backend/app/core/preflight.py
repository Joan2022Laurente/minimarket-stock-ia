"""
backend/app/core/preflight.py
Validador de arranque de configuración del backend (código de salida 78 EX_CONFIG).
Nunca imprime valores de secretos, tokens ni DSN.
"""
from __future__ import annotations

import os
import sys
from pydantic import ValidationError

EX_CONFIG = 78


def validate_startup_environment() -> int:
    env = os.getenv("ENVIRONMENT", "production").strip()
    if env not in {"development", "test", "production"}:
        sys.stderr.write("Configuración inválida: ENVIRONMENT debe ser development, test o production.\n")
        return EX_CONFIG

    # En contenedor sin ENVIRONMENT explícito, exigir validación productiva
    os.environ["ENVIRONMENT"] = env

    try:
        from app.core.config import load_settings

        cfg = load_settings()
        if cfg.is_production and cfg.APP_DB_MODE != "postgres":
            sys.stderr.write("Configuración inválida: producción exige APP_DB_MODE=postgres.\n")
            return EX_CONFIG
    except ValidationError as exc:
        messages = []
        for err in exc.errors():
            loc = ".".join(str(part) for part in err.get("loc", ()) if part != "__root__")
            msg = err.get("msg", "valor inválido")
            messages.append(f"{loc}: {msg}" if loc else msg)
        summary = "; ".join(messages) or "parámetros de entorno rechazados."
        sys.stderr.write(f"Inicio bloqueado por configuración insegura o incompleta ({summary})\n")
        return EX_CONFIG
    except ValueError as exc:
        sys.stderr.write(f"Inicio bloqueado por configuración insegura o incompleta ({exc})\n")
        return EX_CONFIG

    return 0


if __name__ == "__main__":
    raise SystemExit(validate_startup_environment())
