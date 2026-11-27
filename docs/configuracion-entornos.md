# Configuración y Gobernanza de Variables de Entorno

Este documento establece la arquitectura, responsabilidad por archivo, matriz completa de variables, reglas de precedencia y procedimientos operativos para todos los entornos de **Minimarket «El Buen Vecino»**.

---

## 1. Arquitectura de archivos de entorno

El repositorio aplica **separación estricta por dominio y mínimo privilegio** para evitar archivos monolíticos que expongan credenciales administrativas o de respaldo al proceso web:

| Archivo / Ubicación | Versionado en Git | Incluido en imagen Docker | Responsabilidad única |
|---|---|---|---|
| [`.env.example`](../.env.example) | Sí (plantilla) | No (`.dockerignore`) | Orquestación general de `docker compose` (`deploy/docker-compose*.yml`), imágenes OCI, borde Caddy HTTPS, Grafana/Prometheus y variables de interpolación del servicio `backend`. |
| [`backend/.env.example`](../backend/.env.example) | Sí (plantilla) | No (`backend/.dockerignore`) | Fuente de verdad de todas las variables de `Settings` en `backend/app/core/config.py` (entorno, PostgreSQL `app_runtime`, JWT, rate limit, CORS, S3 objetos y parámetros LightGBM). |
| [`backend/.env.admin.example`](../backend/.env.admin.example) | Sí (plantilla) | No (`backend/.dockerignore`) | Variables exclusivas del CLI administrativo `python -m app.cli.bootstrap_users` (`ADMIN_DATABASE_URL` con rol `app_user_admin`). **Jamás se inyecta en Compose ni en Uvicorn.** |
| [`frontend/.env.example`](../frontend/.env.example) | Sí (plantilla) | No (`frontend/.dockerignore`) | Documenta la única variable pública opcional de build Vite (`VITE_API_BASE_URL=/api/v1`). En operación estándar con rutas relativas no se requiere crear `frontend/.env`. |
| `/etc/buenvecino/backup.env` *(host EC2)* | **Prohibido** (`*.env`) | No | Variables exclusivas de `deploy/systemd/buenvecino-backup.service` (`BACKUP_PG_SERVICE`, `PGSERVICEFILE`, `PGPASSFILE`, `BACKUP_WORK_DIR`, `BACKUP_TIMEZONE`, `AWS_REGION`, `AWS_S3_BACKUP_BUCKET`, `MONITORING_TEXTFILE_DIR`). |
| `/etc/buenvecino/probe.env` *(host EC2)* | **Prohibido** (`*.env`) | No | Variables exclusivas de `deploy/systemd/buenvecino-healthcheck.service` (`PROBE_URL`, `MONITORING_TEXTFILE_DIR`). |
| [`infra/aws/infrastructure-contract.example.json`](../infra/aws/infrastructure-contract.example.json) | Sí (plantilla) | No | Inventario declarativo no secreto de recursos AWS/DNS/Supabase/GHCR validado por `ec2-preflight.sh` (la copia `.local.json` está excluida en `.gitignore`). |
| Terraform (`infra/` en carril Cloud) | Solo `*.tfvars.example` | No | Mecanismo independiente de variables IaC y credenciales temporales de AWS; desacoplado de las plantillas de aplicación. |

---

## 2. Reglas de precedencia y resolución sin ambigüedad de directorio

### 2.1 Backend FastAPI (`backend/app/core/config.py`)

`Settings` resuelve `BACKEND_DIR = Path(__file__).resolve().parents[2]` (`<repo>/backend`), fijando `env_file=str(BACKEND_DIR / ".env")` de forma independiente del directorio actual (`CWD`). El orden de precedencia (de mayor a menor prioridad) es:

1. **Argumentos explícitos al constructor `Settings(...)`** (usados únicamente en pruebas unitarias aisladas con `_env_file=None`).
2. **Variables de entorno del proceso operativo** (incluyendo las inyectadas por la sección `environment:` de Docker Compose o `docker run -e`).
3. **Archivo local `backend/.env`** (solo si existe en desarrollo local sin Docker; dentro del contenedor no existe porque `backend/.dockerignore` excluye `**/.env` y `**/.env.*`).
4. **Valores predeterminados seguros declarados en `Settings`**.

> [!IMPORTANT]
> Cuando el contenedor arranca sin `ENVIRONMENT` explícito, `backend/docker-entrypoint.sh` exporta `ENVIRONMENT=production` antes de ejecutar `python -m app.core.preflight`, obligando a superar todas las validaciones productivas o abortar con código `78` (`EX_CONFIG`).

### 2.2 Orquestación Docker Compose (`deploy/docker-compose.yml` + `deploy/docker-compose.dev.yml`)

Ningún servicio utiliza `env_file:` masivo hacia el contenedor. Cada contenedor recibe exclusivamente su lista blanca en `environment:`:

1. **Variables exportadas en el proceso que invoca `docker compose`** (ej. `ENVIRONMENT=development` en `compose-common.sh` o `ci-stack.sh`).
2. **Archivo indicado explícitamente con `docker compose --env-file <ruta>`** (interpolado por Compose solo en las expresiones `${VAR}` declaradas por servicio).
3. **Valores por defecto en la plantilla YAML** (`${VAR:-default}`) o fallo inmediato (`${SECRET_KEY:?...}`).

Distribución efectiva por contenedor:
- **`caddy`:** Solo `SITE_ADDRESS`, `ACME_EMAIL`, `ACME_CA`.
- **`backend`:** Solo `ENVIRONMENT`, `APP_DB_MODE`, `FILE_STORAGE_MODE`, `API_V1_STR`, `SECRET_KEY`, `DATABASE_URL`, `ALLOWED_ORIGINS`, `AWS_REGION`, `AWS_S3_OBJECTS_BUCKET`, `ML_MODEL_PATH`, `ML_METADATA_PATH` (más bloqueos de metadata AWS en el override `dev`).
- **`frontend`:** Cero variables de entorno de aplicación.
- **`prometheus`:** Solo `MONITORING_ENVIRONMENT`.
- **`grafana`:** Solo `GF_SECURITY_ADMIN_USER`, `GF_SECURITY_ADMIN_PASSWORD` y flags internos `GF_*`.
- **`node-exporter` y `cadvisor`:** Cero secretos de aplicación (`MONITORING_TEXTFILE_DIR` solo define la ruta de montaje bind en solo lectura).

### 2.3 Frontend Vite (`frontend/`)

Las variables `VITE_*` se evalúan **exclusivamente en tiempo de compilación (`vite build`)** en el orden: entorno del proceso $\rightarrow$ `frontend/.env.production` / `frontend/.env` $\rightarrow$ fallback en código (`'/api/v1'`). No se leen variables de entorno en el contenedor Nginx en runtime.

---

## 3. Matriz completa de variables de entorno

### 3.1 Variables activas de aplicación, orquestación, administración y operación

| Variable | Componente consumidor | Obligatoria | Valor predeterminado | Sensible | Entorno | Archivo responsable |
|---|---|---|---|---|---|---|
| `ENVIRONMENT` | Entrypoint backend, `config.py`, `bootstrap_users.py`, Compose | Sí (`production` asumido en contenedor) | `production` (entrypoint) / `development` (`Settings`) | No | runtime | `backend/.env.example`, `.env.example` |
| `PROJECT_NAME` | FastAPI `config.py` / `main.py` | No | `Minimarket El Buen Vecino` | No | runtime | `backend/.env.example` |
| `API_V1_STR` | FastAPI `config.py` / routers | No | `/api/v1` | No | runtime | `backend/.env.example` |
| `APP_DB_MODE` | FastAPI `config.py` / `database.py` | Sí (`postgres` fijo en prod) | `postgres` (`memory` en override dev/test) | No | runtime | `backend/.env.example`, `.env.example` |
| `DATABASE_URL` | FastAPI `config.py` / `database.py` | Sí cuando `APP_DB_MODE=postgres` | `""` | **Sí** | runtime | `backend/.env.example`, `.env.example` |
| `DB_CONNECT_TIMEOUT_SECONDS` | FastAPI `database.py` | No | `3` | No | runtime | `backend/.env.example` |
| `DB_STATEMENT_TIMEOUT_MS` | FastAPI `database.py` | No | `5000` | No | runtime | `backend/.env.example` |
| `SECRET_KEY` | FastAPI `config.py` / `security.py` | Sí en `production` y Compose | Aleatoria efímera solo en `development`/`test` | **Sí** | runtime | `backend/.env.example`, `.env.example` |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | FastAPI `security.py` | No | `480` (8 h) | No | runtime | `backend/.env.example` |
| `JWT_ISSUER` | FastAPI `security.py` | No | `minimarket-buenvecino-api` | No | runtime | `backend/.env.example` |
| `JWT_AUDIENCE` | FastAPI `security.py` | No | `minimarket-buenvecino-client` | No | runtime | `backend/.env.example` |
| `AUTH_ENABLE_PUBLIC_REGISTER` | FastAPI `config.py` / `auth/service.py` | No (`false` forzado en prod) | `false` en prod / `true` en dev-test | No | runtime | `backend/.env.example` |
| `AUTH_LOGIN_MAX_ATTEMPTS` | FastAPI `auth/service.py` | No | `5` | No | runtime | `backend/.env.example` |
| `AUTH_LOGIN_WINDOW_SECONDS` | FastAPI `auth/service.py` | No | `300` | No | runtime | `backend/.env.example` |
| `AUTH_LOGIN_LOCKOUT_SECONDS` | FastAPI `auth/service.py` | No | `60` | No | runtime | `backend/.env.example` |
| `ALLOWED_ORIGINS` | FastAPI `config.py` / `CORSMiddleware` | Sí | `http://localhost:5173,http://localhost:8080,http://127.0.0.1:5173` | No | runtime | `backend/.env.example`, `.env.example` |
| `FILE_STORAGE_MODE` | FastAPI `config.py` / `s3.py` | Sí (`s3` fijo en prod) | `s3` (`local` en override dev/test) | No | runtime | `backend/.env.example`, `.env.example` |
| `AWS_REGION` | FastAPI `s3.py`, host `backup-lib.sh` | Sí en `production` y backup S3 | `us-east-2` | No | runtime | `backend/.env.example`, `.env.example`, `backup.env` |
| `AWS_S3_OBJECTS_BUCKET` | FastAPI `config.py` / `s3.py` | Sí en `production` | `""` | No | runtime | `backend/.env.example`, `.env.example` |
| `AWS_S3_BACKUP_BUCKET` | Host `backup-lib.sh`, `setup.sh` (guardia opcional en `config.py`) | Sí en backup S3 del host | `""` | No | runtime (host) | `/etc/buenvecino/backup.env`, `backend/.env.example` |
| `S3_PRESIGNED_URL_EXPIRE_SECONDS` | FastAPI `config.py` / `s3.py` | No | `300` | No | runtime | `backend/.env.example` |
| `ML_MODEL_PATH` | FastAPI `pipeline.py`, `predicciones`, `train_ml.py` | No | `<app>/ml/artifacts/model_latest.joblib` | No | runtime / batch | `backend/.env.example`, `.env.example` |
| `ML_METADATA_PATH` | FastAPI `pipeline.py`, `predicciones`, `train_ml.py` | No | `<app>/ml/artifacts/model_metadata.json` | No | runtime / batch | `backend/.env.example`, `.env.example` |
| `ML_LOOKBACK_DAYS` | FastAPI `pipeline.py` | No | `90` | No | runtime / batch | `backend/.env.example` |
| `ML_FORECAST_HORIZON_DAYS` | FastAPI `pipeline.py` | No | `7` | No | runtime / batch | `backend/.env.example` |
| `ML_MAX_PREDICTION_AGE_HOURS` | FastAPI `predicciones/service.py` | No | `48` | No | runtime | `backend/.env.example` |
| `ML_ENABLE_SYNC_TRAINING` | FastAPI `config.py` / `predicciones` | No (`false` forzado en prod) | `false` en prod / `true` en dev-test | No | runtime | `backend/.env.example` |
| `ADMIN_DATABASE_URL` | CLI `app.cli.bootstrap_users` | Sí al ejecutar el CLI admin | `""` | **Sí** | CLI admin | `backend/.env.admin.example` |
| `VITE_API_BASE_URL` | Frontend `src/services/api.ts` | No | `/api/v1` (en código) | **No (pública)** | build frontend | `frontend/.env.example` |
| `BACKEND_IMAGE` | `deploy/docker-compose.yml` | No (sí en releases por digest) | `minimarket-backend:local` | No | orquestación | `.env.example` |
| `FRONTEND_IMAGE` | `deploy/docker-compose.yml` | No (sí en releases por digest) | `minimarket-frontend:local` | No | orquestación | `.env.example` |
| `SITE_ADDRESS` | Caddy (`Caddyfile`, `caddy-production.sh`) | Sí en Caddy productivo | `""` (código `78` si falta en prod) | No | runtime borde | `.env.example` |
| `ACME_EMAIL` | Caddy (`Caddyfile`, `caddy-production.sh`) | Sí en Caddy productivo | `""` (código `78` si falta en prod) | No | runtime borde | `.env.example` |
| `ACME_CA` | Caddy (`caddy-production.sh`) | No | `staging` (`production` para LE real) | No | runtime borde | `.env.example` |
| `GRAFANA_ADMIN_USER` | Compose $\rightarrow$ `grafana` | No | `admin` | No | runtime monitoreo | `.env.example` |
| `GRAFANA_ADMIN_PASSWORD` | Compose $\rightarrow$ `grafana` | Sí al levantar Compose | Sin valor por defecto (`:?`) | **Sí** | runtime monitoreo | `.env.example` |
| `MONITORING_ENVIRONMENT` | Compose $\rightarrow$ `prometheus` | No | `sin-etiquetar` (`laboratorio` en dev) | No | runtime monitoreo | `.env.example` |
| `MONITORING_TEXTFILE_DIR` | Compose `node-exporter`, `backup.sh`, `healthcheck.sh` | Sí en `backup.sh` / `probe` | `../monitoring/node-exporter/textfile` | No | runtime / host | `.env.example`, `backup.env`, `probe.env` |
| `BACKUP_PG_SERVICE` | Host `backup.sh`, `setup.sh` | Sí en `--storage s3` | `""` | No | host backup | `/etc/buenvecino/backup.env` |
| `PGSERVICEFILE` | Host `backup.sh`, `setup.sh` (`libpq`) | Sí en `--storage s3` | `""` | **Sí** (ruta `0600`) | host backup | `/etc/buenvecino/backup.env` |
| `PGPASSFILE` | Host `backup.sh`, `setup.sh` (`libpq`) | Sí en `--storage s3` | `""` | **Sí** (ruta `0600`) | host backup | `/etc/buenvecino/backup.env` |
| `BACKUP_WORK_DIR` | Host `backup.sh`, `restore.sh`, `setup.sh` | Sí | `""` | No (dir `0700`) | host backup | `/etc/buenvecino/backup.env` |
| `BACKUP_TIMEZONE` | Host `backup.sh` | No | `America/Lima` | No | host backup | `/etc/buenvecino/backup.env` |
| `PROBE_URL` | `buenvecino-healthcheck.service` | Sí en timer systemd | `""` (ej. `http://127.0.0.1:8080/`) | No | host probe | `/etc/buenvecino/probe.env` |
| `E2E_BASE_URL`, `E2E_ADMIN_*`, `PLAYWRIGHT_CHROMIUM_EXECUTABLE` | Runner Playwright (`frontend/tests-e2e/`) | No | Fixtures locales de CI | Solo test | test E2E | Entorno efímero de CI |
| `GHCR_APPROVED_SHA`, `CI_ARM64_ENABLED`, `CI_*_RETENTION_DAYS` | Workflows `.github/workflows/*.yml` | Según job remoto | `false` / días por defecto | No | CI/CD GitHub | Variables de repositorio/entorno GitHub |

### 3.2 Variables obsoletas, eliminadas o prohibidas

| Variable auditada | Clasificación | Acción tomada |
|---|---|---|
| `LLM_PROVIDER`, `OPENROUTER_API_KEY`, `OPENROUTER_MODEL` | **No utilizadas / Obsoletas** | Eliminadas de `config.py` (`explainer.py` es local y determinista; `AGENTS.md` prohíbe APIs externas en flujos críticos). |
| `PROMETHEUS_METRICS_PORT` | **No utilizada** | Eliminada de `config.py` (`/metrics` se sirve en el mismo puerto `8000` de Uvicorn). |
| `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY` | **Obsoletas en runtime** | Retiradas de todas las plantillas; conservadas en `config.py` únicamente como guardia para abortar (`78`) si se inyectan placeholders heredados en producción. |
| `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` | **Prohibidas en producción** | Ausentes de plantillas; `config.py` bloquea el arranque productivo (`78`) si están definidas, exigiendo **IAM Instance Profile** en EC2 (`backup-lib.sh` además hace `unset` explícito). |

---

## 4. Configuración por escenario y comandos reproducibles

### 4.1 Desarrollo local sin Docker (ejecutable desde cualquier directorio)

```bash
# 1. Backend en modo memoria explícito (no requiere crear archivo .env)
ENVIRONMENT=development APP_DB_MODE=memory FILE_STORAGE_MODE=local \
  uvicorn app.main:app --app-dir backend --reload --port 8000

# 2. Frontend con proxy Vite hacia localhost:8000 (no requiere frontend/.env)
npm --prefix frontend run dev
```

### 4.2 Laboratorio Docker Compose (aislado con archivo temporal fuera de Git)

```bash
# Crear archivo local fuera de Git (ej. /tmp/buenvecino-lab.env) a partir de .env.example
docker compose --env-file /tmp/buenvecino-lab.env -p buenvecino-lab \
  -f deploy/docker-compose.yml -f deploy/docker-compose.dev.yml config --quiet

docker compose --env-file /tmp/buenvecino-lab.env -p buenvecino-lab \
  -f deploy/docker-compose.yml -f deploy/docker-compose.dev.yml up -d --wait
```

### 4.3 Pruebas automatizadas y CI (cero dependencia de archivos `.env` privados)

```bash
# Suite unitaria e integración offline en contenedor aislado
docker build --target test -t minimarket-backend:ci-tests ./backend
docker run --rm --network none minimarket-backend:ci-tests python -m pytest -p no:cacheprovider -q
```

### 4.4 Operaciones administrativas puntuales (`bootstrap_users`)

```bash
# Entrada oculta interactiva; ADMIN_DATABASE_URL aislada del runtime habitual
docker run --rm -it --entrypoint python \
  -e ENVIRONMENT=production \
  -e ADMIN_DATABASE_URL="postgresql://app_user_admin.<ref>:<CLAVE>@aws-0-us-east-1.pooler.supabase.com:5432/postgres?sslmode=require" \
  minimarket-backend:tag \
  -m app.cli.bootstrap_users list
```

---

## 5. Reglas de protección de archivos y secretos

1. **Exclusión en Git (`.gitignore`):** Ignora `.env`, `.env.*`, `*.env`, `*.local`, `*.pem`, `*.key`, `.pgpass`, `*.pgpass`, `.pg_service.conf`, `*.pgservice`, `*.dump` e `infra/aws/infrastructure-contract.local.json`, permitiendo únicamente plantillas `!.env.example`, `!.env.*.example` y `!*.env.example`.
2. **Exclusión en imágenes OCI (`backend/.dockerignore`, `frontend/.dockerignore`):** Ignora `**/.env` y `**/.env.*` (incluidas las propias plantillas `.example`), verificándose en `ci-images.sh` que `/app` no contenga ningún archivo `.env*` ni `*.dump`.
3. **Generación de secretos productivos:** Exclusivamente mediante CSPRNG fuera del repositorio:
   ```bash
   python3 -c "import secrets; print(secrets.token_urlsafe(48))"
   ```
