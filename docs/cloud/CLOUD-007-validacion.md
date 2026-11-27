# CLOUD-007 — Validación operativa

Matriz mínima para la demostración una vez desplegado el sistema:

| Área | Evidencia a comprobar |
|---|---|
| Acceso y roles | Frontend por SSM, inicio de sesión admin y cajero, comprobación cruzada de acceso por rol. |
| Venta | Producto sintético, stock previo y posterior, historial y persistencia PostgreSQL. |
| S3 | Imagen o comprobante privado de prueba, lectura por clave y prueba de denegación fuera del prefijo. |
| Modelo | Mostrar reposición solo si existe un artefacto válido y datos suficientes. |
| Monitoreo | Targets Prometheus, métricas FastAPI, Node Exporter, cAdvisor, dashboards y alertas. |
| Recuperación | Job de backup, tamaño, SHA-256 y versión. Ensayar restauración solo en base desechable aislada. |

Grafana y Prometheus respondieron HTTP 200 en loopback dentro de EC2. Prometheus confirmó cAdvisor y Node Exporter en `up` y FastAPI en `down`, pendiente de Supabase. Las pruebas de login, venta, persistencia, rendimiento y respaldo real de PostgreSQL siguen pendientes. La retención de siete puntos diarios y cuatro semanales requiere inventario y limpieza autorizada. [Continuidad y restauración](../devops/INIT-005-automatizacion-continuidad.md)
