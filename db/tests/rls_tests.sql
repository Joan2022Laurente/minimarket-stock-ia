-- ==============================================================================
-- db/tests/rls_tests.sql
-- Suite de Verificación de Seguridad SQL, Rol Runtime y Políticas RLS (INIT-001)
-- ==============================================================================

DO $$
BEGIN
    RAISE NOTICE '--- INICIANDO VERIFICACIÓN DE POLÍTICAS RLS Y ROL RUNTIME ---';

    -- 1. Verificar que RLS está activo en todas las tablas públicas y privadas
    ASSERT (SELECT relrowsecurity FROM pg_class WHERE oid = 'public.productos'::regclass) = true,
        'FALLO: RLS no está activo en public.productos';
    ASSERT (SELECT relrowsecurity FROM pg_class WHERE oid = 'public.ventas'::regclass) = true,
        'FALLO: RLS no está activo en public.ventas';
    ASSERT (SELECT relrowsecurity FROM pg_class WHERE oid = 'public.detalle_ventas'::regclass) = true,
        'FALLO: RLS no está activo en public.detalle_ventas';
    ASSERT (SELECT relrowsecurity FROM pg_class WHERE oid = 'public.movimientos_inventario'::regclass) = true,
        'FALLO: RLS no está activo en public.movimientos_inventario';
    ASSERT (SELECT relrowsecurity FROM pg_class WHERE oid = 'public.predicciones'::regclass) = true,
        'FALLO: RLS no está activo en public.predicciones';
    ASSERT (SELECT relrowsecurity FROM pg_class WHERE oid = 'public.perfiles'::regclass) = true,
        'FALLO: RLS no está activo en public.perfiles';
    ASSERT (SELECT relrowsecurity FROM pg_class WHERE oid = 'app_auth.credenciales'::regclass) = true,
        'FALLO: RLS no está activo en app_auth.credenciales';

    -- 2. Verificar propiedades de mínimo privilegio en roles dedicados
    ASSERT EXISTS (
        SELECT 1 FROM pg_roles
        WHERE rolname = 'app_runtime'
          AND rolsuper = false
          AND rolbypassrls = false
          AND rolcreatedb = false
          AND rolcreaterole = false
    ), 'FALLO: app_runtime inexistente o con privilegios elevados';

    ASSERT EXISTS (
        SELECT 1 FROM pg_roles
        WHERE rolname = 'app_user_admin'
          AND rolsuper = false
          AND rolbypassrls = false
          AND rolcreatedb = false
          AND rolcreaterole = false
    ), 'FALLO: app_user_admin inexistente o con privilegios elevados';

    -- 3. Verificar que app_runtime NO tiene acceso directo a app_auth.credenciales ni DELETE/INSERT sobre ventas
    ASSERT NOT has_table_privilege('app_runtime', 'app_auth.credenciales', 'SELECT'),
        'FALLO: app_runtime no debe tener SELECT directo sobre app_auth.credenciales';
    ASSERT NOT has_table_privilege('app_runtime', 'public.ventas', 'DELETE'),
        'FALLO: app_runtime no debe tener DELETE sobre public.ventas';
    ASSERT NOT has_table_privilege('app_runtime', 'public.ventas', 'INSERT'),
        'FALLO: app_runtime no debe insertar directamente en public.ventas fuera de registrar_venta';
    ASSERT NOT has_table_privilege('app_runtime', 'public.perfiles', 'INSERT'),
        'FALLO: app_runtime no debe insertar perfiles directamente';
    ASSERT NOT has_function_privilege('app_runtime', 'app_auth.admin_provision_user(uuid,text,text,text,text,smallint)', 'EXECUTE'),
        'FALLO: app_runtime no debe ejecutar funciones administrativas de aprovisionamiento';

    -- 4. Verificar políticas dirigidas a app_runtime y search_path seguro en registrar_venta
    ASSERT (SELECT count(*) FROM pg_policies WHERE schemaname = 'public' AND 'app_runtime' = ANY(roles)) >= 8,
        'FALLO: Políticas RLS para app_runtime incompletas';

    ASSERT EXISTS (
        SELECT 1 FROM pg_proc
        WHERE oid = 'public.registrar_venta(character varying,uuid,text,character varying,numeric,jsonb)'::regprocedure
          AND prosecdef = true
          AND proconfig IS NOT NULL
          AND array_to_string(proconfig, ',') LIKE '%search_path=%'
    ), 'FALLO: registrar_venta carece de search_path explícito';

    ASSERT app_auth.check_schema_ready() = true,
        'FALLO: app_auth.check_schema_ready() devolvió false';
END;
$$;

-- 5. Prueba transaccional efectiva asumiendo SET LOCAL ROLE app_runtime (con ROLLBACK al final)
BEGIN;

INSERT INTO public.perfiles (id, nombre, email, rol, activo) VALUES
    ('00000000-0000-4000-8000-0000000000a1', 'Admin RLS Test', 'admin.rls@test.invalid', 'administrador', true),
    ('00000000-0000-4000-8000-0000000000c1', 'Cajero Uno RLS', 'cajero1.rls@test.invalid', 'cajero', true),
    ('00000000-0000-4000-8000-0000000000c2', 'Cajero Dos RLS', 'cajero2.rls@test.invalid', 'cajero', true),
    ('00000000-0000-4000-8000-0000000000c3', 'Cajero Inactivo', 'inactivo.rls@test.invalid', 'cajero', false)
ON CONFLICT (id) DO NOTHING;

INSERT INTO public.categorias (nombre) VALUES ('Categoria RLS Runtime') ON CONFLICT (nombre) DO NOTHING;
INSERT INTO public.productos (codigo_barras, nombre, categoria_id, precio_costo, precio_venta, stock_actual)
VALUES (
    'RLS-SKU-001',
    'Producto RLS Runtime',
    (SELECT id FROM public.categorias ORDER BY id ASC LIMIT 1),
    2.00,
    5.00,
    10
) ON CONFLICT (codigo_barras) DO NOTHING;

SET LOCAL ROLE app_runtime;

DO $$
DECLARE
    v_prod_id INT;
    v_res_c1 JSONB;
    v_res_c2 JSONB;
    v_res_idem JSONB;
    v_visible INT;
BEGIN
    -- Sin contexto de identidad, app_runtime no ve ventas ni perfiles
    PERFORM set_config('app.current_user_id', '', true);
    ASSERT (SELECT count(*) FROM public.perfiles) = 0, 'FALLO: app_runtime sin identidad vio perfiles';
    ASSERT (SELECT count(*) FROM public.ventas) = 0, 'FALLO: app_runtime sin identidad vio ventas';

    -- Como Cajero 1: puede consultar catálogo, registrar venta con SKU repetido consolidado e idempotencia
    PERFORM set_config('app.current_user_id', '00000000-0000-4000-8000-0000000000c1', true);
    SELECT id INTO v_prod_id FROM public.productos WHERE codigo_barras = 'RLS-SKU-001';
    ASSERT v_prod_id IS NOT NULL, 'FALLO: Cajero 1 no pudo leer catálogo';

    PERFORM set_config('app.idempotency_key', 'idem-rls-c1-001', true);
    v_res_c1 := public.registrar_venta(
        'AUTO',
        '00000000-0000-4000-8000-0000000000c1'::uuid,
        'Cajero Uno RLS',
        'efectivo',
        20.00,
        jsonb_build_array(
            jsonb_build_object('producto_id', v_prod_id, 'cantidad', 1),
            jsonb_build_object('producto_id', v_prod_id, 'cantidad', 2)
        )
    );
    ASSERT (v_res_c1->>'total')::numeric = 15.00, 'FALLO: Consolidación de SKU repetido incorrecta';
    ASSERT (v_res_c1->>'items_procesados')::int = 1, 'FALLO: SKU repetido no consolidó líneas';

    -- Reintento con misma clave idempotente no descuenta stock dos veces
    v_res_idem := public.registrar_venta(
        'AUTO',
        '00000000-0000-4000-8000-0000000000c1'::uuid,
        'Cajero Uno RLS',
        'efectivo',
        20.00,
        jsonb_build_array(jsonb_build_object('producto_id', v_prod_id, 'cantidad', 3))
    );
    ASSERT (v_res_idem->>'idempotent_replay')::boolean = true, 'FALLO: No detectó replay idempotente';
    ASSERT (v_res_idem->>'venta_id')::int = (v_res_c1->>'venta_id')::int, 'FALLO: Replay creó otra venta';
    PERFORM set_config('app.idempotency_key', '', true);

    -- Cajero 1 NO puede modificar productos ni leer Kardex
    UPDATE public.productos SET precio_venta = 99.00 WHERE id = v_prod_id;
    ASSERT (SELECT precio_venta FROM public.productos WHERE id = v_prod_id) = 5.00,
        'FALLO: Cajero 1 pudo alterar precio_venta';
    ASSERT (SELECT count(*) FROM public.movimientos_inventario) = 0,
        'FALLO: Cajero 1 pudo leer movimientos_inventario';

    -- Como Cajero 2: registra su propia venta y NO ve la venta de Cajero 1
    PERFORM set_config('app.current_user_id', '00000000-0000-4000-8000-0000000000c2', true);
    v_res_c2 := public.registrar_venta(
        'AUTO',
        '00000000-0000-4000-8000-0000000000c2'::uuid,
        'Cajero Dos RLS',
        'yape_plin',
        NULL,
        jsonb_build_array(jsonb_build_object('producto_id', v_prod_id, 'cantidad', 1))
    );

    SELECT count(*) INTO v_visible
    FROM public.ventas
    WHERE id IN ((v_res_c1->>'venta_id')::int, (v_res_c2->>'venta_id')::int);
    ASSERT v_visible = 1, 'FALLO: Cajero 2 vio ventas ajenas o no vio la propia';

    -- Usuario inactivo rechazado en registrar_venta
    PERFORM set_config('app.current_user_id', '00000000-0000-4000-8000-0000000000c3', true);
    BEGIN
        PERFORM public.registrar_venta(
            'AUTO',
            '00000000-0000-4000-8000-0000000000c3'::uuid,
            'Cajero Inactivo',
            'efectivo',
            10.00,
            jsonb_build_array(jsonb_build_object('producto_id', v_prod_id, 'cantidad', 1))
        );
        RAISE EXCEPTION 'FALLO: Usuario inactivo pudo registrar venta';
    EXCEPTION WHEN insufficient_privilege THEN
        NULL;
    END;

    -- Como Administrador: ve ambas ventas y el Kardex completo
    PERFORM set_config('app.current_user_id', '00000000-0000-4000-8000-0000000000a1', true);
    SELECT count(*) INTO v_visible
    FROM public.ventas
    WHERE id IN ((v_res_c1->>'venta_id')::int, (v_res_c2->>'venta_id')::int);
    ASSERT v_visible = 2, 'FALLO: Administrador no vio todas las ventas';
    ASSERT (SELECT count(*) FROM public.movimientos_inventario WHERE producto_id = v_prod_id) >= 2,
        'FALLO: Administrador no vio el Kardex';

    RAISE NOTICE 'ÉXITO: Aislamiento RLS transaccional bajo app_runtime comprobado.';
END;
$$;

ROLLBACK;
