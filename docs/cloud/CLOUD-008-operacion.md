# CLOUD-008 — Operación y FinOps

Desde el checkout autorizado de Windows, `infra/scripts/cloud.ps1` usa Terraform y AWS CLI, valida la cuenta, región e inventario de Demo y serializa sus operaciones. Las acciones remotas usan exclusivamente el helper de host instalado en la EC2 identificada por el estado.

| Comando | Alcance |
|---|---|
| `status` | STS, inventario, estado EC2, IPv4 y estado SSM. `-ServiceChecks -ApproveWrite` también despacha un diagnóstico de host por Run Command. |
| `start -ApproveWrite` | Inicia EC2, espera SSM, inicia los contenedores ya desplegados y revisa readiness. Si cambia la IPv4, indica el ajuste manual del único registro A autorizado. |
| `stop -ApproveWrite` | Retira Caddy, detiene el backend, ejecuta backup cuando hay aplicación configurada, detiene el stack y espera EC2 `stopped`. Si el backup falla, AWS no recibe la orden de detener. |
| `restart -ApproveWrite` | Reinicia el stack Compose y verifica readiness. |
| `backup -ApproveWrite` | Invoca la unidad de backup existente y verifica su resultado y métrica. |
| `deploy -ApproveWrite` | Valida y arranca el Compose privado con imágenes ya aprobadas por digest o ID local. |
| `destroy` | Ejecuta únicamente un plan de revisión de desmantelamiento. Si `prevent_destroy` bloquea la operación, exportar y verificar datos antes de diseñar una fase autorizada de desmantelamiento. |

Las operaciones con `-ApproveWrite` requieren aprobación para la acción correspondiente. El control local complementa la custodia exclusiva. La purga queda fuera del script. Al detener EC2 se conservan EBS, S3 y Supabase. Revisar la IPv4 después de cada arranque. [Costos de CLOUD-004](CLOUD-004-computo-ssm.md)

`status -ServiceChecks -ApproveWrite` confirmó en vivo EC2 `running`, SSM `Online` y el monitoreo privado. El helper reconoce el entorno provisional de monitoreo mientras faltan las credenciales PostgreSQL. Los ciclos start/stop no se ejecutaron y la instancia quedó encendida.
