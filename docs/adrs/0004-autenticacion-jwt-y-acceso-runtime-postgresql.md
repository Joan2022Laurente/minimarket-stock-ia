# ADR 0004: Autenticación JWT Propia Persistente, Rol Runtime de Mínimo Privilegio y Persistencia Fail-Closed

## Estado
Aprobado (INIT-001 — Noviembre 2026)

## Contexto
Durante la preparación del sistema **Minimarket «El Buen Vecino»** (1 administrador y 2 cajeros) para su despliegue de demostración cloud sobre **AWS EC2 + Amazon S3 + Supabase PostgreSQL**, la auditoría de seguridad y producción (**INIT-001**) identificó riesgos estructurales que justificaban mantener bloqueado el arranque productivo (`exit 78`):

1. **Autenticación efímera y credenciales demo:** Los hashes de contraseñas no residían en PostgreSQL sino únicamente en estructuras en memoria inicializadas con contraseñas genéricas (`admin123`, `cajero123`), exponiendo además botones de acceso rápido y registro público en el cliente web.
2. **Brecha entre RLS declarativo y rol de conexión:** Las políticas SQL de `003_rls_policies.sql` dependían de `auth.uid()` y `TO authenticated` (contrato de Supabase Auth / Data API directo), mientras que el backend FastAPI emitía JWT propios y proyectaba conectarse mediante una cadena `DATABASE_URL` cuyo rol por defecto en plantillas (`postgres`) posee `BYPASSRLS`.
3. **Degradación silenciosa a memoria y ausencia de readiness:** Un fallo de conexión a PostgreSQL degradaba el sistema a datos ficticios en memoria sin alertar al operador de caja ni reflejarse en un endpoint `/ready`.

Era necesario decidir entre migrar toda la identidad a un proveedor externo (Supabase Auth o Amazon Cognito) o consolidar la autenticación nativa en FastAPI con persistencia privada en PostgreSQL, separación estricta de roles SQL y comportamiento *fail-closed*.

## Opciones Consideradas

### Opción A: Migrar a Amazon Cognito o Supabase Auth
- **Ventajas:** Delegación completa de emisión de tokens, políticas de contraseñas y rotación de claves asimétricas (JWKS).
- **Desventajas:** Introduce una dependencia de red externa adicional en la validación o refresco de sesiones, obliga a reescribir el flujo de autenticación del frontend y backend, complica los ensayos locales reproducibles sin red (`--network none` / contenedores desechables de CI) y añade sobrecarga de configuración IAM/Cloud fuera del alcance de un sistema interno con 3 operadores fijos (1 administrador y 2 cajeros).

### Opción B (Elegida): Autenticación Propia Endurecida en FastAPI + Esquema Privado `app_auth` + Rol SQL `app_runtime`
- **Ventajas:** Cero dependencias externas adicionales en tiempo de ejecución más allá de PostgreSQL; compatibilidad total con pruebas reproducibles en contenedores aislados y con PostgreSQL gestionado en Supabase; revocación inmediata de cuentas desactivadas; control granular de permisos SQL y RLS efectivo sobre las conexiones reales del backend.
- **Desventajas:** Exige mantener en el repositorio la migración de credenciales, la validación criptográfica de contraseñas y un procedimiento CLI administrativo de aprovisionamiento.

## Decisión
Se adopta la **Opción B** mediante cinco controles arquitectónicos complementarios:

1. **Esquema Privado de Credenciales (`app_auth.credenciales`):**
   - Vinculado por clave foránea (`ON DELETE CASCADE`) a `public.perfiles(id)` conservando los UUID históricos e integridad referencial con `ventas` y `movimientos_inventario`.
   - Aislado fuera del esquema `public` y con `REVOKE ALL` explícito para `PUBLIC`, `anon` y `authenticated`, impidiendo exposición accidental a través del Data API (PostgREST) de Supabase.
   - Almacenamiento exclusivo de hashes `PBKDF2-HMAC-SHA256` (`310 000` iteraciones, salt CSPRNG individual de 128 bits, `hmac.compare_digest` y versión de hash para actualización transparente).

2. **Separación de Roles PostgreSQL (`app_runtime` vs `app_user_admin`):**
   - El backend FastAPI se conecta exclusivamente con `app_runtime` (`NOSUPERUSER`, `NOBYPASSRLS`, sin propiedad de tablas ni `DELETE` sobre `ventas`, `productos` o `movimientos_inventario`, y sin `SELECT` directo sobre `app_auth.credenciales`).
   - El aprovisionamiento inicial, restablecimiento de contraseñas y activación/desactivación de cuentas se ejecuta mediante el comando interno `python -m app.cli.bootstrap_users` usando `app_user_admin` y entrada oculta (`getpass` o `--password-stdin`, prohibiendo `--password` en argumentos de proceso).
   - El acceso a `app_auth.credenciales` ocurre únicamente mediante funciones `SECURITY DEFINER` acotadas con `SET search_path` fijo (`get_login_challenge`, `record_login_result`, `get_active_profile`).

3. **Contrato JWT de Turno y Verificación de Estado Activo y Rotación de Clave:**
   - Tokens `HS256` firmados con `SECRET_KEY` CSPRNG ($\ge 32$ bytes y entropía Shannon verificada en arranque), incluyendo claims obligatorios `sub`, `rol`, `iat`, `iat_us`, `exp`, `iss`, `aud` y `jti`.
   - Expiración predeterminada de **8 horas (`480` minutos)** alineada con un turno operativo de caja, reduciendo la ventana de exposición frente al valor histórico de 12 horas.
   - Cada solicitud autenticada verifica en persistencia (`app_auth.get_active_profile`) que el usuario continúa `activo = true`, obtiene su rol vigente desde la base de datos e invalida inmediatamente cualquier token emitido antes de un restablecimiento de contraseña (`password_updated_at > iat_us`).

4. **Defensa en Profundidad RBAC + RLS Transaccional y Transporte TLS:**
   - En producción, `DATABASE_URL` exige transporte cifrado TLS explícito (`sslmode=require`, `verify-ca` o `verify-full`) y soporta tanto conexión directa como formato de usuario `<rol>.<project_ref>` de Supabase Session Pooler, rechazando `postgres` y `postgres.<project_ref>`.
   - FastAPI aplica RBAC explícito en servicios y esquemas (ocultando `precio_costo` al cajero, restringiendo Kardex/predicciones/CRUD de catálogo al administrador y aislando tickets y comprobantes por `usuario_id`).
   - En cada transacción PostgreSQL, `DatabaseManager.transaction()` fija `set_config('app.current_user_id', ..., true)` (ámbito local a la transacción, sin persistir al reutilizar conexiones en un pooler) para que las políticas RLS `TO app_runtime` y `public.registrar_venta` refuercen el aislamiento en el motor SQL. El rol `app_runtime` mitiga impactos laterales al carecer de lectura directa sobre `app_auth.credenciales`, de ejecución sobre funciones `admin_*` y de `DELETE` sobre tablas operativas.

5. **Persistencia Obligatoria (*Fail-Closed*) y Separación `/health` vs `/ready`:**
   - En producción (`ENVIRONMENT=production`), `APP_DB_MODE=postgres` es obligatorio y cualquier configuración insegura o demo aborta el arranque en `minimarket-entrypoint` con código `78` (`EX_CONFIG`).
   - Ante caída o timeout de PostgreSQL no existe fallback a memoria: las operaciones responden `HTTP 503` (conservando el carrito y la sesión del cajero en el cliente), `GET /health` mantiene `200` (liveness del proceso) y `GET /ready` responde `503` hasta que `SELECT 1` y `app_auth.check_schema_ready()` vuelvan a ser válidos automáticamente.

## Consecuencias
- **Positivas:** Eliminación total de credenciales demo y persistencia ficticia en producción; revocación inmediata de operadores; inmunidad ante exposición de hashes por PostgREST; recuperación automática tras interrupciones transitorias de red hacia Supabase sin reiniciar contenedores ni duplicar cobros gracias a `idempotency_key`.
- **Negativas / Compromisos:** Requiere ejecutar la migración aditiva `004_auth_runtime_access.sql` y aprovisionar las 3 cuentas operativas mediante `bootstrap_users` antes de habilitar tráfico productivo. La sesión en el cliente SPA permanece en `localStorage` por compatibilidad con el contrato PWA/E2E existente, mitigada mediante CSP estricta (`script-src 'self'`), expiración por turno (8 h), validación de estado activo y marca temporal de contraseña en servidor, y exclusión de rutas privadas en el Service Worker.

## Nota de Coordinación con ADRs Cloud (`infra/aws-demo`)
- Mientras [ADR 0001](0001-aws-graviton-provider.md) planteó inicialmente ARM64/Graviton, las primitivas adoptadas en este ADR (`PBKDF2-HMAC-SHA256` en biblioteca estándar Python y SQL/PLpgSQL puro) son agnósticas a la arquitectura y compatibles con la topología aprobada `EC2 t3.small AMD64` (`us-east-2`) + `Supabase` (`us-east-1`). Si la rama concurrente `infra/aws-demo` introduce otro archivo `0004-*` al integrarse en `main`, se renumerará secuencialmente a `0005-*` preservando ambos registros.
