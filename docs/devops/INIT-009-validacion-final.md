# INIT-009 — Validación integral y cierre DevOps

**Entrega académica local. Decisión productiva NO-GO.** Base remota `genni` en `4d18515`. CI #2, ejecución `45874964014`, aprobó cinco jobs el 26 de noviembre de 2026. El backend real conserva el código 78 en modo producción. INIT-009B y 009C están bloqueadas por las dependencias de Cloud y Desarrollo.

## Arquitectura y estado

```mermaid
flowchart LR
  H["Windows · Chromium, cliente HTTP"] -->|127.0.0.1:8080| C[Caddy]
  H -->|127.0.0.1:3000| G[Grafana]
  K["k6 desechable"] --> C
  subgraph Docker["Linux/amd64 · Docker Desktop"]
    C --> F["React, Vite, TypeScript, PWA · Nginx"]
    C --> B["FastAPI · Python 3.12 · Uvicorn · LightGBM"]
    B --- M["Caja en memoria · fixtures"]
    P[Prometheus] --> B
    P --> N[Node Exporter]
    P --> D[cAdvisor]
    G --> P
    B --- V["Volumen ML"]
    Q["PostgreSQL sin red"] -->|dump y SHA-256| S["Almacenamiento fixture"]
    S --> R["Restauración SQL"]
    A["Compose de releases aislado"] --> X["Registro loopback por digest"]
  end
```

```mermaid
flowchart LR
  U[Usuarios] --> DNS["DNS aprobado · pendiente"]
  DNS -->|HTTPS| IGW[Internet Gateway]
  subgraph VPC["VPC objetivo · pendiente"]
    IGW --> RT["Tabla de rutas a subred pública"]
    RT --> SG["SG 80/443 · administración privada"]
    SG --> C
    subgraph EC2["Una EC2 · arquitectura y AMI pendientes"]
      C[Caddy] --> F["Nginx y React"]
      C --> B["FastAPI y LightGBM"]
      G[Grafana] --> P[Prometheus]
      P --> B
      P --> N[Node Exporter]
      P --> A[cAdvisor]
      B --- EBS[EBS]
    end
    PRIVATE["Subred privada opcional · pendiente de aprobación"]
  end
  B -->|TLS| DB["Supabase PostgreSQL"]
  EC2 --> IAM["Perfil IAM"]
  IAM --> S3["S3 privado"]
  GH["GitHub Actions"] --> REG["GHCR por digest"]
  REG -.-> EC2
```

| Iniciativa | Resultado consolidado |
|---|---|
| INIT-001 | Parcial. El gate 78 permanece. Desarrollo debe cerrar JWT, credenciales demo/genéricas, login persistente, RBAC, fallback, readiness, comprobantes y SQL/RLS efectivos. |
| INIT-002 / 003 | Compose de siete servicios, dos redes y cinco volúmenes. Caddy y Grafana en loopback, rutas privadas protegidas, TLS validado estáticamente. |
| INIT-004 / 005 | Tres targets, tres dashboards, siete reglas, continuidad SQL, timers preparados. ALT-06 pausada; S3 real pendiente. |
| INIT-006 | CI #1 en `6c14322` y CI #2 en `4d18515`. Evidencia pública para cada SHA. |
| INIT-007 / 008 | A local. B/C bloqueadas. Preflight, workflow y releases por digest preparados. |
| INIT-009 | Validación académica local. AWS y go-live permanecen bloqueados. |

## Rendimiento y capacidad

Pruebas de 20 s a 1, 3, 5 y 10 VU, con pausa de 1 s por iteración y un SKU independiente por VU. El umbral académico fue P95 de ventas menor de 1 s y HTTP 5xx inferior a 2 %. Se conciliaron cantidades de stock, Kardex y ventas exitosas. Las peticiones de setup, teardown y pruebas negativas quedan fuera del tráfico medido. La tasa se calcula sobre la duración total reportada por k6 para esos contadores.

| VU | Solicitudes | req/s | HTTP media / mediana ms | HTTP P95 / P99 ms | Ventas / P95 ms | 4xx / 5xx / inesperados |
|---:|---:|---:|---:|---:|---:|---:|
| 1 | 40 | 1,98 | 3,31 / 2,72 | 5,61 / 7,98 | 20 / 4,37 | 0 / 0 / 0 |
| 3 | 120 | 5,88 | 4,33 / 4,02 | 6,51 / 9,55 | 60 / 4,65 | 0 / 0 / 0 |
| 5 | 200 | 9,73 | 6,21 / 5,98 | 8,78 / 9,47 | 100 / 8,25 | 0 / 0 / 0 |
| 10 | 400 | 18,87 | 16,47 / 11,34 | 18,58 / 197,19 | 200 / 17,58 | 0 / 0 / 0 |

Con 10 VU, CPU de la VM hasta 2,24 %, 5,64 GiB de RAM disponible como máximo y backend hasta 0,05 núcleos. Picos de memoria de trabajo aproximados en MiB: Prometheus 172, backend 168, cAdvisor 135, Grafana 62, Caddy 19, frontend 18 y Node Exporter 9. Caddy mostró aproximadamente 91 kB/s RX y 94 kB/s TX máximos. La última muestra disponible de entrenamiento sintético fue ≈0,06 s. Son muestras de Docker Desktop con scrape cada 15 s y ventanas cortas de agregación; el ensayo de 10 VU es exploratorio. La serie del filesystem filtrada por `mountpoint="/"` quedó vacía en los cuatro escenarios. Fuera de carga se inspeccionó el montaje overlay de la VM con 3 968 924 KiB disponibles; el EBS y el almacenamiento físico Windows quedan fuera de esa medición. [JSON de k6 y muestras](evidencias/init-009/) · [Documentación oficial k6](https://grafana.com/docs/k6/latest/using-k6/thresholds/)

## Continuidad, RPO y RTO

PostgreSQL desechable, por socket y sin red, produjo un dump de 44 576 bytes. Exportación 70 ms, validación inicial 81 ms, verificación de la descarga simulada 89 ms, restauración 64 ms y comprobaciones 28 ms. Se verificó SHA-256, ocho conteos iguales, detalle de venta, secuencia, dos funciones, venta transaccional, CHECK/FK, destinos protegidos, fallos de transferencia, concurrencia y textfile sin falsa actualización. Las copias simuladas diaria y semanal terminaron en el mismo segundo registrado de captura; la transferencia quedó sin cronómetro aislado.

RPO propuesto ≤24 h y RTO propuesto ≤8 h, con objetivo histórico alternativo de dos horas pendiente de aprobación. El ensayo mide operaciones de laboratorio. Para medir RPO se debe contrastar la antigüedad del último respaldo realmente recuperable al inicio del incidente. Para RTO se incluye detección, decisión, reconstrucción, restauración, validación y reapertura de caja.

## Resiliencia y disponibilidad

- **Backend.** La detención autorizada produjo HTTP 502 y Prometheus detectó el scrape caído tras 14,332 s desde la detención. ALT-04 de backend disparó a los 164,317 s desde el inicio del ensayo. Tras iniciar el contenedor, la respuesta volvió en 5,182 s y la instancia de alerta se resolvió 24,695 s después de recuperar salud. El primer intento agotó el sondeo porque Grafana devolvía `Alerting` donde el cliente esperaba `firing`. La repetición con ambos estados reconocidos verificó la transición.
- **Proceso.** La señal SIGTERM al proceso dentro del contenedor, sin ejecutar una detención de Docker, incrementó `RestartCount` a 1 y recuperó salud en 6,978 s. Uvicorn gestionó la terminación.
- **Frontend.** Caddy devolvió 502 y recuperó `/inventario` en 2,031 s tras iniciar el frontend.
- **ML.** El archivo del modelo en modo solo lectura provocó 500 en entrenamiento. La venta posterior respondió 201 y descontó stock. Se restauró el permiso original.

[Evidencia de resiliencia](evidencias/init-009/resiliencia.json) · [Artefactos y fallo ML](evidencias/init-009/funcional.json)

El cliente del host consultó la SPA y `/health` una vez por segundo, con timeout de 400 ms por petición. Una muestra exigió respuesta 200 y el marcador esperado en ambos endpoints. La indisponibilidad estimada va de la primera muestra fallida a la primera posterior válida, con resolución de aproximadamente un segundo. Código 0 indica ausencia de respuesta antes del límite. El primer registro temporal falló por arranque tardío. Se repitió con espera acotada y el ensayo completo conservó el marcador y los cinco volúmenes del proyecto de releases.

| Operación fixture | Duración total | Primera falla UTC | Recuperación funcional UTC | Muestras fallidas | Indisponibilidad observada |
|---|---:|---|---|---:|---:|
| Actualización A → B | 42,639 s | 20:25:48.638 | 20:25:54.684 | 6 de 44 | 6,046 s |
| Rollback B → A | 44,945 s | 20:26:32.381 | 20:26:39.446 | 7 de 46 | 7,064 s |

La activación inicial de A duró 38,399 s según el orquestador. Se conservaron los volúmenes de ambos proyectos y se verificaron los artefactos ML de la aplicación en montaje de solo lectura tras los reinicios. [Sondeo crudo](evidencias/init-009/disponibilidad.json)

## Seguridad y CI/CD

| Trivy del build de aplicación | CRITICAL | HIGH | MEDIUM | LOW | UNKNOWN |
|---|---:|---:|---:|---:|---:|
| Backend | 0 | 54 | 105 | 99 | 15 |
| Frontend | 0 | 1 | 5 | 0 | 0 |
| Lockfile frontend | 0 | 0 | 2 | 0 | 0 |

Se contrastaron índice OCI local, SHA-256 de configuración y DiffIDs. El HIGH frontend es DS-0002 por el usuario de inicio. El lockfile reportó CVE-2026-118773 en glob y CVE-2026-118764 en minimatch. Revisar paquetes de la base y parches por alcance, reconstruir y volver a escanear ambos digests candidatos antes de aprobar una promoción. [Matriz de hallazgos](evidencias/init-009/trivy-matriz.csv) · [Identidad de imágenes](evidencias/init-009/trivy-resumen.json)

CI incorpora ahora 31 pruebas ligeras de release/preflight, ShellCheck para las entradas de EC2 y rollback y verificación de sintaxis del escenario k6. El E2E existente también verifica el precache, la exclusión privada y el POST offline. Carga, caídas y ciclo extendido siguen manuales. Se verificaron estáticamente workflows, permisos, triggers, Actions fijadas y escaneo. La aprobación de publicación sigue limitada a `main`. El endpoint público de runs de publicación devolvió 404; los paquetes, visibilidad y digests de GHCR aún requieren verificación autenticada. [CI #2](https://github.com/Joan2022Laurente/minimarket-stock-ia/actions/runs/45874964014) · [CI #1](https://github.com/Joan2022Laurente/minimarket-stock-ia/actions/runs/45861866603)

## Operación

Ejecutar desde el checkout, con Docker Linux local. Usar un directorio temporal privado y nuevo. Crear un archivo de laboratorio a partir de nombres de variables, sin copiar `.env`. Definir `ENVIRONMENT=development`, un JWT ficticio en `SECRET_KEY`, un valor ficticio en `GRAFANA_ADMIN_PASSWORD`, `MONITORING_TEXTFILE_DIR` con ruta absoluta vacía, y `BACKEND_IMAGE=minimarket-backend:buenvecino-init009` y `FRONTEND_IMAGE=minimarket-frontend:buenvecino-init009`. Reservar 8080 y 3000 y comprobar que el nombre de proyecto es propio. El override vacía la DSN y bloquea metadata AWS.

```bash
docker build -t minimarket-backend:buenvecino-init009 ./backend
docker build -t minimarket-frontend:buenvecino-init009 ./frontend
lab=(docker compose -p buenvecino-init009 --env-file "$LAB_ENV" -f deploy/docker-compose.yml -f deploy/docker-compose.dev.yml)
"${lab[@]}" config --quiet
"${lab[@]}" up -d --no-build --pull never --wait --wait-timeout 120
python3 -B deploy/tests/performance/lab.py functional --env-file "$LAB_ENV" --evidence "$OUT/funcional.json"
for vu in 1 3 5 10; do
  python3 -B deploy/tests/performance/lab.py performance --env-file "$LAB_ENV" --vus "$vu" --evidence "$OUT/k6-$vu-vu.json" || break
done
python3 -B deploy/tests/performance/lab.py resilience --env-file "$LAB_ENV" --evidence "$OUT/resiliencia.json"
"${lab[@]}" stop
python3 -B deploy/tests/release-lifecycle.py --project buenvecino-init009-release --measure-availability "$OUT/disponibilidad.json"
bash deploy/tests/ci-stack.sh postgres "$TEMP_WORK" buenvecino-ci-init009
python3 -B -m unittest discover -s deploy/tests -p 'test_*.py'
```

El ensayo de releases usa otro nombre y volúmenes; se ejecuta después de liberar los puertos y se detiene al terminar. k6 2.0.0 se ejecuta temporalmente con el digest que fija el runner. Para repetir Trivy, exportar ambos tags con `docker save`, ejecutar `ci-images.sh scan DIRECTORIO buenvecino-ci-init009` y pasar el subdirectorio `reports` y la salida de evidencias a `deploy/tests/security-report.py`.

## Matriz de pruebas

Fecha 2026-11-26 UTC. **A** identifica INIT-009 en Docker/amd64 con memoria, **P** PostgreSQL desechable, **R** Compose de releases con fixtures, **G** control remoto de GitHub sobre la revisión indicada.

| ID | Entorno y precondición | Esperado | Obtenido | Evidencia | Estado y límites |
|---|---|---|---|---|---|
| FUN-01 | A, servicios y fixtures | Login/logout, roles y rutas | JWT emitido, cajero sin privilegio admin, 401/403 y logout en navegador | [Funcional](evidencias/init-009/funcional.json), [validaciones](evidencias/init-009/validaciones.txt) | PASS. Control productivo pendiente. |
| FUN-02 | A, SKU con 8 unidades | Alta, ajuste, Kardex, venta, ticket y rechazo de stock negativo | 8 + 2 − 2 = 8, total 6, vuelto 4; 400/422 esperados | [Funcional](evidencias/init-009/funcional.json) | PASS en memoria. |
| FUN-03 | A, Chromium y service worker | SPA, precache, exclusiones y POST offline bloqueado | UI, precache y rutas privadas verificados | [Validaciones](evidencias/init-009/validaciones.txt) | PASS. Actualización real entre dos versiones de SW queda NOT RUN. |
| FUN-04 | A, LightGBM y fixtures | Predicciones y artefactos disponibles | Entrenamiento sintético y artefactos verificados | [Funcional](evidencias/init-009/funcional.json) | PASS. Calidad con ventas reales pendiente. |
| PERF-01–04 | A, k6 1/3/5/10 VU | P95 ventas <1 s, 5xx <2 %, conciliación | 4,37 / 4,65 / 8,25 / 17,58 ms, sin 5xx, 380 ventas conciliadas | [Escenarios k6](evidencias/init-009/) | PASS en memoria. 5 y 10 VU exploratorios. |
| SEC-01 | A, contenedores y entradas de red | UID 10001, un worker, puertos privados, /metrics y uploads bloqueados | Bindings y respuestas verificados; /ready 404 | [Inventario](evidencias/init-009/funcional.json) | PASS para controles locales. |
| SEC-02 | A, imágenes de aplicación por digest | Escaneo reproducible, hallazgos visibles | 55 HIGH entre imágenes y cero CRITICAL | [Trivy](evidencias/init-009/trivy-resumen.json) | PASS de ejecución; remediación/revisión abiertas. |
| SEC-03 | Imagen backend sin red | Producción rechazada | Salida 78 | [Validaciones](evidencias/init-009/validaciones.txt) | PASS. |
| SEC-04 | Desarrollo y base autorizada | Persistencia, RBAC/RLS efectivos y readiness | La revisión conserva demo, contraseñas genéricas, fallback y /ready 404 | [Checklist](checklist-go-live.md) | BLOCKED. |
| RES-01–03 | A, contenedores propios arriba | Caída detectada, ALT-04, restart y recuperación del frontend | HTTP 502, disparo y resolución, restart=1, navegación recuperada | [Resiliencia](evidencias/init-009/resiliencia.json) | PASS. El reinicio pierde el estado de ventas en memoria. |
| RES-04 | A, artefacto ML protegido temporalmente | Falla predicción, caja disponible | Predicción 500 esperada, venta 201 y stock 6 | [Funcional](evidencias/init-009/funcional.json) | PASS con fallo de escritura controlado. |
| RES-05/06 | AWS o PostgreSQL integrado | Pérdida de PostgreSQL y recuperación EC2 | Sin entorno autorizado, reconstrucción documentada | [Checklist](checklist-go-live.md) | BLOCKED. |
| RES-07 | R, cliente del host y registro fixture | Actualización, rollback y continuidad de datos | 6,046 s y 7,064 s de indisponibilidad observada; marcador conservado | [Sondeo](evidencias/init-009/disponibilidad.json) | PASS. Muestreo ~1 s; ventana de esta VM. |
| DR-01/02 | P, almacenamiento fixture | Dump, SHA-256, restauración y protección del destino | Ocho tablas, secuencias, transacción, fallos y textfile verificados | [Validaciones](evidencias/init-009/validaciones.txt) | PASS local; S3 real pendiente. |
| OBS-01 | A, Grafana y Prometheus | Tres targets, tres dashboards, siete expresiones | Confirmados; siete series de servicio, sondeo 200, ALT-06 pausada | [Validaciones](evidencias/init-009/validaciones.txt) | PASS. VM Linux, sin métricas AWS. |
| CICD-01 | Checkout y contenedores sin red | Lint, suite y guard productivo | actionlint, 31 unittest, 20 pytest; guard 78 | [Validaciones](evidencias/init-009/validaciones.txt) | PASS local. |
| CICD-02 | G, SHA 4d18515 | CI de integración | Cinco jobs exitosos | [CI #2](evidencias/init-009/github-ci.json) | PASS de esa revisión. Trabajo INIT-009 remoto NOT RUN. |
| AWS-01–03 | EC2, S3/IAM, Supabase, DNS/GHCR y timers autorizados | Validación nativa, restauración y release | Sin autorización o credenciales del entorno | [Contrato](../../infra/aws/README.md), [Checklist](checklist-go-live.md) | BLOCKED. |

## Límites y entrega

La versión AWS depende de región, AMI, CPU/RAM/EBS, arquitectura, redes, acceso SSH/SSM, IAM, S3, Supabase, DNS y GHCR autorizados. Repetir carga y rollback en EC2 nativa. Una EC2 tiene un punto único de falla: reconstruir host, restaurar configuración protegida, volver a obtener imágenes por digest y validar conectividad y caja antes de abrir tráfico. Un incidente de datos requiere restauración autorizada y revisión de compatibilidad de esquema. El laboratorio no acredita disponibilidad global, rendimiento SQL de caja ni alta disponibilidad.

[Trazabilidad Kanban y sílabo](matriz-trazabilidad.md) · [Guía de demostración](guia-demostracion.md) · [Checklist de go-live](checklist-go-live.md)
