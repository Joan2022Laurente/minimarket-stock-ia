# INIT-001 — Handoff Técnico para Integración Cloud, Supabase y Producción

**Estado actual:** Código de `INIT-001` validado en laboratorio local (`fix/init-001-production-readiness`).
**Decisión para exposición pública:** **`NO-GO`** hasta ejecutar y verificar en entorno real cada bloque de este documento con aprobación humana de Cloud, Desarrollo y DevOps.

---

## 1. Variables productivas requeridas vs variables administrativas

Ningún archivo del repositorio contiene valores reales. Las variables se segregan en cuatro ámbitos operativos independientes (ver matriz completa en [configuracion-entornos.md](../configuracion-entornos.md)):

### 1.1 Orquestación Docker Compose en EC2 (`/etc/buenvecino/compose.env`, permisos `0600`)
- **Imágenes inmutables por digest GHCR:** `BACKEND_IMAGE=ghcr.io/<org>/minimarket-stock-ia-backend@sha256:...`, `FRONTEND_IMAGE=ghcr.io/<org>/minimarket-stock-ia-frontend@sha256:...`
- **Borde Caddy HTTPS:** `SITE_ADDRESS=<fqdn-autorizado>`, `ACME_EMAIL=<correo-operaciones>`, `ACME_CA=staging` *(cambiar a `production` solo tras validar resolución DNS y HTTP-01/TLS-ALPN-01)*.
- **Monitoreo:** `GRAFANA_ADMIN_USER=admin`, `GRAFANA_ADMIN_PASSWORD=<CSPRNG>`, `MONITORING_ENVIRONMENT=produccion`, `MONITORING_TEXTFILE_DIR=/var/lib/buenvecino/textfile`.
- **Servicio `backend`:**
  - `ENVIRONMENT=production`
  - `APP_DB_MODE=postgres`
  - `DATABASE_URL=postgresql://app_runtime.<project_ref>:<CLAVE_RUNTIME>@<host-pooler-o-directo>:5432/postgres?sslmode=require`
  - `SECRET_KEY=<CSPRNG_MIN_48_BYTES_URLSAFE>`
  - `ALLOWED_ORIGINS=["https://<fqdn-autorizado>"]`
  - `FILE_STORAGE_MODE=s3`
  - `AWS_REGION=us-east-2`
  - `AWS_S3_OBJECTS_BUCKET=<bucket-privado-objetos>`
  - **Prohibido definir:** `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `ADMIN_DATABASE_URL`, `AWS_S3_BACKUP_BUCKET`.

### 1.2 Exclusivas del CLI administrativo (sesión efímera, fuera de Compose)
- `ENVIRONMENT=production`
- `ADMIN_DATABASE_URL=postgresql://app_user_admin.<project_ref>:<CLAVE_ADMIN>@<host-pooler-o-directo>:5432/postgres?sslmode=require`
- Consumida únicamente por `python -m app.cli.bootstrap_users`.

### 1.3 Unidades `systemd` del host EC2
- **`/etc/buenvecino/backup.env` (`0600`):** `AWS_REGION=us-east-2`, `AWS_S3_BACKUP_BUCKET=<bucket-privado-backups>`, `BACKUP_PG_SERVICE=buenvecino_backup`, `PGSERVICEFILE=/etc/buenvecino/.pg_service.conf` (`0600`), `PGPASSFILE=/etc/buenvecino/.pgpass` (`0600`), `BACKUP_WORK_DIR=/var/lib/buenvecino/backup` (`0700`), `BACKUP_TIMEZONE=America/Lima`, `MONITORING_TEXTFILE_DIR=/var/lib/buenvecino/textfile`.
- **`/etc/buenvecino/probe.env` (`0600`):** `PROBE_URL=https://<fqdn-autorizado>/`, `MONITORING_TEXTFILE_DIR=/var/lib/buenvecino/textfile`.

### 1.4 Procedimiento de generación segura de secretos
Ejecutar en estación administrativa limpia sin guardar historial de shell (`HISTFILE=/dev/null`):
```bash
# SECRET_KEY JWT (64 caracteres URL-safe ~= 384 bits de entropía CSPRNG)
python3 -c "import secrets; print(secrets.token_urlsafe(48))"

# Contraseñas independientes para app_runtime, app_user_admin y GRAFANA_ADMIN_PASSWORD (evitar #, %, @, / sin codificar en URLs)
python3 -c "import secrets, string; alphabet = string.ascii_letters + string.digits + '_-!~'; print(''.join(secrets.choice(alphabet) for _ in range(32)))"
```

---

## 2. Migración controlada `004_auth_runtime_access.sql` en Supabase (`us-east-1`)

### 2.1 Precondiciones y respaldo previo
1. Ventana de mantenimiento aprobada sin cajeros operando.
2. Ejecutar y verificar un respaldo `pg_dump --format=custom` previo de la base en Supabase (`SHA-256` comprobado).
3. Verificar en modo solo lectura que no existan correos duplicados al normalizar:
   ```sql
   SELECT lower(btrim(email)) AS norm_email, count(*)
   FROM public.perfiles
   GROUP BY 1
   HAVING count(*) > 1;
   ```
   Debe retornar **`0` filas**.

### 2.2 Aplicación de la migración y creación de credenciales de roles SQL
1. Conectar como rol propietario de migraciones (`postgres` en Supabase SQL Editor o `psql` administrativo con `sslmode=verify-full`) y aplicar [`db/migrations/004_auth_runtime_access.sql`](../../db/migrations/004_auth_runtime_access.sql).
2. Asignar `LOGIN` y contraseñas CSPRNG distintas a cada rol operativo:
   ```sql
   ALTER ROLE app_runtime WITH LOGIN PASSWORD '<CLAVE_CSPRNG_APP_RUNTIME>';
   ALTER ROLE app_user_admin WITH LOGIN PASSWORD '<CLAVE_CSPRNG_APP_USER_ADMIN>';
   GRANT CONNECT ON DATABASE postgres TO app_runtime, app_user_admin;
   ```

### 2.3 Compatibilidad esperada y comprobaciones pendientes en Supabase real
- **Permisos para `CREATE ROLE` y `ALTER ROLE`:** En Supabase PostgreSQL administrado, el rol `postgres` dispone de `CREATEROLE` para crear roles de aplicación (`app_runtime`, `app_user_admin`). Debe comprobarse en la instancia real que Supavisor (Session Pooler `:5432`) acepte autenticación SCRAM-SHA-256 con el formato `app_runtime.<project_ref>` y `app_user_admin.<project_ref>`.
- **Compatibilidad con Supabase Session Pooler (`:5432`) y Transaction Pooler (`:6543`):**
  - Se recomienda **Session Pooler (`:5432` IPv4/IPv6 con TLS `sslmode=require` o `verify-full`)** para la baja concurrencia de una instancia EC2 (`--workers 1`).
  - Aun así, el diseño de `DatabaseManager.transaction()` es **100 % seguro ante reutilización de conexiones** tanto en Session Pooler como en Transaction Pooler: utiliza exclusivamente `set_config(..., is_local=true)` y `pg_advisory_xact_lock(...)` (ambos de ámbito estrictamente transaccional, limpiados automáticamente por PostgreSQL en cada `COMMIT` o `ROLLBACK`), sin cursores de sesión ni `PREPARE` persistentes.
- **Titularidad de funciones `SECURITY DEFINER`:** Deben quedar como propiedad del rol propietario de las tablas (`postgres` en migración), con `SET search_path = pg_catalog, public, app_auth, pg_temp` ya fijado en `004_auth_runtime_access.sql`.

---

## 3. Modelo de confianza SQL, aprovisionamiento de usuarios y ciclo de vida JWT

### 3.1 Modelo de confianza de `app.current_user_id` y límites de `app_runtime`
- **Entre solicitudes legítimas:** `set_config('app.current_user_id', ..., true)` aísla las transacciones concurrentes de cajeros bajo RLS y se restablece a vacío (`''`) al finalizar la transacción.
- **Ante un hipotético compromiso total del contenedor backend / credencial `app_runtime`:** Las variables GUC `app.*` las fija el propio cliente `app_runtime`, por lo que **no sustituyen la protección contra compromiso total del backend** respecto de las filas a las que `app_runtime` puede acceder cambiando `app.current_user_id`. Sin embargo, la separación de privilegios en `004_auth_runtime_access.sql` **sí contiene el radio de impacto** incluso bajo compromiso completo de `app_runtime`:
  1. `app_runtime` **no puede volcar `app_auth.credenciales`** (`SELECT` revocado; solo puede consultar un correo individual vía `get_login_challenge(email)`).
  2. `app_runtime` **no puede crear usuarios, cambiar roles, reactivar cuentas ni restablecer contraseñas** (funciones `admin_*` exclusivas de `app_user_admin`).
  3. `app_runtime` **no puede borrar historial transaccional** (`DELETE` revocado en `ventas`, `detalle_ventas`, `movimientos_inventario`, `productos` y `perfiles`) ni ejecutar DDL.

### 3.2 Verificación SQL obligatoria tras aplicar `004`
Ejecutar en Supabase antes de abrir tráfico:
```sql
SELECT rolname, rolsuper, rolbypassrls, rolcreaterole, rolcreatedb
FROM pg_roles WHERE rolname IN ('app_runtime', 'app_user_admin');
-- Esperado: todas las columnas booleanas en FALSE para ambos roles.

SELECT
  has_table_privilege('app_runtime', 'app_auth.credenciales', 'SELECT') AS runtime_reads_hashes,
  has_table_privilege('anon', 'app_auth.credenciales', 'SELECT') AS anon_reads_hashes,
  has_table_privilege('authenticated', 'app_auth.credenciales', 'SELECT') AS auth_reads_hashes,
  has_table_privilege('app_runtime', 'public.ventas', 'DELETE') AS runtime_deletes_sales,
  has_function_privilege('app_runtime', 'app_auth.admin_provision_user(uuid,text,text,text,text,smallint)', 'EXECUTE') AS runtime_provisions;
-- Esperado: todas las columnas en FALSE.
```

### 3.3 Aprovisionamiento del administrador y los dos cajeros
Ejecutar de forma interactiva (entrada oculta de contraseña por `getpass`, sin argumentos `--password`):
```bash
# 1. Administrador (conservando UUID histórico si ya existe en public.perfiles)
docker run --rm -it --entrypoint python \
  -e ENVIRONMENT=production \
  -e ADMIN_DATABASE_URL="postgresql://app_user_admin.<project_ref>:<CLAVE_ADMIN>@<host>:5432/postgres?sslmode=require" \
  "$BACKEND_IMAGE" -m app.cli.bootstrap_users provision \
  --email <correo-admin> --nombre "<Nombre Admin>" --rol administrador

# 2. Cajero 1 y Cajero 2 (repetir con correos y contraseñas individuales distintas)
docker run --rm -it --entrypoint python \
  -e ENVIRONMENT=production \
  -e ADMIN_DATABASE_URL="postgresql://app_user_admin.<project_ref>:<CLAVE_ADMIN>@<host>:5432/postgres?sslmode=require" \
  "$BACKEND_IMAGE" -m app.cli.bootstrap_users provision \
  --email <correo-cajero1> --nombre "<Nombre Cajero 1>" --rol cajero
```

### 3.4 Efecto sobre JWT previamente emitidos
| Acción administrativa | Efecto sobre JWT ya emitidos (antes de expirar a las 8 h) |
|---|---|
| `bootstrap_users deactivate --email ...` | **Revocación inmediata (`401`)** en la siguiente petición protegida (`activo = false` en `get_active_profile`). |
| `bootstrap_users reset-password --email ...` | **Revocación inmediata (`401`)** de todos los JWT emitidos antes del cambio (`password_updated_at > token.iat_us`). |
| Cambio de `rol` en `public.perfiles` | **Aplicación inmediata** del nuevo rol desde base de datos (el claim `rol` del JWT no prevalece). |

---

## 4. Requisitos AWS (EC2, IAM Instance Profile, S3 e IMDSv2) y Coordinación de ADRs

### 4.1 Instancia EC2 e IMDSv2 para contenedores Docker
- **Instancia objetivo aprobada:** AWS `us-east-2`, `t3.small` (`linux/amd64`), Ubuntu 24.04 LTS, volumen EBS cifrado.
- **Requisito crítico IMDSv2 con Docker Compose:** Configurar en la instancia EC2:
  - `HttpTokens = required` (bloquea IMDSv1).
  - **`HttpPutResponseHopLimit = 2`** (imprescindible para que el paquete `PUT` del token de sesión IMDSv2 atraviese el salto extra del bridge `red-web` desde el contenedor `backend` hacia `169.254.169.254`; con `HopLimit = 1` `boto3` dentro del contenedor no podrá obtener credenciales temporales del Instance Profile, mientras los scripts del host sí funcionarían).

### 4.2 Buckets S3 privados separados y permisos mínimos IAM Instance Profile
Ambos buckets en `us-east-2` deben tener **Block Public Access = ON (los 4 controles)**, **SSE-S3 (`AES256`)** y **Bucket Versioning = Enabled**:

1. **Bucket de objetos (`AWS_S3_OBJECTS_BUCKET`):**
   - `s3:PutObject`, `s3:GetObject`, `s3:DeleteObject` restringidos a `arn:aws:s3:::<AWS_S3_OBJECTS_BUCKET>/productos/*` y `arn:aws:s3:::<AWS_S3_OBJECTS_BUCKET>/comprobantes/*`.
2. **Bucket de respaldos (`AWS_S3_BACKUP_BUCKET`):**
   - `s3:PutObject`, `s3:GetObject`, `s3:GetObjectVersion` restringidos a `arn:aws:s3:::<AWS_S3_BACKUP_BUCKET>/backups/daily/*` y `arn:aws:s3:::<AWS_S3_BACKUP_BUCKET>/backups/weekly/*` (sin `s3:DeleteObject` desde el perfil operativo ordinario; expiración gestionada por S3 Lifecycle Policy).
3. **Permiso de listado mínimo (si aplica a preflight):** `s3:GetBucketLocation` sobre ambos buckets.

### 4.3 Puertos y conectividad de red
- **Ingreso público (Security Group):** Únicamente `TCP 80` y `TCP 443` hacia Caddy (o restringido a rangos Cloudflare si se activa proxy naranja con TLS Full Strict).
- **Administración:** Preferentemente AWS Systems Manager Session Manager (sin abrir `TCP 22`), o `TCP 22` restringido al `/32` administrativo con túnel local hacia `127.0.0.1:3000` (Grafana).
- **Puertos internos (nunca expuestos en SG):** Nginx frontend (`8080/tcp` en `red-web`), FastAPI (`8000/tcp` en `red-web` y `red-monitoreo`), Prometheus (`9090/tcp`), Node Exporter (`9100/tcp`), cAdvisor (`8080/tcp`). Caddy productivo bloquea públicamente `/health`, `/ready`, `/metrics`, `/uploads/*`, `/docs`, `/redoc` y `/api/v1/openapi.json` (`404`).
- **Egreso requerido desde EC2:** `443/tcp` hacia S3 (`us-east-2`), GHCR (`ghcr.io` / `pkg-containers.githubusercontent.com`), Let's Encrypt ACME y `5432/tcp` TLS hacia Supabase (`us-east-1`).

### 4.4 Coordinación documental entre ADRs (`ADR 0001`, `ADR 0004` y rama `infra/aws-demo`)
1. **Arquitectura de CPU (`ADR 0001` vs arquitectura aprobada):** [`0001-aws-graviton-provider.md`](../adrs/0001-aws-graviton-provider.md) propuso originalmente instancias Graviton (`arm64`), mientras que la definición operativa vigente para la demostración académica fija **EC2 `t3.small` AMD64 (`x86_64`)** en `us-east-2`. Todo el código de `INIT-001` (`PBKDF2-HMAC-SHA256` stdlib, `psycopg2-binary`, `lightgbm`) es compatible con ambas arquitecturas, pero los digests OCI publicados y escaneados en GHCR deben coincidir exactamente con la arquitectura real de la EC2 (`linux/amd64`).
2. **Numeración de ADRs al integrar ramas:** En `infra/aws-demo` existen actualmente `0001..0003`. Si el carril Cloud añade un ADR propio con prefijo `0004-*` antes de fusionar ambas ramas en `main`, quien ejecute el merge deberá renombrar secuencialmente el ADR entrante a `0005-*` actualizando sus enlaces relativos, sin alterar las decisiones técnicas de [`0004-autenticacion-jwt-y-acceso-runtime-postgresql.md`](../adrs/0004-autenticacion-jwt-y-acceso-runtime-postgresql.md).

---

## 5. Estrategia de recuperación, continuidad y rollback compatible con `004`

1. **Compatibilidad de esquema para rollback de aplicación:**
   - La migración `004_auth_runtime_access.sql` es **estrictamente aditiva** sobre `public` (conserva las 8 tablas, todas las columnas previas y la firma exacta `public.registrar_venta(varchar, uuid, text, varchar, numeric, jsonb)`).
   - **Importante:** No debe hacerse rollback a una imagen anterior al cierre de `INIT-001` en producción porque las imágenes previas contienen `exit 78` incondicional en `docker-entrypoint.sh`. Una vez promovida la primera versión post-`INIT-001` (`release-1`), futuros rollbacks (`release-2` $\rightarrow$ `release-1`) mediante `deploy/scripts/rollback.sh` conservarán compatibilidad plena con el esquema `004`.
2. **Respaldo y restauración (`app_auth` incluido):**
   - `deploy/scripts/backup.sh` detecta y respalda automáticamente `public` + `app_auth` (`credenciales`, funciones y secuencias) verificando el TOC y el `SHA-256` en S3 antes de actualizar `backup_last_success_timestamp`.
   - `deploy/scripts/restore.sh` restaura ambos esquemas en una base desechable verificada, reaplica `REVOKE ALL ... FROM PUBLIC` y los `GRANT` granulares de `app_runtime` y `app_user_admin`, y comprueba `app_auth.check_schema_ready()`.

---

## 6. Pendientes formales de integración productiva y condiciones antes de Go-Live

> [!WARNING]
> Las métricas de latencia k6 reportadas en `INIT-009` (`P95` 4,37–17,58 ms) se midieron contra el modo `memory` en Docker Desktop local y **no constituyen evidencia de rendimiento productivo**. Deben repetirse en EC2 (`us-east-2`) contra PostgreSQL real en Supabase (`us-east-1`) con TLS activo.

### 6.1 Seguimientos técnicos registrados para la fase de integración productiva
1. **Incremento de iteraciones OWASP en `PBKDF2-HMAC-SHA256`:** Actualizar el parámetro `PBKDF2_ITERATIONS` de `310 000` a **`600 000` iteraciones** (recomendación OWASP vigente para `PBKDF2-HMAC-SHA256`), incrementando `CURRENT_HASH_VERSION` para que `needs_rehash()` migre los hashes de forma transparente y midiendo el tiempo de verificación en la instancia `t3.small` real.
2. **Verificación estricta de certificado TLS en Supabase (`sslmode=verify-full`):** Configurar `DATABASE_URL` y `ADMIN_DATABASE_URL` en producción con `sslmode=verify-full` y `sslrootcert` apuntando a la CA oficial de Supabase verificada en el host/contenedor.
3. **Evaluación formal de las `54` ocurrencias `HIGH` residuales del backend:** Auditar formalmente en comité (Desarrollo, DevOps y Cloud) las 53 ocurrencias sin parche upstream de Debian 13 y la ocurrencia en metadata vendored antes de autorizar la promoción en GHCR, reconstruyendo si Debian publica parches de seguridad.
4. **Repetición integral de pruebas E2E y de rendimiento sobre la versión integrada:** Ejecutar nuevamente la suite Playwright E2E y las pruebas de carga/latencia k6 sobre el entorno integrado real (EC2 + Caddy TLS + S3 + Supabase).

### 6.2 Secuencia operativa previa al corte (`NO-GO` $\rightarrow$ `GO`)
1. Ejecutar `deploy/scripts/ec2-preflight.sh --contract <contrato-real> --identity --supabase-tls` en la EC2 `t3.small` y obtener salida `0`.
2. Aplicar `004_auth_runtime_access.sql` en Supabase tras respaldo verificado, validar la consulta de privilegios de la sección 3.2 y aprovisionar el administrador y los 2 cajeros reales.
3. Publicar imágenes desde `main` en GHCR por digest, completar la evaluación formal de las 54 ocurrencias `HIGH` residuales y desplegar con TLS real (`sslmode=verify-full` hacia PostgreSQL).
4. Ejecutar en AWS:
   - Prueba funcional autenticada y suite E2E completa de caja, aislamiento entre los 2 cajeros, subida/lectura privada de imagen y comprobante en S3 vía IAM Instance Profile (`HopLimit=2`).
   - Prueba controlada de pérdida/bloqueo temporal de egreso hacia Supabase confirmando `/health=200`, `/ready=503` y ventas `503` con recuperación automática.
   - Prueba real de `backup.sh --storage s3` y `restore.sh --storage s3` en base desechable midiendo RPO/RTO reales, tras lo cual se despausa `ALT-06`.
   - Ensayo k6 de rendimiento sobre la versión integrada midiendo latencia `P95 < 1 s` inter-región (`us-east-2` $\rightarrow$ `us-east-1`).
5. Firma conjunta de Cloud, Desarrollo y DevOps en [`checklist-go-live.md`](checklist-go-live.md).
