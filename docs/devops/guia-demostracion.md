# Demostración académica de diez minutos

Antes de exponer, construir o cargar las imágenes del laboratorio y preparar un archivo de entorno ficticio según la [operación](INIT-009-validacion-final.md#operación). Abrir una sesión privada local con cuenta de fixture; excluir contraseñas, JWT y datos comerciales de la proyección. Iniciar Compose antes de la sesión si el tiempo de arranque no cabe en la exposición.

| Tiempo | En vivo | Evidencia de apoyo |
|---|---|---|
| 0:00–1:00 | Explicar Caddy, siete servicios, dos redes y cinco volúmenes. Mostrar el estado con `docker compose ps`. | Diagramas local y AWS del cierre. |
| 1:00–3:00 | Entrar a caja, registrar una venta ficticia, comprobar total, stock y Kardex. | E2E, JSON funcional y conciliación k6. |
| 3:00–4:00 | Mostrar predicciones sintéticas y su archivo de modelo. | Salidas LightGBM y evidencia funcional. |
| 4:00–5:30 | Mostrar targets por API o interfaz privada y los tres dashboards Grafana. | INIT-004 e INIT-009. |
| 5:30–6:30 | Mostrar trazas de una caída y su recuperación. | ALT-04 tiene una espera operativa de dos minutos; usar la evidencia grabada para respetar el tiempo. |
| 6:30–7:30 | Explicar checksum, restauración, conteos y límites de RPO/RTO. | Evidencia PostgreSQL desechable; almacenamiento simulado. |
| 7:30–9:00 | Abrir CI #2 y presentar el rollback A/B y el sondeo desde el host. | GitHub Actions y archivos de disponibilidad. |
| 9:00–10:00 | Presentar estado AWS/GHCR, bloqueos y decisión NO-GO. | Checklist y matriz Kanban. |

Mostrar las evidencias de ALT-04 y rollback si se usa un entorno compartido. Al terminar una prueba en vivo, detener solo el proyecto iniciado para la demostración y conservar los volúmenes. [Resultados y comandos](INIT-009-validacion-final.md) · [Checklist](checklist-go-live.md)
