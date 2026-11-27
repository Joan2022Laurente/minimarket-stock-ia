# Trazabilidad Kanban y cobertura académica

| ID | Responsable | Iniciativa y archivos | Local | AWS | Aceptación y dependencia |
|---|---|---|---|---|---|
| T-13 | Cloud | INIT-007–009 · infra/aws, ec2-preflight.sh | Contrato y preflight probados | BLOCKED | EC2 identificada y accesible; faltan cuenta, región, plataforma y acceso. |
| T-14 | Cloud | INIT-007 · infrastructure-contract.example.json | Validación de CIDR | BLOCKED | Cotejar VPC, subredes, rutas e IGW. |
| T-15 | Cloud/DevOps | INIT-003/007/009 · security-groups.md, Compose | Bindings loopback probados | BLOCKED | Auditar SG y firewall; acceso administrativo privado. |
| T-16 | Cloud/DevOps | INIT-002/007 · Dockerfiles, setup.sh | Imágenes Linux/amd64 | BLOCKED | Verificar Docker, capacidad y Compose en la AMI. |
| T-17 | DevOps | INIT-002/009 · docker-compose*.yml | 7 servicios, 2 redes y 5 volúmenes | BLOCKED | Repetir inspección, métricas y persistencia en EC2. |
| T-18 | DevOps/Cloud | INIT-003/009 · Caddyfile, Nginx | Rutas, protección y sintaxis TLS | BLOCKED | Aprobar DNS, certificar TLS y verificar renovación. |
| T-19 | Cloud | INIT-005/007 · backup.sh, contrato AWS | Almacenamiento simulado | BLOCKED | Verificar bucket privado, permisos efectivos de IAM y transferencia autorizada. |
| T-20 | DevOps/Cloud | INIT-005/009 · backup.sh, restore.sh, continuity.sh | Dump y restauración con SHA-256 | BLOCKED | Respaldo real, restauración autorizada y medición de RPO/RTO. |
| T-21 | DevOps | INIT-004/009 · monitoring/prometheus | Tres targets | BLOCKED | Validar exporters, EBS y métricas Linux nativas. |
| T-22 | DevOps/Cloud | INIT-004/009 · monitoring/grafana | Tres dashboards, siete reglas | BLOCKED | Autorizar notificaciones y validar ALT-06 con respaldo remoto. |
| T-23 | DevOps/Cloud | INIT-006/008/009 · workflows, candidate.py, release.py | CI #2 de la base y rollback local | BLOCKED | CI del nuevo SHA, candidato por digest, entorno protegido y ensayo remoto. |
| T-24 | DevOps/Desarrollo | INIT-009 · deploy/tests y evidencias | Funcional, carga y resiliencia local | BLOCKED | Repetir con PostgreSQL autorizado, readiness y plataforma definitiva. |

La [matriz de pruebas](INIT-009-validacion-final.md#matriz-de-pruebas) enlaza las evidencias de aceptación.

| Capítulo | Sílabo y correspondencia |
|---|---|
| 4. Nube pública | Computación cloud e IaaS. AWS elegido; EC2, EBS, VPC y S3 previstos. |
| 5. Servicio y herramientas | EC2 IaaS, PostgreSQL administrado como servicio de datos en la plataforma BaaS de Supabase, GitHub/GHCR como servicios administrados. |
| 6. Infraestructura | Virtualización, VM y diseño de centro de datos. Docker Desktop opera en Linux; la EC2 pertenece a una red y zona aprobadas. |
| 7. Redes | Bridges web/monitoreo y loopback probados. VPC, rutas, IGW y SG en el diseño. |
| 8. Procesamiento | Contenedores, plataformas multicontenedor, orquestación, elasticidad y escalabilidad. Siete servicios Compose, 10 VU exploratorios y opción de crecimiento vertical por medición. |
| 9. Almacenamiento | Volúmenes, SHA-256, exportación y restauración probados. Almacenamiento cloud EBS/S3 pendiente. |
| 10. Seguridad | Control de rutas y puertos, releases por digest, escaneo e IAM previsto. |
| 11. Monitoreo | Series temporales cada 15 s, Grafana, cAdvisor, Node Exporter y ALT-04. |
| 12. Continuidad | Scheduling, resiliencia, tolerancia a fallas y recuperación. Timers preparados, reinicio, rollback y restauración local. Una EC2 constituye un punto único de falla. |
| 13. Costo-beneficio | Dimensionamiento y uso de recursos. Falta región, instancia, EBS, S3 y tráfico para calcular costos. |
| 14–15. Cierre | Entrega académica, NO-GO productivo y pendientes en Cloud y Desarrollo. |

Compose cubre el tamaño inicial con menos operación que Kubernetes. LightGBM y PostgreSQL cubren el volumen actual sin un clúster Hadoop o Spark. El diseño técnico vigente reemplaza OCI y OpenRouter por AWS y LightGBM con procesamiento local y conserva los ADR históricos.
