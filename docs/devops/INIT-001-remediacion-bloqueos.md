# INIT-001 — Remediación integral de bloqueos productivos, autenticación, persistencia y seguridad

**Estado de INIT-001 (código y laboratorio local):** `PASS (cerrado en worktree local)`
**Rama aislada:** `fix/init-001-production-readiness` (base `97bf2b0`)
**Decisión global de despliegue público:** `NO-GO` hasta completar migración controlada en Supabase real, validación de recursos Cloud (`us-east-2`), publicación y escaneo por digest en GHCR y aprobación formal del equipo.

---

## 1. Estado inicial de INIT-001

Al inicio de la iniciativa sobre el commit base `97bf2b0`:

1. El contenedor backend bloqueaba de forma incondicional cualquier arranque distinto de `development|test` en `backend/docker-entrypoint.sh` devolviendo `exit 78`.
2. Las fases DevOps `INIT-002` a `INIT-009A` ya habían establecido en laboratorio local el stack Docker Compose de 7 servicios, reverse proxy Caddy en loopback, observabilidad Prometheus/Grafana (`ALT-06` pausada), continuidad de respaldos/restauración SQL sobre contenedores desechables y pipelines CI/CD con compuertas de promoción.
3. Sin embargo, persistían en la capa de aplicación y base de datos los bloqueos estructurales de seguridad, identidad, autorización, persistencia y manejo de objetos que motivaban dicho `exit 78`.
4. El trabajo se ejecutó exclusivamente en el worktree aislado `minimarket-stock-ia-init-001` (`fix/init-001-production-readiness`), preservando intacta la rama `infra/aws-demo` y sin alterar recursos Terraform, AWS, Cloudflare, Supabase real ni GHCR.

---

## 2. Auditoría verificada contra el código real (`97bf2b0`)

Cada hallazgo histórico fue contrastado contra el código fuente antes de intervenir:

| ID | Área | Hallazgo auditado en `97bf2b0` | Clasificación inicial | Remediación aplicada en INIT-001 | Estado final (local) |
|---|---|---|---|---|---|
| H-01 | Entrypoint | `backend/docker-entrypoint.sh` ejecutaba `exit 78` incondicional en `production` sin validar configuración real. | `OPEN` | Sustituido al cierre por `python -m app.core.preflight` (`EX_CONFIG=78` sin bypass ante entornos inseguros). | `RESOLVED` |
| H-02 | Configuración | `SECRET_KEY` con valor por defecto predecible en `config.py`, `SUPABASE_*` dummy y aceptación de credenciales AWS estáticas. | `OPEN` | Validación estricta en `Settings`: CSPRNG $\ge 32$ bytes + entropía Shannon $\ge 3.5$, `NoDecode` CORS HTTPS sin `*`, cero llaves AWS estáticas ni placeholders Supabase. | `RESOLVED` |
| H-03 | Persistencia de identidad | `public.perfiles` carecía de credenciales persistentes; los hashes residían solo en memoria con claves genéricas (`admin123`, `cajero123`). | `OPEN` | Esquema privado `app_auth.credenciales` (`004_auth_runtime_access.sql`), hashes `PBKDF2-HMAC-SHA256` (`310 000` iteraciones + salt aleatorio de 128 bits) y eliminación de contraseñas demo. | `RESOLVED` |
| H-04 | Bootstrap de cuentas | Inexistencia de procedimiento administrativo seguro para aprovisionar el administrador y los dos cajeros. | `OPEN` | CLI interno `python -m app.cli.bootstrap_users` desacoplado de secretos web, con prompt oculto/`--password-stdin` y prohibición de `--password` en argumentos. | `RESOLVED` |
| H-05 | Registro público y JWT | `POST /api/v1/auth/register` abierto, tokens de 12 h sin `iss`/`aud`/`jti` y confianza exclusiva en el claim `rol` sin comprobar estado activo. | `OPEN` | `/register` bloqueado en producción (`403`), JWT `HS256` de 8 h (`480` min) con `iss`/`aud`/`exp`/`iat`/`jti`, rate limiting proporcionado y verificación de usuario `activo` en DB por solicitud. | `RESOLVED` |
| H-06 | Frontend y sesión | `LoginPage.tsx` incluía botones demo, autocompletado de claves y pestaña de registro público; interceptor limpiaba sesión ante errores transitorios. | `OPEN` | Bundle productivo limpio de credenciales demo/registro; diferenciación `401` vs `403` vs `503` conservando sesión y carrito en `503`; SW PWA verificado sin cachear rutas privadas. | `RESOLVED` |
| H-07 | Fallback a memoria | `DatabaseManager` degradaba silenciosamente a listas en memoria cuando `DATABASE_URL` fallaba o estaba vacía. | `OPEN` | `APP_DB_MODE=postgres` obligatorio en producción; fallos SQL lanzan `DatabaseUnavailableError`/`DatabaseCommitUncertainError` $\rightarrow$ `HTTP 503` sin fallback y con recuperación automática. | `RESOLVED` |
| H-08 | Liveness vs Readiness | Existía `/health`, pero no existía `/ready` (`404` en `INIT-009`). | `OPEN` | `/health` mantenido como liveness puro (`200`) y nuevo `/ready` con `SELECT 1` + `app_auth.check_schema_ready()` (`200`/`503`). | `RESOLVED` |
| H-09 | RBAC y RLS efectivo | `003_rls_policies.sql` dependía de `auth.uid()`/`authenticated` (inactivo en conexiones directas FastAPI) y el cajero recibía `precio_costo` y tickets de otros cajeros. | `OPEN` | Rol `app_runtime` (`NOSUPERUSER`, `NOBYPASSRLS`), `set_config('app.current_user_id', ..., true)` transaccional, políticas RLS `TO app_runtime`, ocultamiento de `precio_costo` y aislamiento por `usuario_id`. | `RESOLVED` |
| H-10 | Integridad de ventas | Ticket correlativo por timestamp (`YYYYMMDD-HH24MISS`), aceptación de `usuario_id` en payload, SKUs repetidos sin consolidar y métricas incrementadas sin idempotencia. | `PARTIAL` | Secuencia `public.ventas_ticket_seq`, identidad tomada solo del JWT, consolidación `GROUP BY producto_id ORDER BY producto_id ASC FOR UPDATE`, `idempotency_key` durable y contadores Prometheus post-commit. | `RESOLVED` |
| H-11 | Archivos y comprobantes | `s3.py` mezclaba respaldos y objetos, actualizaba `BACKUP_LAST_SUCCESS_TIMESTAMP` en subidas de app y carecía de validación de magic bytes y autorización de lectura. | `PARTIAL` | Caddy ya bloqueaba `/uploads/*` en borde, pero se eliminó todo montaje público en backend, se separaron `AWS_S3_OBJECTS_BUCKET` y `AWS_S3_BACKUP_BUCKET`, magic bytes PNG/JPEG/WEBP y endpoints autorizados `private, no-store`. | `RESOLVED` |
| H-12 | Aislamiento LightGBM | `/predicciones` accesible a cualquier autenticado, `/predicciones/run` síncrono permitido y generación silenciosa de pronósticos/WAPE/MAE sintéticos. | `PARTIAL` | Rutas restringidas a `require_admin`, `/predicciones/run` bloqueado en producción (`409`), cero métricas sintéticas silenciosas en modo `postgres` y CLI batch aislado `app.cli.train_ml`. | `RESOLVED` |
| H-13 | Contenedores y Trivy | `frontend/Dockerfile` corría Nginx como `root` (`DS-0002` HIGH) y existían paquetes base (`libzstd1`, `pip`, `libexpat`, `zlib`) con actualización disponible. | `PARTIAL` | Backend ya corría con `UID 10001` y `--workers 1`; se migró frontend a `USER nginx` (`uid=101`) en puerto `8080` y se actualizaron paquetes OS y `pip`/`setuptools`. | `RESOLVED` |
| H-14 | Migración Cognito / Supabase Auth | Propuesta histórica opcional de delegar login a proveedor externo. | `NOT APPLICABLE` | Descartada expresamente por requerimiento arquitectónico; se consolidó autenticación propia en FastAPI documentada en ADR 0004. | `NOT APPLICABLE` |

---

## 3. Arquitectura de autenticación adoptada

Se mantuvo y endureció la autenticación propia de FastAPI (véase [ADR 0004](../adrs/0004-autenticacion-jwt-y-acceso-runtime-postgresql.md)):

```mermaid
sequenceDiagram
    participant U as Operador (Navegador PWA)
    participant C as Caddy / Nginx (8080)
    participant A as FastAPI (app_runtime)
    participant DB as PostgreSQL (public + app_auth)

    U->>C: POST /api/v1/auth/login (email, password)
    C->>A: Proxy interno
    A->>A: Rate limit ventana deslizante (IP + email)
    A->>DB: SELECT app_auth.get_login_challenge(email)
    DB-->>A: hash PBKDF2, activo, locked_until
    A->>A: hmac.compare_digest (tiempo constante)
    A->>DB: SELECT app_auth.record_login_result(...)
    A-->>U: 200 JWT HS256 (sub, rol, iss, aud, exp=8h, jti)
    U->>C: Solicitud autenticada + Bearer JWT
    C->>A: Proxy interno
    A->>A: Validar firma, exp, iss, aud
    A->>DB: SELECT app_auth.get_active_profile(sub)
    DB-->>A: Perfil vigente (activo=true, rol actual)
    A->>DB: BEGIN + set_config('app.current_user_id', sub, true) + SQL con RLS
    DB-->>A: Resultado aislado por RLS
    A-->>U: Respuesta HTTP (Cache-Control: private, no-store)
```

- **Duración de sesión de turno:** `ACCESS_TOKEN_EXPIRE_MINUTES=480` (8 horas), sustituyendo las 12 horas previas para acotar la exposición a un turno estándar de caja sin interrumpir cobros a mitad de jornada.
- **Revocación inmediata:** `get_current_user` consulta `app_auth.get_active_profile(sub)` en cada operación protegida; desactivar un usuario mediante `bootstrap_users deactivate` invalida en el acto cualquier JWT previamente emitido.
- **Protección contra fuerza bruta sin DoS permanente:** Limitador en memoria acotado por `(IP, email)` e `IP` global combinado con enfriamiento temporal corto (`locked_until` de 60 s tras 5 fallos en `app_auth.credenciales`), devolviendo siempre `401 Correo o contraseña incorrectos.` o `429 Retry-After` sin revelar si el correo existe.

---

## 4. Configuración segura por entorno

Implementada en `backend/app/core/config.py` y validada en arranque por `backend/app/core/preflight.py`:

| Variable | `development` / `test` | `production` (obligatorio) |
|---|---|---|
| `ENVIRONMENT` | `development` o `test` | `production` (valor asumido por el entrypoint si se omite) |
| `APP_DB_MODE` | `memory` (explícito) o `postgres` | Exclusivamente `postgres` (`memory` aborta con código `78`) |
| `DATABASE_URL` | Requerida solo si `APP_DB_MODE=postgres` | Obligatoria, esquema `postgresql://`, rol distinto de `postgres`/`supabase_admin`, clave $\ge 12$ caracteres y sin hosts ficticios |
| `SECRET_KEY` | Efímera aleatoria si se omite | Obligatoria, generada con CSPRNG, longitud $\ge 32$ bytes, $\ge 16$ caracteres distintos, entropía Shannon $\ge 3.5$ y fuera de listas demo |
| `ALLOWED_ORIGINS` | Lista JSON o CSV (`NoDecode`), sin `*` | Solo orígenes `https://` explícitos, sin `localhost`, `.local`, `.invalid`, `.example` ni `duckdns` de plantilla |
| `FILE_STORAGE_MODE` | `local`, `disabled` o `s3` | Exclusivamente `s3` (prohibido fallback a disco local) |
| `AWS_REGION` | Por defecto `us-east-2` | Región AWS válida (`us-east-2`) |
| `AWS_S3_OBJECTS_BUCKET` | Bucket fixture opcional | Obligatorio, nombre S3 válido y distinto de plantillas |
| `AWS_S3_BACKUP_BUCKET` | Bucket fixture opcional | Separado obligatoriamente de `AWS_S3_OBJECTS_BUCKET` |
| `AWS_ACCESS_KEY_ID` / `SECRET` | Vacío | **Prohibidas** en producción (uso obligatorio de IAM Instance Profile en EC2) |

`.env.example` fue actualizado únicamente con nombres de variables, valores ficticios seguros e instrucciones de generación CSPRNG. Ningún error de validación ni log imprime jamás valores de `SECRET_KEY`, tokens ni `DATABASE_URL`.

---

## 5. Modelo de datos de credenciales

Definido en el esquema privado `app_auth` (fuera de `public` para impedir exposición automática en PostgREST / Data API de Supabase):

- Tabla `app_auth.credenciales`:
  - `usuario_id UUID PRIMARY KEY REFERENCES public.perfiles(id) ON DELETE CASCADE`
  - `password_hash TEXT NOT NULL` con `CHECK` de formato `^pbkdf2_sha256\$[0-9]{5,7}\$[0-9a-f]{32}\$[0-9a-f]{64}$`
  - `hash_version SMALLINT NOT NULL DEFAULT 1`
  - `must_rotate BOOLEAN NOT NULL DEFAULT false`
  - `failed_attempts INT NOT NULL DEFAULT 0`
  - `locked_until TIMESTAMPTZ`
  - `password_updated_at`, `last_login_at`, `created_at`, `updated_at` (`TIMESTAMPTZ`)
- **Algoritmo seleccionado:** `PBKDF2-HMAC-SHA256` de la biblioteca estándar `hashlib`/`hmac` con **`310 000` iteraciones** (recomendación OWASP vigente para PBKDF2-SHA256), salt CSPRNG único de 16 bytes (128 bits) por contraseña, comparación `hmac.compare_digest` y actualización automática (`needs_rehash`) al iniciar sesión si en el futuro se incrementa el coste o `CURRENT_HASH_VERSION`. No requiere compilación nativa adicional y mantiene reproducibilidad determinista en `amd64` y `arm64`.

---

## 6. Migración SQL implementada (`004_auth_runtime_access.sql`)

La migración `db/migrations/004_auth_runtime_access.sql` es **100 % aditiva e idempotente** (sin `DROP TABLE` ni `TRUNCATE`):

1. **Roles de mínimo privilegio:** Crea o ajusta `app_runtime` y `app_user_admin` con `NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS`.
2. **Normalización segura de correos:** Detecta previamente cualquier colisión por `lower(btrim(email))` abortando con código `23505` antes de modificar datos; normaliza correos existentes y añade `chk_perfiles_email_normalizado` + índice único `uq_perfiles_email_norm`.
3. **Columnas aditivas y secuencias:**
   - `public.productos`: `imagen_key`, `imagen_url`, `imagen_content_type`.
   - `public.ventas`: secuencia `public.ventas_ticket_seq` sincronizada con `MAX(id)`, columnas `idempotency_key VARCHAR(64)` y `comprobante_key TEXT`, índice único parcial `uq_ventas_usuario_idempotency` e índice único `uq_detalle_ventas_venta_producto`.
4. **Esquema `app_auth` y funciones `SECURITY DEFINER` con `SET search_path` fijo:**
   - Runtime (`GRANT EXECUTE TO app_runtime`): `current_user_id()`, `check_schema_ready()`, `get_login_challenge(text)`, `record_login_result(...)`, `get_active_profile(uuid)`, `get_venta_owner(int)` y `public.get_auth_user_role()`.
   - Aprovisionamiento (`GRANT EXECUTE TO app_user_admin`): `admin_provision_user(...)`, `admin_reset_password(...)`, `admin_set_user_active(...)`, `admin_list_users()`.
5. **Compatibilidad con `restore.sh` y `continuity.sh`:** Conserva exactamente las 8 tablas y las 2 funciones públicas (`public.registrar_venta` y `public.get_auth_user_role`) verificadas por los scripts DevOps existentes.

---

## 7. Procedimiento seguro de bootstrap administrativo

Implementado en `backend/app/cli/bootstrap_users.py` y `backend/app/core/passwords.py` (sin dependencia de `SECRET_KEY` ni variables S3):

- **Rechazo de secretos en línea de comandos:** Pasar `--password` en argumentos visibles del proceso termina inmediatamente con código `2`.
- **Política de contraseñas:** Entre 12 y 128 caracteres, al menos 3 categorías de caracteres, bloqueo de claves débiles conocidas y prohibición de incluir el correo o el nombre del operador.
- **Subcomandos soportados:**
  - `provision --email ... --nombre ... --rol administrador|cajero [--id UUID] [--password-stdin]` (rechaza duplicados con código `3` sin sobrescribir contraseñas existentes).
  - `reset-password --email ... [--password-stdin]`
  - `deactivate --email ...` / `activate --email ...`
  - `list` (muestra metadatos de estado y versión de hash sin exponer jamás `password_hash`).

Ejemplo interactivo seguro (ejecutado únicamente contra PostgreSQL desechable durante INIT-001):

```bash
docker run --rm -it --entrypoint python \
  -e ADMIN_DATABASE_URL="postgresql://app_user_admin@host-db:5432/postgres?sslmode=require" \
  minimarket-backend:tag \
  -m app.cli.bootstrap_users provision \
  --id 00000000-0000-0000-0000-000000000001 \
  --email admin@dominio-autorizado.pe \
  --nombre "Administrador Principal" \
  --rol administrador
```

---

## 8. Matriz RBAC por rol y operación

| Recurso / Endpoint | Anónimo | `cajero` (activo) | `administrador` (activo) | CLI Batch / Admin |
|---|---|---|---|---|
| `GET /health`, `GET /ready` | `200` / `503` | `200` / `503` | `200` / `503` | N/A |
| `POST /api/v1/auth/login` | `200` / `401` / `429` | `200` | `200` | N/A |
| `POST /api/v1/auth/register` | `403` en prod (`201` solo dev/test) | `403` en prod | `403` en prod | `bootstrap_users` |
| `GET /api/v1/auth/me` | `401` | `200` (propio) | `200` (propio) | N/A |
| `GET /api/v1/productos`, `/barcode/{cb}`, `/{id}` | `401` | `200` (**sin `precio_costo`**) | `200` (**incluye `precio_costo`**) | Lectura SQL batch |
| `POST / PUT / DELETE /api/v1/productos*` | `401` | `403` | `201` / `200` | Denegado |
| `POST /api/v1/productos/{id}/imagen` | `401` | `403` | `200` | Denegado |
| `GET /api/v1/productos/{id}/imagen` | `401` | `200` (`private, no-store`) | `200` (`private, no-store`) | Denegado |
| `POST /api/v1/ventas` | `401` | `201` (identidad del JWT) | `201` (identidad del JWT) | Denegado |
| `GET /api/v1/ventas` | `401` | `200` (**solo sus ventas**) | `200` (**todas las ventas**) | Lectura SQL batch |
| `GET /api/v1/ventas/{id}` y `/comprobante` | `401` | `200` propia / `403` ajena | `200` todas | Denegado |
| `POST /api/v1/ventas/{id}/comprobante-s3` | `401` | `200` propia / `403` ajena | `200` todas | Denegado |
| `GET /api/v1/inventario/estado` | `401` | `200` (alertas operativas) | `200` | Denegado |
| `GET /api/v1/inventario/kardex` | `401` | `403` | `200` | Denegado |
| `POST /api/v1/inventario/movimiento` | `401` | `403` | `201` | Denegado |
| `GET /api/v1/predicciones`, `/summary` | `401` | `403` | `200` | Escritura SQL batch |
| `POST /api/v1/predicciones/run` | `401` | `403` | `409` en prod (`200` solo dev/test) | `app.cli.train_ml` |

---

## 9. Permisos SQL y políticas RLS efectivas vs validación FastAPI

La seguridad se implementa en **dos capas independientes**:

1. **Capa FastAPI (RBAC y esquemas de salida):**
   - Dependencias `get_current_user`, `require_cajero` y `require_admin`.
   - Serialización diferenciada (`ProductoPublicResponse` sin `precio_costo` para cajeros vs `ProductoAdminResponse` para administradores).
   - Verificación de propiedad del ticket mediante `app_auth.get_venta_owner(venta_id)` para responder `403` explícito cuando un cajero solicita el ticket o comprobante de otro cajero.
2. **Capa PostgreSQL (`app_runtime` + RLS efectivo):**
   - `app_runtime` **no es propietario** de las tablas, carece de `SUPERUSER` y `BYPASSRLS`, **no tiene `SELECT` directo** sobre `app_auth.credenciales` y **carece de `DELETE`** sobre `perfiles`, `productos`, `ventas`, `detalle_ventas` y `movimientos_inventario`.
   - En cada transacción (`DatabaseManager.transaction`), el backend ejecuta `set_config('app.current_user_id', ..., true)` y `set_config('app.current_user_role', ..., true)` con alcance estrictamente local a la transacción (`is_local = true`).
   - Las políticas RLS `TO app_runtime` filtran automáticamente `ventas` y `detalle_ventas` por `usuario_id = app_auth.current_user_id()` cuando el rol es `cajero`, e impiden cualquier escritura en `productos`, `categorias`, `proveedores`, `movimientos_inventario` o `predicciones` si `public.get_auth_user_role() <> 'administrador'`.

---

## 10. Diseño de liveness (`/health`) y readiness (`/ready`)

- **`GET /health` (Liveness):** Responde `200 {"status": "healthy"}` mientras el proceso Uvicorn/FastAPI esté vivo. No consulta PostgreSQL ni S3, evitando que Docker o un orquestador reinicien en bucle el contenedor durante una caída externa de red hacia Supabase.
- **`GET /ready` (Readiness):** Ejecuta una conexión real con timeout de 2 s, `SET LOCAL statement_timeout = '2000ms'`, `SELECT 1` y verifica `app_auth.check_schema_ready()` (con caché positiva de 30 s que se invalida instantáneamente ante cualquier fallo operacional).
  - Si PostgreSQL no responde o falta la migración `004`, devuelve `503 {"status": "not_ready", "code": "DATABASE_UNAVAILABLE" | "SCHEMA_NOT_READY"}`.
  - Cuando PostgreSQL vuelve a estar disponible, `/ready` retorna automáticamente a `200` sin reiniciar el contenedor.

---

## 11. Integridad transaccional y concurrencia en ventas

La función `public.registrar_venta` en `004_auth_runtime_access.sql` y `VentaService.procesar_venta` garantizan:

1. **Identidad inmutable del servidor:** `VentaCreate` ignora cualquier `usuario_id` o `precio_unitario` enviado por el cliente; la identidad proviene exclusivamente del JWT activo y coincide con `app.current_user_id`.
2. **Consolidación de SKUs repetidos y orden determinístico de bloqueos:** Si el payload incluye varias líneas del mismo `producto_id`, la función las agrupa (`SUM(cantidad) GROUP BY producto_id`) y adquiere los bloqueos de fila en orden estrictamente ascendente (`ORDER BY producto_id ASC FOR UPDATE`), eliminando tanto el bypass de stock por líneas divididas como los interbloqueos (*deadlocks*) entre cajeros concurrentes.
3. **Correlativo atómico:** `B001-` + `LPAD(nextval('public.ventas_ticket_seq')::text, 8, '0')`, eliminando colisiones de `UNIQUE (numero_ticket)` en ventas dentro del mismo segundo.
4. **Idempotencia durable (`X-Idempotency-Key`):** El frontend genera un UUID por intento de cobro en `PaymentModal.tsx` y lo conserva si recibe `503` (sin reintentar automáticamente). En PostgreSQL, `pg_advisory_xact_lock` + `uq_ventas_usuario_idempotency` devuelven la venta original (`idempotent_replay: true`) sin volver a descontar stock ni duplicar métricas.
5. **Métricas post-commit:** `SALES_REGISTERED_TOTAL` y `SALES_REVENUE_SOLES_TOTAL` se incrementan exclusivamente después de que `conn.commit()` finaliza con éxito y `idempotent_replay == false`.
6. **Prueba de última unidad:** Verificada en `test_postgres_integration.py` con `ThreadPoolExecutor(max_workers=2)` sobre PostgreSQL real (`stock_actual = 1` $\rightarrow$ respuestas `[201, 400]`, stock final `0` y exactamente `1` movimiento en Kardex).

---

## 12. Seguridad de archivos, imágenes y comprobantes

1. **Eliminación de exposición estática:** FastAPI no monta `StaticFiles` sobre `/uploads`, y Caddy mantiene `respond @uploads 404`.
2. **Validación estricta de imágenes:** `s3_service.validate_image_payload` exige contenido no vacío $\le 5\text{ MiB}$, tipo MIME permitido y verificación de **magic bytes reales** (`PNG`, `JPEG` o `WEBP`), generando llaves internas con UUID y extensión canónica bajo `productos/<id>/` (ignorando nombres de archivo suministrados por el usuario).
3. **Descarga privada autenticada:**
   - `GET /api/v1/productos/{id}/imagen`: requiere usuario activo (`require_cajero`) y responde con `Cache-Control: private, no-store` y `X-Content-Type-Options: nosniff`.
   - `GET /api/v1/ventas/{id}/comprobante` y `POST /api/v1/ventas/{id}/comprobante-s3`: verifican propiedad del ticket (un cajero recibe `403` ante comprobantes de otro cajero; el administrador accede a todos).
4. **Aislamiento de S3 y métricas de backup:** `s3.py` opera únicamente sobre `AWS_S3_OBJECTS_BUCKET` con `ServerSideEncryption="AES256"` y jamás modifica `BACKUP_LAST_SUCCESS_TIMESTAMP` (reservado al collector de `backup.sh`). Un fallo de S3 en comprobantes o imágenes devuelve `503 STORAGE_UNAVAILABLE` sin afectar `POST /api/v1/ventas`.

---

## 13. Aislamiento del motor predictivo LightGBM

1. **Autorización exclusiva:** Todos los endpoints de `/api/v1/predicciones` exigen `require_admin` (`cajero` recibe `403`).
2. **Protección de la ruta crítica en producción:** `POST /api/v1/predicciones/run` está deshabilitado en `ENVIRONMENT=production` devolviendo `HTTP 409 Conflict`, evitando contención de CPU/RAM sobre el proceso único de Uvicorn que atiende caja.
3. **Cero pronósticos o métricas falsas:** En modo `postgres`, `GET /api/v1/predicciones` y `/summary` devuelven únicamente registros y métricas `WAPE`/`MAE` reales almacenados, informando explícitamente `stale` o `missing` cuando no existen artefactos recientes.
4. **Ejecución batch fuera de banda:** Se incorporó `python -m app.cli.train_ml` con bloqueo de archivo (`fcntl`/`msvcrt`) y `allow_synthetic=False`, que omite el entrenamiento de forma segura (`status="insufficient_data"`) si el historial real es insuficiente. No se activó ningún timer automático en producción.

---

## 14. Endurecimiento de contenedores

- **`frontend/Dockerfile` y `frontend/nginx.conf`:**
  - `apk upgrade --no-cache` sobre la imagen base Alpine fijada por digest (`nginx:1.28-alpine@sha256:f56bb682...`).
  - Redirección de `pid` y directorios temporales (`client_body_temp_path`, `proxy_temp_path`, etc.) a `/tmp/`.
  - Escucha sin privilegios en puerto interno **`8080`** bajo **`USER nginx` (`uid=101`)**, eliminando por completo la ejecución como `root` (`DS-0002`).
  - `deploy/Caddyfile.common` y `deploy/scripts/healthcheck.sh` actualizados hacia `frontend:8080`.
- **`backend/Dockerfile`:**
  - `apt-get update && apt-get upgrade -y --no-install-recommends` en etapas `builder` y `runtime` (actualizando `libzstd1`, `login.defs` y `passwd`).
  - Actualización explícita de `pip>=26.2.0` y `setuptools>=84.1.0` tanto en `/opt/venv` como en `/usr/local`, más eliminación de `/usr/local/lib/python3.12/ensurepip`.
  - Ejecución como `USER appuser` (`UID 10001`), sin `pytest`/`httpx` en la etapa `final` y con `--workers 1` para preservar la consistencia de métricas Prometheus en proceso.

---

## 15. Escaneo Trivy antes vs después

Comparativa reproducible entre la línea base de `INIT-009` ([trivy-resumen.json](evidencias/init-009/trivy-resumen.json)) y las imágenes endurecidas de `INIT-001` ([trivy-resumen.json](evidencias/init-001/trivy-resumen.json), [trivy-matriz.csv](evidencias/init-001/trivy-matriz.csv)):

| Objetivo escaneado | Fase | CRITICAL | HIGH | MEDIUM | LOW | UNKNOWN | IDs distintos |
|---|---|---:|---:|---:|---:|---:|---:|
| `minimarket-backend` (`linux/amd64`) | Antes (`INIT-009`) | 0 | 54 | 105 | 99 | 15 | 119 |
| `minimarket-backend` (`linux/amd64`) | **Después (`INIT-001`)** | **0** | **54** | **96** | **98** | **13** | **114** |
| `minimarket-frontend` (`linux/amd64`) | Antes (`INIT-009`) | 0 | 1 | 5 | 0 | 0 | 6 |
| `minimarket-frontend` (`linux/amd64`) | **Después (`INIT-001`)** | **0** | **0** | **1** | **0** | **0** | **1** |
| `frontend/package-lock.json` | Antes / Después | 0 | 0 | 2 | 0 | 0 | 2 |

### Hallazgos corregidos en `INIT-001` (14 ocurrencias eliminadas)
- **Frontend (`HIGH` $\rightarrow$ `0`):** Eliminada la misconfiguración `DS-0002` (*Image user should not be 'root'*) mediante `USER nginx` en puerto `8080`.
- **Frontend (`MEDIUM` `5` $\rightarrow$ `1`):** Corregidos `CVE-2026-124317`, `CVE-2026-128241` y `CVE-2026-134703` en `libexpat` (`2.10.0-r0` $\rightarrow$ `2.11.0-r0`) y `CVE-2026-4738` en `zlib` (`1.3.2-r1` $\rightarrow$ `1.4-r0`). Solo permanece `DS-0013` (`MEDIUM` informativo de licencia/healthcheck OCI en imagen base).
- **Backend (`libzstd1`, `pip`, `shadow`):** Corregidos `CVE-2026-124851` (`HIGH` en `libzstd1` $\rightarrow$ `1.5.7+dfsg-1+deb13u1`), 6 vulnerabilidades en `pip` (`CVE-2025-8869`, `CVE-2026-13346`, `CVE-2026-1703`, `CVE-2026-3219`, `CVE-2026-6357`, `CVE-2026-8643` $\rightarrow$ `pip 26.3`) y `CVE-2026-135901` en `login.defs`/`passwd` (`1:4.17.4-2+deb13u1`).

### Hallazgos residuales y justificación técnica
- **Paquetes base Debian 13 (`python:3.12-slim`) sin parche upstream (`FixedVersion=""`):** `53 HIGH` (principalmente 4 CVEs repetidos en binarios derivados de `util-linux`/`bsdutils`/`mount`/`login`, `libsqlite3-0`, `openssl`/`libssl3t64`, `ncurses`, `systemd` y `perl-base`). No tienen versión corregida publicada aún en `debian-security` trixie; el contenedor mitiga exposición al correr sin privilegios (`UID 10001`), sin demonios suid invocados por la aplicación y detrás de Caddy en red Docker privada.
- **Metadatos vendored de `setuptools 70.3.0` (`1 HIGH CVE-2025-47273`, `1 MEDIUM`, `1 LOW`):** Reportado por la actualización de la base de datos Trivy sobre metadatos internos empaquetados en librerías científicas de terceros pese a actualizar `setuptools` a `84.2.1` en `/opt/venv` y `/usr/local`; la aplicación no ejecuta `PackageIndex` ni descarga paquetes en runtime.
- **Lockfile frontend (`glob` `CVE-2026-118773` y `minimatch` `CVE-2026-118764`, `MEDIUM`):** Dependencias transitivas exclusivas de herramientas de compilación (`devDependencies`); no forman parte de la imagen runtime `minimarket-frontend` (que solo sirve estáticos compilados en Nginx).

---

## 16. Pruebas ejecutadas y evidencia

Registro consolidado en [validaciones.txt](evidencias/init-001/validaciones.txt):

1. **Suite Backend `pytest` sin red (`--network none`):** `50 passed, 1 skipped` (`pip check` sin conflictos).
2. **Suite Backend + Integración PostgreSQL real (`test_postgres_integration.py`):** `51 passed` ejecutando `bootstrap_users`, `app_runtime`, `app_user_admin`, denegación SQL de `SELECT * FROM app_auth.credenciales` y `DELETE FROM public.ventas`, concurrencia de última unidad entre 2 cajeros (`[201, 400]`), revocación inmediata por desactivación y restablecimiento de clave.
3. **Continuidad y RLS en PostgreSQL aislado (`ci-stack.sh postgres`):** `PASS` en backup/restore retrocompatible (`001..003`), backup/restore completo (`001..004` con `app_auth.credenciales` y permisos `app_runtime`), `db/tests/rls_tests.sql` y restricciones `CHECK`/`FK`.
4. **Arranque productivo en vivo + caída y recuperación de PostgreSQL:** `PASS` de 7 configuraciones inseguras rechazadas con código `78` y ciclo completo `production` (`/health=200`, `/ready=200` $\rightarrow$ `docker stop postgres` produce `/health=200`, `/ready=503`, operaciones `503` $\rightarrow$ `docker start postgres` recupera `/ready=200`, replay idempotente `201` y nueva venta `201` sin reiniciar backend).
5. **Calidad estática y contratos DevOps:** `actionlint` (`0` errores), `shellcheck -x` sobre scripts `.sh` (`0` hallazgos), `unittest` de `deploy/tests` (`31/31 OK`), `ec2-preflight.sh --contract-only` (`rc=3 BLOCKED`), `ci_checks.py static`, `observability` y `bundle frontend/dist` (`PASS`).
6. **Stack completo Compose + Playwright E2E + PWA (`ci-stack.sh smoke` con `CI_RUN_E2E=1`):** 7 servicios `Healthy`, rutas privadas `/metrics` y `/uploads/fixture` bloqueadas (`404`), flujo crítico E2E en navegador (`venta, Kardex, ticket, predicción y logout`) y Service Worker PWA excluyendo `/api`, `/uploads` y `/metrics` de Cache Storage y bloqueando ventas offline.

---

## 17. Sustitución del bloqueo en `backend/docker-entrypoint.sh`

Realizada como último cambio funcional:

```sh
#!/bin/sh
set -eu

export ENVIRONMENT="${ENVIRONMENT:-production}"

python -m app.core.preflight

exec "$@"
```

- Si `ENVIRONMENT` no se define, el contenedor asume `production` (seguro por defecto).
- `app.core.preflight` valida exhaustivamente `Settings` y devuelve código **`78`** (`EX_CONFIG`) ante cualquier parámetro faltante, demo o inseguro, sin variables de omisión (`SKIP_*` / `FORCE_*`).
- Las compuertas externas de promoción (`candidate.py verify-release --purpose production`, `publish.yml`, `deploy.yml` y `checklist-go-live.md`) permanecen intactas.

---

## 18. Procedimiento pendiente de migración controlada en Supabase real

> [!IMPORTANT]
> Este procedimiento **no debe ejecutarse** hasta contar con autorización del equipo, ventana de mantenimiento y respaldo verificado de la instancia Supabase objetivo (`us-east-1`).

1. **Respaldo previo obligatorio:** Ejecutar `pg_dump --format=custom` de la base actual y verificar su suma `SHA-256`.
2. **Pre-chequeo de colisiones de correo (solo lectura):**
   ```sql
   SELECT lower(btrim(email)), count(*) FROM public.perfiles GROUP BY 1 HAVING count(*) > 1;
   ```
   Confirmar que devuelve `0` filas.
3. **Aplicar migraciones en orden:** Si la instancia es nueva, aplicar `001` $\rightarrow$ `002` $\rightarrow$ `003` $\rightarrow$ `004_auth_runtime_access.sql`. Si ya tiene `001..003`, aplicar únicamente `004_auth_runtime_access.sql`.
4. **Configurar contraseñas fuertes e independientes para los roles SQL** (fuera del repositorio, usando gestor de secretos):
   ```sql
   ALTER ROLE app_runtime WITH LOGIN PASSWORD '<CLAVE_CSPRNG_RUNTIME>';
   ALTER ROLE app_user_admin WITH LOGIN PASSWORD '<CLAVE_CSPRNG_ADMIN>';
   GRANT CONNECT ON DATABASE postgres TO app_runtime, app_user_admin;
   ```
5. **Aprovisionar las 3 cuentas operativas reales** mediante `python -m app.cli.bootstrap_users provision` (prompt interactivo oculto, conectando con `ADMIN_DATABASE_URL` de `app_user_admin`).
6. **Configurar `DATABASE_URL` del backend en EC2** utilizando exclusivamente el usuario `app_runtime` con `sslmode=require` y validar `GET /ready` $\rightarrow$ `200`.

---

## 19. Procedimiento de recuperación y continuidad operativa

1. **Respaldo integral (`deploy/scripts/backup.sh`):** Exporta mediante `pg_dump --format=custom` tanto `public` como `app_auth` (`credenciales` y funciones), valida el catálogo del archivo y registra `SHA-256` antes de subir a `AWS_S3_BACKUP_BUCKET`.
2. **Restauración verificada (`deploy/scripts/restore.sh`):** Descarga y verifica `SHA-256`, restaura sobre una base vacía marcada explícitamente, reaplica las revocaciones a `PUBLIC` y los `GRANT` de `app_runtime`/`app_user_admin`, y comprueba conteos, secuencias y `app_auth.check_schema_ready()`.
3. **Reconciliación en caja ante corte de red (`503 COMMIT_UNCERTAIN`):** El frontend conserva el carrito y el `X-Idempotency-Key` activo e instruye al cajero verificar el historial de ventas al restablecerse la conexión; si el cobro se repite con la misma llave de idempotencia, PostgreSQL devuelve el ticket original sin duplicar la venta.

---

## 20. Riesgos residuales y limitaciones conocidas

1. **Almacenamiento del JWT en `localStorage`:** Mantenido por compatibilidad con la arquitectura SPA/PWA y el runner E2E de CI (`run-ci.mjs`). Mitigado mediante CSP estricta en borde (`script-src 'self'`, `object-src 'none'`), ausencia de dependencias JS externas, TTL acotado al turno (8 h) y verificación de cuenta activa en base de datos en cada petición.
2. **Limitador de intentos de login en instancia única:** El contador por IP vive en memoria del worker único de Uvicorn complementado por `failed_attempts`/`locked_until` persistidos por cuenta en `app_auth.credenciales`. Si en el futuro se escalara horizontalmente a múltiples réplicas, deberá externalizarse el rate limit por IP al proxy o Redis.
3. **Vulnerabilidades sin parche upstream en `python:3.12-slim` (Debian 13):** Requieren reconstrucción y nuevo escaneo Trivy cuando Debian publique actualizaciones de `util-linux`, `openssl` y `sqlite3`.
4. **Validación pendiente en arquitectura y red reales de AWS:** Los ensayos de `INIT-001` se ejecutaron en contenedores `linux/amd64` locales; deben repetirse sobre la instancia EC2 `t3.small` (`us-east-2`), buckets S3 privados con IAM Instance Profile y enlace TLS hacia Supabase (`us-east-1`).

---

## 21. Condiciones para aprobar el despliegue productivo (`NO-GO` $\rightarrow$ `GO`)

1. Aprobación de infraestructura Cloud (`us-east-2` EC2 `t3.small` AMD64 Ubuntu 24.04 LTS, EBS cifrado, Security Groups e IMDSv2 `HttpTokens=required`).
2. Creación y verificación de buckets S3 privados separados (`AWS_S3_OBJECTS_BUCKET` y `AWS_S3_BACKUP_BUCKET`) accesibles vía IAM Instance Profile sin llaves estáticas.
3. Ejecución controlada de `004_auth_runtime_access.sql` y aprovisionamiento de las 3 cuentas reales en Supabase (`us-east-1`) con respaldo previo verificado.
4. Fusión autorizada a `main`, ejecución exitosa de CI remoto, publicación de imágenes en GHCR por digest inmutable y revisión del escaneo Trivy de esos digests exactos.
5. Configuración de dominio HTTPS real en Cloudflare/Caddy, prueba de respaldo/restauración contra S3 real, activación supervisada de `ALT-06` y firma del [Checklist de go-live](checklist-go-live.md) por Cloud, Desarrollo y DevOps.
