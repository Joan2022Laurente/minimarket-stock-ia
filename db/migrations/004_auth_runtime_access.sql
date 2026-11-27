-- ==============================================================================
-- 004_auth_runtime_access.sql
-- INIT-001: Credenciales persistentes privadas, rol runtime de mínimo privilegio,
-- políticas RLS efectivas, integridad transaccional e idempotencia de ventas.
-- Migración aditiva (sin DROP TABLE ni TRUNCATE).
-- ==============================================================================

-- 1. Roles dedicados de ejecución y aprovisionamiento (sin SUPERUSER ni BYPASSRLS)
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'app_runtime') THEN
        CREATE ROLE app_runtime NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE INHERIT NOREPLICATION NOBYPASSRLS;
    ELSE
        ALTER ROLE app_runtime NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
    END IF;

    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'app_user_admin') THEN
        CREATE ROLE app_user_admin NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE INHERIT NOREPLICATION NOBYPASSRLS;
    ELSE
        ALTER ROLE app_user_admin NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
    END IF;
END
$$;

-- 2. Normalización y detección previa de colisiones de correo en public.perfiles
DO $$
DECLARE
    v_collision_email TEXT;
BEGIN
    SELECT lower(btrim(email))
    INTO v_collision_email
    FROM public.perfiles
    GROUP BY lower(btrim(email))
    HAVING count(*) > 1
    LIMIT 1;

    IF v_collision_email IS NOT NULL THEN
        RAISE EXCEPTION 'ERR_EMAIL_COLLISION: Colisión detectada al normalizar correos en public.perfiles (%)', v_collision_email
            USING ERRCODE = '23505';
    END IF;
END
$$;

UPDATE public.perfiles
SET email = lower(btrim(email)),
    updated_at = now()
WHERE email <> lower(btrim(email));

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'chk_perfiles_email_normalizado'
          AND conrelid = 'public.perfiles'::regclass
    ) THEN
        ALTER TABLE public.perfiles
            ADD CONSTRAINT chk_perfiles_email_normalizado
            CHECK (email = lower(btrim(email)) AND length(email) >= 5 AND position('@' IN email) > 1);
    END IF;
END
$$;

CREATE UNIQUE INDEX IF NOT EXISTS uq_perfiles_email_norm
    ON public.perfiles (lower(btrim(email)));

-- 3. Columnas aditivas para imágenes de catálogo, idempotencia de ventas y comprobantes
ALTER TABLE public.productos
    ADD COLUMN IF NOT EXISTS imagen_key TEXT,
    ADD COLUMN IF NOT EXISTS imagen_url TEXT,
    ADD COLUMN IF NOT EXISTS imagen_content_type VARCHAR(50);

CREATE SEQUENCE IF NOT EXISTS public.ventas_ticket_seq
    START WITH 1
    INCREMENT BY 1
    MINVALUE 1
    NO MAXVALUE
    CACHE 1;

DO $$
DECLARE
    v_max_id BIGINT;
    v_seq_val BIGINT;
BEGIN
    SELECT COALESCE(MAX(id), 0) INTO v_max_id FROM public.ventas;
    SELECT last_value INTO v_seq_val FROM public.ventas_ticket_seq;
    IF v_max_id > v_seq_val THEN
        PERFORM setval('public.ventas_ticket_seq', v_max_id, true);
    END IF;
END
$$;

ALTER TABLE public.ventas
    ADD COLUMN IF NOT EXISTS idempotency_key VARCHAR(64),
    ADD COLUMN IF NOT EXISTS comprobante_key TEXT;

CREATE UNIQUE INDEX IF NOT EXISTS uq_ventas_usuario_idempotency
    ON public.ventas (usuario_id, idempotency_key)
    WHERE idempotency_key IS NOT NULL;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM public.detalle_ventas
        GROUP BY venta_id, producto_id
        HAVING count(*) > 1
    ) THEN
        CREATE UNIQUE INDEX IF NOT EXISTS uq_detalle_ventas_venta_producto
            ON public.detalle_ventas (venta_id, producto_id);
    END IF;
END
$$;

-- 4. Esquema privado de credenciales (aislado del esquema public / Data API)
CREATE SCHEMA IF NOT EXISTS app_auth;

CREATE TABLE IF NOT EXISTS app_auth.credenciales (
    usuario_id UUID PRIMARY KEY REFERENCES public.perfiles(id) ON DELETE CASCADE,
    password_hash TEXT NOT NULL CHECK (
        password_hash ~ '^pbkdf2_sha256\$[0-9]{5,7}\$[0-9a-f]{32}\$[0-9a-f]{64}$'
    ),
    hash_version SMALLINT NOT NULL DEFAULT 1 CHECK (hash_version >= 1),
    must_rotate BOOLEAN NOT NULL DEFAULT false,
    failed_attempts INT NOT NULL DEFAULT 0 CHECK (failed_attempts >= 0),
    locked_until TIMESTAMPTZ,
    password_updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_login_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

ALTER TABLE app_auth.credenciales ENABLE ROW LEVEL SECURITY;

-- 5. Contexto transaccional de identidad y funciones auxiliares seguras
CREATE OR REPLACE FUNCTION app_auth.current_user_id()
RETURNS UUID
LANGUAGE plpgsql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog, public, app_auth, pg_temp
AS $$
DECLARE
    v_raw TEXT;
BEGIN
    v_raw := NULLIF(btrim(current_setting('app.current_user_id', true)), '');
    IF v_raw IS NOT NULL THEN
        RETURN v_raw::uuid;
    END IF;
    IF to_regprocedure('auth.uid()') IS NOT NULL THEN
        EXECUTE 'SELECT auth.uid()' INTO v_raw;
        IF v_raw IS NOT NULL AND btrim(v_raw) <> '' THEN
            RETURN v_raw::uuid;
        END IF;
    END IF;
    RETURN NULL;
EXCEPTION
    WHEN invalid_text_representation THEN
        RETURN NULL;
END;
$$;

CREATE OR REPLACE FUNCTION public.get_auth_user_role()
RETURNS TEXT
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog, public, app_auth, pg_temp
AS $$
    SELECT p.rol
    FROM public.perfiles p
    WHERE p.id = app_auth.current_user_id()
      AND p.activo = true;
$$;

-- Verificación ligera de compatibilidad de esquema para /ready sin exponer metadatos sensibles
CREATE OR REPLACE FUNCTION app_auth.check_schema_ready()
RETURNS BOOLEAN
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog, public, app_auth, pg_temp
AS $$
    SELECT (
        to_regclass('public.perfiles') IS NOT NULL
        AND to_regclass('public.productos') IS NOT NULL
        AND to_regclass('public.ventas') IS NOT NULL
        AND to_regclass('public.detalle_ventas') IS NOT NULL
        AND to_regclass('public.movimientos_inventario') IS NOT NULL
        AND to_regclass('public.predicciones') IS NOT NULL
        AND to_regclass('app_auth.credenciales') IS NOT NULL
        AND to_regclass('public.ventas_ticket_seq') IS NOT NULL
        AND to_regprocedure('public.registrar_venta(character varying,uuid,text,character varying,numeric,jsonb)') IS NOT NULL
        AND to_regprocedure('app_auth.get_login_challenge(text)') IS NOT NULL
        AND EXISTS (
            SELECT 1 FROM pg_attribute
            WHERE attrelid = 'public.productos'::regclass
              AND attname = 'imagen_key'
              AND NOT attisdropped
        )
        AND EXISTS (
            SELECT 1 FROM pg_attribute
            WHERE attrelid = 'public.ventas'::regclass
              AND attname = 'idempotency_key'
              AND NOT attisdropped
        )
    );
$$;

-- Desafío de autenticación acotado por email normalizado (app_runtime no puede listar hashes masivamente)
CREATE OR REPLACE FUNCTION app_auth.get_login_challenge(p_email TEXT)
RETURNS TABLE (
    usuario_id UUID,
    nombre TEXT,
    email TEXT,
    rol TEXT,
    activo BOOLEAN,
    password_hash TEXT,
    hash_version SMALLINT,
    failed_attempts INT,
    locked_until TIMESTAMPTZ
)
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog, public, app_auth, pg_temp
AS $$
    SELECT
        p.id AS usuario_id,
        p.nombre,
        p.email,
        p.rol,
        p.activo,
        c.password_hash,
        c.hash_version,
        COALESCE(c.failed_attempts, 0) AS failed_attempts,
        c.locked_until
    FROM public.perfiles p
    LEFT JOIN app_auth.credenciales c ON c.usuario_id = p.id
    WHERE p.email = lower(btrim(p_email))
    LIMIT 1;
$$;

-- Registro atómico del resultado de login y rotación transparente de parámetros de hash
CREATE OR REPLACE FUNCTION app_auth.record_login_result(
    p_usuario_id UUID,
    p_success BOOLEAN,
    p_max_attempts INT DEFAULT 5,
    p_lockout_seconds INT DEFAULT 60,
    p_upgraded_hash TEXT DEFAULT NULL,
    p_new_version SMALLINT DEFAULT NULL
)
RETURNS VOID
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, app_auth, pg_temp
AS $$
BEGIN
    IF p_usuario_id IS NULL THEN
        RETURN;
    END IF;

    IF p_success THEN
        UPDATE app_auth.credenciales
        SET failed_attempts = 0,
            locked_until = NULL,
            last_login_at = clock_timestamp(),
            password_hash = COALESCE(p_upgraded_hash, password_hash),
            hash_version = COALESCE(p_new_version, hash_version),
            password_updated_at = CASE WHEN p_upgraded_hash IS NOT NULL THEN clock_timestamp() ELSE password_updated_at END,
            updated_at = clock_timestamp()
        WHERE usuario_id = p_usuario_id;
    ELSE
        UPDATE app_auth.credenciales
        SET failed_attempts = failed_attempts + 1,
            locked_until = CASE
                WHEN failed_attempts + 1 >= GREATEST(p_max_attempts, 3)
                THEN clock_timestamp() + make_interval(secs => LEAST(GREATEST(p_lockout_seconds, 15), 300))
                ELSE locked_until
            END,
            updated_at = clock_timestamp()
        WHERE usuario_id = p_usuario_id;
    END IF;
END;
$$;

-- Consulta autoritativa del estado actual y marca temporal de credencial (invalida JWT previos a reset de clave)
DROP FUNCTION IF EXISTS app_auth.get_active_profile(UUID);
CREATE OR REPLACE FUNCTION app_auth.get_active_profile(p_usuario_id UUID)
RETURNS TABLE (
    id UUID,
    nombre TEXT,
    email TEXT,
    rol TEXT,
    activo BOOLEAN,
    password_updated_at TIMESTAMPTZ
)
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog, public, app_auth, pg_temp
AS $$
    SELECT p.id, p.nombre, p.email, p.rol, p.activo, c.password_updated_at
    FROM public.perfiles p
    INNER JOIN app_auth.credenciales c ON c.usuario_id = p.id
    WHERE p.id = p_usuario_id
      AND p.activo = true
    LIMIT 1;
$$;

-- Consulta mínima de propietario de venta para distinguir 404 vs 403 sin filtrar datos del ticket
CREATE OR REPLACE FUNCTION app_auth.get_venta_owner(p_venta_id INT)
RETURNS UUID
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog, public, app_auth, pg_temp
AS $$
    SELECT v.usuario_id
    FROM public.ventas v
    WHERE v.id = p_venta_id
    LIMIT 1;
$$;

-- Funciones administrativas exclusivas para app_user_admin (bootstrap CLI interno)
CREATE OR REPLACE FUNCTION app_auth.admin_provision_user(
    p_id UUID,
    p_nombre TEXT,
    p_email TEXT,
    p_rol TEXT,
    p_password_hash TEXT,
    p_hash_version SMALLINT DEFAULT 1
)
RETURNS UUID
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, app_auth, pg_temp
AS $$
DECLARE
    v_norm_email TEXT := lower(btrim(p_email));
    v_clean_nombre TEXT := btrim(p_nombre);
    v_existing_id UUID;
    v_target_id UUID;
    v_ts TIMESTAMPTZ := clock_timestamp();
BEGIN
    IF v_norm_email IS NULL OR length(v_norm_email) < 5 OR position('@' IN v_norm_email) <= 1 THEN
        RAISE EXCEPTION 'ERR_EMAIL_INVALIDO: Correo electrónico inválido.' USING ERRCODE = '22023';
    END IF;
    IF v_clean_nombre IS NULL OR length(v_clean_nombre) < 2 THEN
        RAISE EXCEPTION 'ERR_NOMBRE_INVALIDO: El nombre debe tener al menos 2 caracteres.' USING ERRCODE = '22023';
    END IF;
    IF p_rol NOT IN ('administrador', 'cajero') THEN
        RAISE EXCEPTION 'ERR_ROL_INVALIDO: Rol "%" no permitido.', p_rol USING ERRCODE = '22023';
    END IF;

    SELECT id INTO v_existing_id
    FROM public.perfiles
    WHERE email = v_norm_email
    FOR UPDATE;

    IF v_existing_id IS NOT NULL THEN
        IF p_id IS NOT NULL AND p_id <> v_existing_id THEN
            RAISE EXCEPTION 'ERR_CONFLICTO_PERFIL: El correo % ya pertenece a otro ID histórico (%).', v_norm_email, v_existing_id
                USING ERRCODE = '23505';
        END IF;
        IF EXISTS (SELECT 1 FROM app_auth.credenciales WHERE usuario_id = v_existing_id) THEN
            RAISE EXCEPTION 'ERR_CREDENCIAL_EXISTENTE: El usuario % ya posee credenciales activas. Use reset-password.', v_norm_email
                USING ERRCODE = '23505';
        END IF;
        v_target_id := v_existing_id;
        UPDATE public.perfiles
        SET nombre = v_clean_nombre,
            rol = p_rol,
            activo = true,
            updated_at = v_ts
        WHERE id = v_target_id;
    ELSE
        v_target_id := COALESCE(p_id, gen_random_uuid());
        IF EXISTS (SELECT 1 FROM public.perfiles WHERE id = v_target_id) THEN
            RAISE EXCEPTION 'ERR_ID_OCUPADO: El UUID % ya está asignado a otro perfil.', v_target_id
                USING ERRCODE = '23505';
        END IF;
        INSERT INTO public.perfiles (id, nombre, email, rol, activo, created_at, updated_at)
        VALUES (v_target_id, v_clean_nombre, v_norm_email, p_rol, true, v_ts, v_ts);
    END IF;

    INSERT INTO app_auth.credenciales (
        usuario_id, password_hash, hash_version, must_rotate, failed_attempts, locked_until, password_updated_at, created_at, updated_at
    ) VALUES (
        v_target_id, p_password_hash, p_hash_version, false, 0, NULL, v_ts, v_ts, v_ts
    );

    RETURN v_target_id;
END;
$$;

CREATE OR REPLACE FUNCTION app_auth.admin_reset_password(
    p_email TEXT,
    p_password_hash TEXT,
    p_hash_version SMALLINT DEFAULT 1
)
RETURNS UUID
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, app_auth, pg_temp
AS $$
DECLARE
    v_norm_email TEXT := lower(btrim(p_email));
    v_user_id UUID;
    v_ts TIMESTAMPTZ := clock_timestamp();
BEGIN
    SELECT id INTO v_user_id
    FROM public.perfiles
    WHERE email = v_norm_email
    FOR UPDATE;

    IF v_user_id IS NULL THEN
        RAISE EXCEPTION 'ERR_USUARIO_NO_ENCONTRADO: No existe un perfil para %.', v_norm_email
            USING ERRCODE = '02000';
    END IF;

    INSERT INTO app_auth.credenciales (
        usuario_id, password_hash, hash_version, must_rotate, failed_attempts, locked_until, password_updated_at, created_at, updated_at
    ) VALUES (
        v_user_id, p_password_hash, p_hash_version, false, 0, NULL, v_ts, v_ts, v_ts
    )
    ON CONFLICT (usuario_id) DO UPDATE
    SET password_hash = EXCLUDED.password_hash,
        hash_version = EXCLUDED.hash_version,
        must_rotate = false,
        failed_attempts = 0,
        locked_until = NULL,
        password_updated_at = v_ts,
        updated_at = v_ts;

    RETURN v_user_id;
END;
$$;

CREATE OR REPLACE FUNCTION app_auth.admin_set_user_active(
    p_email TEXT,
    p_activo BOOLEAN
)
RETURNS UUID
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, app_auth, pg_temp
AS $$
DECLARE
    v_norm_email TEXT := lower(btrim(p_email));
    v_user_id UUID;
BEGIN
    UPDATE public.perfiles
    SET activo = p_activo,
        updated_at = clock_timestamp()
    WHERE email = v_norm_email
    RETURNING id INTO v_user_id;

    IF v_user_id IS NULL THEN
        RAISE EXCEPTION 'ERR_USUARIO_NO_ENCONTRADO: No existe un perfil para %.', v_norm_email
            USING ERRCODE = '02000';
    END IF;

    RETURN v_user_id;
END;
$$;

CREATE OR REPLACE FUNCTION app_auth.admin_list_users()
RETURNS TABLE (
    id UUID,
    nombre TEXT,
    email TEXT,
    rol TEXT,
    activo BOOLEAN,
    has_credential BOOLEAN,
    hash_version SMALLINT,
    last_login_at TIMESTAMPTZ,
    password_updated_at TIMESTAMPTZ
)
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog, public, app_auth, pg_temp
AS $$
    SELECT
        p.id,
        p.nombre,
        p.email,
        p.rol,
        p.activo,
        (c.usuario_id IS NOT NULL) AS has_credential,
        c.hash_version,
        c.last_login_at,
        c.password_updated_at
    FROM public.perfiles p
    LEFT JOIN app_auth.credenciales c ON c.usuario_id = p.id
    ORDER BY p.rol ASC, p.email ASC;
$$;

-- 6. Función transaccional endurecida public.registrar_venta
--    search_path explícito, validación de identidad activa, orden determinístico de locks,
--    consolidación de SKUs repetidos, correlativo por secuencia e idempotencia durable.
CREATE OR REPLACE FUNCTION public.registrar_venta(
    p_numero_ticket VARCHAR(30),
    p_usuario_id UUID,
    p_cajero_nombre TEXT,
    p_metodo_pago VARCHAR(20),
    p_monto_pagado NUMERIC(10, 2),
    p_items JSONB
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, app_auth, pg_temp
AS $$
DECLARE
    v_raw_item RECORD;
    v_item RECORD;
    v_producto RECORD;
    v_perfil RECORD;
    v_existing_venta RECORD;
    v_requested_items JSONB;
    v_existing_items JSONB;
    v_venta_id INT;
    v_ticket VARCHAR(30);
    v_idempotency_key VARCHAR(64);
    v_ctx_user_raw TEXT;
    v_subtotal NUMERIC(10, 2) := 0;
    v_igv NUMERIC(10, 2) := 0;
    v_total NUMERIC(10, 2) := 0;
    v_vuelto NUMERIC(10, 2) := 0;
    v_linea_subtotal NUMERIC(10, 2);
    v_items_procesados INT := 0;
    v_created_at TIMESTAMPTZ := now();
BEGIN
    -- 1. Validación de identidad y estado activo del operador
    IF p_usuario_id IS NULL THEN
        RAISE EXCEPTION 'ERR_USUARIO_NO_AUTORIZADO: Se requiere identidad autenticada para registrar ventas.'
            USING ERRCODE = '42501';
    END IF;

    v_ctx_user_raw := NULLIF(btrim(current_setting('app.current_user_id', true)), '');
    IF pg_has_role(session_user, 'app_runtime', 'MEMBER') AND NOT EXISTS (
        SELECT 1 FROM pg_roles WHERE rolname = session_user AND rolsuper = true
    ) THEN
        IF v_ctx_user_raw IS NULL OR v_ctx_user_raw::uuid <> p_usuario_id THEN
            RAISE EXCEPTION 'ERR_CONTEXTO_IDENTIDAD: Contexto transaccional ausente o no coincide con el usuario autenticado.'
                USING ERRCODE = '42501';
        END IF;
    ELSIF v_ctx_user_raw IS NOT NULL AND v_ctx_user_raw::uuid <> p_usuario_id THEN
        RAISE EXCEPTION 'ERR_CONTEXTO_IDENTIDAD: El usuario de la transacción no coincide con p_usuario_id.'
            USING ERRCODE = '42501';
    END IF;

    SELECT id, nombre, rol, activo
    INTO v_perfil
    FROM public.perfiles
    WHERE id = p_usuario_id;

    IF NOT FOUND OR NOT v_perfil.activo OR v_perfil.rol NOT IN ('administrador', 'cajero') THEN
        RAISE EXCEPTION 'ERR_USUARIO_NO_AUTORIZADO: Usuario inexistente, inactivo o sin rol de caja.'
            USING ERRCODE = '42501';
    END IF;

    -- 2. Validaciones básicas de entrada (antes de verificar replay idempotente)
    IF p_items IS NULL OR jsonb_typeof(p_items) <> 'array' OR jsonb_array_length(p_items) = 0 THEN
        RAISE EXCEPTION 'ERR_CARRITO_VACIO: La venta debe contener al menos un producto.'
            USING ERRCODE = '22023';
    END IF;

    IF p_metodo_pago NOT IN ('efectivo', 'tarjeta', 'yape_plin') THEN
        RAISE EXCEPTION 'ERR_METODO_PAGO_INVALIDO: Método de pago "%" no permitido.', p_metodo_pago
            USING ERRCODE = '22023';
    END IF;

    FOR v_raw_item IN
        SELECT producto_id, cantidad
        FROM jsonb_to_recordset(p_items) AS x(producto_id INT, cantidad INT)
    LOOP
        IF v_raw_item.producto_id IS NULL OR v_raw_item.producto_id <= 0 THEN
            RAISE EXCEPTION 'ERR_PRODUCTO_INVALIDO: Todo ítem debe indicar un producto_id válido.'
                USING ERRCODE = '22023';
        END IF;
        IF v_raw_item.cantidad IS NULL OR v_raw_item.cantidad <= 0 THEN
            RAISE EXCEPTION 'ERR_CANTIDAD_INVALIDA: La cantidad solicitada para el producto ID % debe ser mayor a cero.', v_raw_item.producto_id
                USING ERRCODE = '22003';
        END IF;
    END LOOP;

    -- 3. Idempotencia durable con verificación de equivalencia de carrito y método de pago
    v_idempotency_key := NULLIF(btrim(current_setting('app.idempotency_key', true)), '');
    IF v_idempotency_key IS NOT NULL THEN
        IF length(v_idempotency_key) > 64 THEN
            RAISE EXCEPTION 'ERR_IDEMPOTENCY_KEY_INVALIDA: Longitud máxima 64 caracteres.'
                USING ERRCODE = '22023';
        END IF;
        PERFORM pg_advisory_xact_lock(hashtext(p_usuario_id::text), hashtext(v_idempotency_key));

        SELECT id, numero_ticket, subtotal, igv, total, metodo_pago, monto_pagado, vuelto, created_at
        INTO v_existing_venta
        FROM public.ventas
        WHERE usuario_id = p_usuario_id
          AND idempotency_key = v_idempotency_key
        LIMIT 1;

        IF FOUND THEN
            SELECT COALESCE(
                jsonb_agg(
                    jsonb_build_object('producto_id', grp.producto_id, 'cantidad', grp.cantidad)
                    ORDER BY grp.producto_id ASC
                ),
                '[]'::jsonb
            )
            INTO v_requested_items
            FROM (
                SELECT producto_id, SUM(cantidad)::INT AS cantidad
                FROM jsonb_to_recordset(p_items) AS x(producto_id INT, cantidad INT)
                GROUP BY producto_id
            ) AS grp;

            SELECT COALESCE(
                jsonb_agg(
                    jsonb_build_object('producto_id', dv.producto_id, 'cantidad', dv.cantidad)
                    ORDER BY dv.producto_id ASC
                ),
                '[]'::jsonb
            ),
            count(*)::INT
            INTO v_existing_items, v_items_procesados
            FROM public.detalle_ventas dv
            WHERE dv.venta_id = v_existing_venta.id;

            IF v_existing_venta.metodo_pago <> p_metodo_pago
               OR v_existing_items <> v_requested_items
               OR (p_metodo_pago = 'efectivo' AND (p_monto_pagado IS NULL OR ROUND(p_monto_pagado, 2) <> v_existing_venta.monto_pagado))
            THEN
                RAISE EXCEPTION 'ERR_IDEMPOTENCY_CONFLICT: La clave de idempotencia ya fue utilizada con un carrito o pago diferente.'
                    USING ERRCODE = '23505';
            END IF;

            RETURN jsonb_build_object(
                'success', true,
                'venta_id', v_existing_venta.id,
                'numero_ticket', v_existing_venta.numero_ticket,
                'subtotal', v_existing_venta.subtotal,
                'igv', v_existing_venta.igv,
                'total', v_existing_venta.total,
                'monto_pagado', v_existing_venta.monto_pagado,
                'vuelto', v_existing_venta.vuelto,
                'items_procesados', v_items_procesados,
                'created_at', v_existing_venta.created_at,
                'idempotent_replay', true
            );
        END IF;
    END IF;

    -- 4. Primera pasada con consolidación de SKUs repetidos y bloqueo en orden ascendente de producto_id
    FOR v_item IN
        SELECT producto_id, SUM(cantidad)::INT AS cantidad
        FROM jsonb_to_recordset(p_items) AS x(producto_id INT, cantidad INT)
        GROUP BY producto_id
        ORDER BY producto_id ASC
    LOOP
        SELECT id, nombre, precio_venta, stock_actual, activo
        INTO v_producto
        FROM public.productos
        WHERE id = v_item.producto_id
        FOR UPDATE;

        IF NOT FOUND THEN
            RAISE EXCEPTION 'ERR_PRODUCTO_NO_ENCONTRADO: El producto con ID % no existe.', v_item.producto_id
                USING ERRCODE = '02000';
        END IF;

        IF NOT v_producto.activo THEN
            RAISE EXCEPTION 'ERR_PRODUCTO_INACTIVO: El producto "%" está inactivo para ventas.', v_producto.nombre
                USING ERRCODE = '22000';
        END IF;

        IF v_producto.stock_actual < v_item.cantidad THEN
            RAISE EXCEPTION 'ERR_STOCK_INSUFICIENTE: Stock insuficiente para "%". Solicitado: %, Disponible: %',
                v_producto.nombre, v_item.cantidad, v_producto.stock_actual
                USING ERRCODE = '55000';
        END IF;

        v_linea_subtotal := ROUND((v_producto.precio_venta * v_item.cantidad), 2);
        v_total := v_total + v_linea_subtotal;
        v_items_procesados := v_items_procesados + 1;
    END LOOP;

    -- 5. Desglose tributario (IGV 18% incluido) y validación de pago
    v_subtotal := ROUND((v_total / 1.18), 2);
    v_igv := v_total - v_subtotal;

    IF p_metodo_pago = 'efectivo' THEN
        IF p_monto_pagado IS NULL OR p_monto_pagado < v_total THEN
            RAISE EXCEPTION 'ERR_MONTO_INSUFICIENTE: El monto pagado (%) es menor al total (%)', p_monto_pagado, v_total
                USING ERRCODE = '22003';
        END IF;
        v_vuelto := ROUND((p_monto_pagado - v_total), 2);
    ELSE
        p_monto_pagado := v_total;
        v_vuelto := 0;
    END IF;

    -- 6. Correlativo determinístico por secuencia libre de colisiones por timestamp
    IF p_numero_ticket IS NULL OR btrim(p_numero_ticket) = '' OR p_numero_ticket = 'AUTO' THEN
        v_ticket := 'B001-' || LPAD(nextval('public.ventas_ticket_seq')::text, 8, '0');
    ELSE
        v_ticket := btrim(p_numero_ticket);
    END IF;

    -- 7. Inserción de cabecera de venta
    INSERT INTO public.ventas (
        numero_ticket,
        usuario_id,
        cajero_nombre,
        subtotal,
        igv,
        total,
        metodo_pago,
        monto_pagado,
        vuelto,
        idempotency_key,
        created_at
    ) VALUES (
        v_ticket,
        p_usuario_id,
        COALESCE(NULLIF(btrim(p_cajero_nombre), ''), v_perfil.nombre),
        v_subtotal,
        v_igv,
        v_total,
        p_metodo_pago,
        p_monto_pagado,
        v_vuelto,
        v_idempotency_key,
        v_created_at
    )
    RETURNING id INTO v_venta_id;

    -- 8. Segunda pasada sobre SKUs consolidados en el mismo orden determinístico
    FOR v_item IN
        SELECT producto_id, SUM(cantidad)::INT AS cantidad
        FROM jsonb_to_recordset(p_items) AS x(producto_id INT, cantidad INT)
        GROUP BY producto_id
        ORDER BY producto_id ASC
    LOOP
        SELECT id, nombre, precio_venta, stock_actual
        INTO v_producto
        FROM public.productos
        WHERE id = v_item.producto_id;

        v_linea_subtotal := ROUND((v_producto.precio_venta * v_item.cantidad), 2);

        INSERT INTO public.detalle_ventas (
            venta_id,
            producto_id,
            cantidad,
            precio_unitario,
            subtotal
        ) VALUES (
            v_venta_id,
            v_item.producto_id,
            v_item.cantidad,
            v_producto.precio_venta,
            v_linea_subtotal
        );

        UPDATE public.productos
        SET stock_actual = stock_actual - v_item.cantidad,
            updated_at = now()
        WHERE id = v_item.producto_id;

        INSERT INTO public.movimientos_inventario (
            producto_id,
            tipo,
            cantidad,
            stock_previo,
            stock_posterior,
            motivo,
            referencia_id,
            usuario_id,
            created_at
        ) VALUES (
            v_item.producto_id,
            'venta',
            -v_item.cantidad,
            v_producto.stock_actual,
            v_producto.stock_actual - v_item.cantidad,
            'Venta en caja ticket ' || v_ticket,
            v_venta_id,
            p_usuario_id,
            v_created_at
        );
    END LOOP;

    RETURN jsonb_build_object(
        'success', true,
        'venta_id', v_venta_id,
        'numero_ticket', v_ticket,
        'subtotal', v_subtotal,
        'igv', v_igv,
        'total', v_total,
        'monto_pagado', p_monto_pagado,
        'vuelto', v_vuelto,
        'items_procesados', v_items_procesados,
        'created_at', v_created_at,
        'idempotent_replay', false
    );
END;
$$;

-- 7. Revocación de privilegios por defecto (PUBLIC y roles Data API de Supabase si existen)
REVOKE ALL ON SCHEMA app_auth FROM PUBLIC;
REVOKE ALL ON ALL TABLES IN SCHEMA app_auth FROM PUBLIC;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA app_auth FROM PUBLIC;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA app_auth FROM PUBLIC;
ALTER DEFAULT PRIVILEGES IN SCHEMA app_auth REVOKE ALL ON TABLES FROM PUBLIC;
ALTER DEFAULT PRIVILEGES IN SCHEMA app_auth REVOKE ALL ON SEQUENCES FROM PUBLIC;
ALTER DEFAULT PRIVILEGES IN SCHEMA app_auth REVOKE ALL ON FUNCTIONS FROM PUBLIC;

REVOKE ALL ON ALL TABLES IN SCHEMA public FROM PUBLIC;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM PUBLIC;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA public FROM PUBLIC;

DO $$
DECLARE
    v_role TEXT;
BEGIN
    FOREACH v_role IN ARRAY ARRAY['anon', 'authenticated']
    LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = v_role) THEN
            EXECUTE format('REVOKE ALL ON SCHEMA app_auth FROM %I', v_role);
            EXECUTE format('REVOKE ALL ON ALL TABLES IN SCHEMA app_auth FROM %I', v_role);
            EXECUTE format('REVOKE ALL ON ALL FUNCTIONS IN SCHEMA app_auth FROM %I', v_role);
            EXECUTE format('REVOKE ALL ON ALL TABLES IN SCHEMA public FROM %I', v_role);
            EXECUTE format('REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM %I', v_role);
            EXECUTE format('REVOKE ALL ON ALL FUNCTIONS IN SCHEMA public FROM %I', v_role);
        END IF;
    END LOOP;
END
$$;

-- Retirar políticas heredadas orientadas al Data API directo cuando no hay integración cliente->PostgREST
DROP POLICY IF EXISTS "Lectura de perfiles propios o por admin" ON public.perfiles;
DROP POLICY IF EXISTS "Actualización de perfiles solo por admin" ON public.perfiles;
DROP POLICY IF EXISTS "Lectura de categorías para todos los autenticados" ON public.categorias;
DROP POLICY IF EXISTS "Gestión de categorías solo por administrador" ON public.categorias;
DROP POLICY IF EXISTS "Lectura de proveedores para todos los autenticados" ON public.proveedores;
DROP POLICY IF EXISTS "Gestión de proveedores solo por administrador" ON public.proveedores;
DROP POLICY IF EXISTS "Lectura de catálogo para cajeros y admin" ON public.productos;
DROP POLICY IF EXISTS "Gestión de productos solo por administrador" ON public.productos;
DROP POLICY IF EXISTS "Cajero puede ver sus ventas, Admin puede ver todas" ON public.ventas;
DROP POLICY IF EXISTS "Cajeros y admin pueden insertar ventas" ON public.ventas;
DROP POLICY IF EXISTS "Lectura de detalles de ventas visibles" ON public.detalle_ventas;
DROP POLICY IF EXISTS "Lectura de kardex solo por administrador" ON public.movimientos_inventario;
DROP POLICY IF EXISTS "Lectura y gestión de predicciones solo por administrador" ON public.predicciones;

-- 8. Privilegios granulares por operación para app_runtime y app_user_admin
GRANT USAGE ON SCHEMA public TO app_runtime, app_user_admin;
GRANT USAGE ON SCHEMA app_auth TO app_runtime, app_user_admin;

-- app_runtime: sin DELETE general, sin INSERT/UPDATE sobre perfiles ni acceso directo a app_auth.credenciales
GRANT SELECT ON public.perfiles TO app_runtime;
GRANT SELECT, INSERT, UPDATE ON public.categorias TO app_runtime;
GRANT SELECT, INSERT, UPDATE ON public.proveedores TO app_runtime;
GRANT SELECT, INSERT, UPDATE ON public.productos TO app_runtime;
GRANT SELECT, UPDATE (comprobante_key) ON public.ventas TO app_runtime;
GRANT SELECT ON public.detalle_ventas TO app_runtime;
GRANT SELECT, INSERT ON public.movimientos_inventario TO app_runtime;
GRANT SELECT, INSERT, DELETE ON public.predicciones TO app_runtime;

GRANT USAGE, SELECT ON SEQUENCE
    public.categorias_id_seq,
    public.proveedores_id_seq,
    public.productos_id_seq,
    public.movimientos_inventario_id_seq,
    public.predicciones_id_seq
TO app_runtime;

GRANT EXECUTE ON FUNCTION app_auth.current_user_id() TO app_runtime;
GRANT EXECUTE ON FUNCTION public.get_auth_user_role() TO app_runtime;
GRANT EXECUTE ON FUNCTION app_auth.check_schema_ready() TO app_runtime;
GRANT EXECUTE ON FUNCTION app_auth.get_login_challenge(TEXT) TO app_runtime;
GRANT EXECUTE ON FUNCTION app_auth.record_login_result(UUID, BOOLEAN, INT, INT, TEXT, SMALLINT) TO app_runtime;
GRANT EXECUTE ON FUNCTION app_auth.get_active_profile(UUID) TO app_runtime;
GRANT EXECUTE ON FUNCTION app_auth.get_venta_owner(INT) TO app_runtime;
GRANT EXECUTE ON FUNCTION public.registrar_venta(VARCHAR, UUID, TEXT, VARCHAR, NUMERIC, JSONB) TO app_runtime;

-- app_user_admin: aprovisionamiento y gestión administrativa de identidades únicamente vía funciones controladas
GRANT EXECUTE ON FUNCTION app_auth.admin_provision_user(UUID, TEXT, TEXT, TEXT, TEXT, SMALLINT) TO app_user_admin;
GRANT EXECUTE ON FUNCTION app_auth.admin_reset_password(TEXT, TEXT, SMALLINT) TO app_user_admin;
GRANT EXECUTE ON FUNCTION app_auth.admin_set_user_active(TEXT, BOOLEAN) TO app_user_admin;
GRANT EXECUTE ON FUNCTION app_auth.admin_list_users() TO app_user_admin;
GRANT EXECUTE ON FUNCTION app_auth.check_schema_ready() TO app_user_admin;

-- 9. Políticas RLS efectivas sobre el rol real de ejecución (app_runtime)
DROP POLICY IF EXISTS runtime_perfiles_select ON public.perfiles;
CREATE POLICY runtime_perfiles_select
    ON public.perfiles FOR SELECT
    TO app_runtime
    USING (
        (id = app_auth.current_user_id() AND activo = true)
        OR public.get_auth_user_role() = 'administrador'
    );

DROP POLICY IF EXISTS runtime_categorias_select ON public.categorias;
CREATE POLICY runtime_categorias_select
    ON public.categorias FOR SELECT
    TO app_runtime
    USING (public.get_auth_user_role() IN ('administrador', 'cajero'));

DROP POLICY IF EXISTS runtime_categorias_write ON public.categorias;
CREATE POLICY runtime_categorias_write
    ON public.categorias FOR ALL
    TO app_runtime
    USING (public.get_auth_user_role() = 'administrador')
    WITH CHECK (public.get_auth_user_role() = 'administrador');

DROP POLICY IF EXISTS runtime_proveedores_select ON public.proveedores;
CREATE POLICY runtime_proveedores_select
    ON public.proveedores FOR SELECT
    TO app_runtime
    USING (
        public.get_auth_user_role() IN ('administrador', 'cajero')
        OR current_setting('app.batch_job', true) = 'ml_pipeline'
    );

DROP POLICY IF EXISTS runtime_proveedores_write ON public.proveedores;
CREATE POLICY runtime_proveedores_write
    ON public.proveedores FOR ALL
    TO app_runtime
    USING (public.get_auth_user_role() = 'administrador')
    WITH CHECK (public.get_auth_user_role() = 'administrador');

DROP POLICY IF EXISTS runtime_productos_select ON public.productos;
CREATE POLICY runtime_productos_select
    ON public.productos FOR SELECT
    TO app_runtime
    USING (
        public.get_auth_user_role() IN ('administrador', 'cajero')
        OR current_setting('app.batch_job', true) = 'ml_pipeline'
    );

DROP POLICY IF EXISTS runtime_productos_write ON public.productos;
CREATE POLICY runtime_productos_write
    ON public.productos FOR ALL
    TO app_runtime
    USING (public.get_auth_user_role() = 'administrador')
    WITH CHECK (public.get_auth_user_role() = 'administrador');

DROP POLICY IF EXISTS runtime_ventas_select ON public.ventas;
CREATE POLICY runtime_ventas_select
    ON public.ventas FOR SELECT
    TO app_runtime
    USING (
        (usuario_id = app_auth.current_user_id() AND public.get_auth_user_role() = 'cajero')
        OR public.get_auth_user_role() = 'administrador'
        OR current_setting('app.batch_job', true) = 'ml_pipeline'
    );

DROP POLICY IF EXISTS runtime_ventas_update_comprobante ON public.ventas;
CREATE POLICY runtime_ventas_update_comprobante
    ON public.ventas FOR UPDATE
    TO app_runtime
    USING (
        (usuario_id = app_auth.current_user_id() AND public.get_auth_user_role() = 'cajero')
        OR public.get_auth_user_role() = 'administrador'
    )
    WITH CHECK (
        (usuario_id = app_auth.current_user_id() AND public.get_auth_user_role() = 'cajero')
        OR public.get_auth_user_role() = 'administrador'
    );

DROP POLICY IF EXISTS runtime_detalle_ventas_select ON public.detalle_ventas;
CREATE POLICY runtime_detalle_ventas_select
    ON public.detalle_ventas FOR SELECT
    TO app_runtime
    USING (
        current_setting('app.batch_job', true) = 'ml_pipeline'
        OR EXISTS (
            SELECT 1
            FROM public.ventas v
            WHERE v.id = detalle_ventas.venta_id
              AND (
                  (v.usuario_id = app_auth.current_user_id() AND public.get_auth_user_role() = 'cajero')
                  OR public.get_auth_user_role() = 'administrador'
              )
        )
    );

DROP POLICY IF EXISTS runtime_movimientos_admin ON public.movimientos_inventario;
CREATE POLICY runtime_movimientos_admin
    ON public.movimientos_inventario FOR ALL
    TO app_runtime
    USING (public.get_auth_user_role() = 'administrador')
    WITH CHECK (public.get_auth_user_role() = 'administrador');

DROP POLICY IF EXISTS runtime_predicciones_admin ON public.predicciones;
CREATE POLICY runtime_predicciones_admin
    ON public.predicciones FOR ALL
    TO app_runtime
    USING (
        public.get_auth_user_role() = 'administrador'
        OR current_setting('app.batch_job', true) = 'ml_pipeline'
    )
    WITH CHECK (
        public.get_auth_user_role() = 'administrador'
        OR current_setting('app.batch_job', true) = 'ml_pipeline'
    );
