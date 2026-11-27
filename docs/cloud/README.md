# El Buen Vecino en AWS

Demo en Ohio con red de CLOUD-002 e IAM y S3 de CLOUD-003. CLOUD-004 prepara la EC2 y las fases siguientes completan host, datos, despliegue, validación y operación. El acceso inicial previsto es privado por SSM.

EC2 y SSM están disponibles, con estado Terraform verificado. Las dos imágenes AMD64 se cargaron en el host y Grafana y Prometheus respondieron en loopback. El acceso a la aplicación requiere completar la configuración runtime de Supabase, desplegar el stack privado y comprobar su readiness. [Evidencias y pendientes](evidencias/cloud-004/validaciones.md)

```mermaid
flowchart LR
    User[Navegador del operador] --> SSM[Túnel SSM]
    SSM --> Caddy[Caddy loopback]
    Caddy --> React[React]
    Caddy --> API[FastAPI]
    API --> DB[(Supabase PostgreSQL TLS)]
    API --> Objects[(S3 Objects)]
    Backup[Job de respaldo] --> DB
    Backup --> Backups[(S3 Backups)]
    SSM --> Grafana[Grafana loopback]
    Grafana --> Prom[Prometheus]
    Prom --> API
    Prom --> Host[Node Exporter y cAdvisor]
```

El SG comienza sin ingress. IMDSv2 entrega credenciales temporales de un rol compartido a los consumidores autorizados. El backend usa un usuario PostgreSQL dedicado, independiente de la identidad administrativa y del backup. El despliegue privado conserva las publicaciones de Compose en loopback.

- [CLOUD-004 — Cómputo, SSM y costos](CLOUD-004-computo-ssm.md)
- [CLOUD-005 — Host y Supabase](CLOUD-005-host-integracion.md)
- [CLOUD-006 — Despliegue y acceso](CLOUD-006-despliegue.md)
- [CLOUD-007 — Pruebas y monitoreo](CLOUD-007-validacion.md)
- [CLOUD-008 — Operación](CLOUD-008-operacion.md)
- [Secuencia de exposición](DEMO.md)
