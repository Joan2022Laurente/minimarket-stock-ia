# Checklist de go-live

**Decisión NO-GO para producción.** INIT-009A corresponde a la entrega académica local. El backend mantiene el bloqueo productivo con código 78.

| Control | Estado | Evidencia o acción pendiente |
|---|---|---|
| INIT-001 y autorización | BLOCKED | Retirar credenciales demo/genéricas con aprobación de Desarrollo; validar login persistente, RBAC, aislamiento de tickets y autorización por rol. |
| JWT, persistencia y readiness | BLOCKED | Secreto administrado, PostgreSQL obligatorio y sin fallback; probar /ready y que caja falle ante pérdida de conexión. Validar permisos SQL y RLS efectivos. |
| EC2 y arquitectura | BLOCKED | Aprobar región, AMI, tamaño, plataforma nativa y capacidad EBS. |
| Security Groups y acceso | BLOCKED | Cotejar entrada, salida, método SSH/SSM y administración privada. |
| IAM y buckets privados | BLOCKED | Verificar perfil, cifrado, bloqueo público, versionado y permisos por prefijo. |
| GHCR y CI | BLOCKED | Dos digests verificables, CI de ese SHA en main, entorno protegido, artefacto y aprobación. |
| Escaneo y revisión | BLOCKED | Revisar cada hallazgo vigente y volver a escanear los digests candidatos. |
| DNS y HTTPS | BLOCKED | Usar dominio autorizado y verificar TLS, redirección y renovación. |
| Monitoreo y notificación | BLOCKED | Validar Linux nativo, canal aprobado y alerta externa ante caída de la instancia. |
| Respaldo, restauración y rollback | BLOCKED | Validar S3 y restauración remota; medir RPO/RTO y revisar compatibilidad del esquema para rollback. |
| Timers y ALT-06 | BLOCKED | Comprobar timers EC2 y activar ALT-06 tras respaldo válido y aprobación. |
| Aprobación del equipo | PENDIENTE | Cloud, Desarrollo y DevOps aprueban ventana, evidencias finales y responsable de reversión. |

[Resultados locales](INIT-009-validacion-final.md) · [Contrato AWS](../../infra/aws/README.md)
