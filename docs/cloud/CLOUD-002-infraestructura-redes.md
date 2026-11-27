# CLOUD-002 — Infraestructura y redes AWS

CLOUD-002A implementó y validó Terraform para Demo. CLOUD-002B confirmó la cuenta de Index Zero con STS y generó el plan real de solo lectura. CLOUD-002C queda técnicamente cerrada tras conciliar los 12 recursos existentes, verificar la transferencia del estado y su respaldo, completar el contrato privado de red y obtener cero acciones en el plan final. La confirmación de MFA de AWS Builder ID queda pendiente para futuras escrituras AWS.

## Arquitectura en Ohio

```mermaid
flowchart LR
    Internet["Internet IPv4"]
    subgraph VPC["buenvecino-vpc · 10.42.0.0/16 · DNS habilitado"]
        IGW["buenvecino-igw"]
        subgraph AZ["AZ configurable · us-east-2a por defecto"]
            Pub["Subred pública · 10.42.1.0/24"]
            Priv["Subred privada · 10.42.2.0/24"]
        end
        PubRT["Tabla pública · 0.0.0.0/0 a IGW"]
        PrivRT["Tabla privada · ruta local"]
        SG["SG para futura EC2 · sin ingress · TCP 443 y 5432 de salida"]
        Pub --- PubRT
        Priv --- PrivRT
        PubRT --- IGW
        SG -. "futura ENI" .-> Pub
    end
    IGW --- Internet
    Internet -. "futuro · puerto 5432 y TLS verify-full" .-> Supabase["Supabase Session Pooler · Virginia"]
```

| Módulo | Componentes declarados |
|---|---|
| `vpc` | Una VPC dedicada, dos subredes en la misma AZ, IGW, dos tablas, una ruta pública hacia el IGW y dos asociaciones. |
| `security` | SG `buenvecino-ec2-sg` en la VPC dedicada y dos reglas de salida IPv4 independientes. |

Las dos subredes desactivan IPv4 pública automática. El IGW permite la futura conectividad pública IPv4 cuando el recurso posea una dirección explícita. AWS creará accesorios implícitos de la VPC personalizada, como el SG predeterminado, la ACL y la tabla principal. El diseño asigna tablas propias a ambas subredes y reserva el SG personalizado para la futura ENI. La VPC predeterminada de la cuenta queda fuera del alcance. [Guía del IGW](https://docs.aws.amazon.com/vpc/latest/userguide/VPC_Internet_Gateway.html) · [Módulos y estado local](../../infra/environments/demo/README.md)

## Seguridad e integración

- Salida TCP/443 a endpoints dinámicos de SSM, AWS, S3 y GHCR. Salida TCP/5432 para el pooler de Supabase. El destino de ambas reglas es `0.0.0.0/0`; el SG filtra puerto y protocolo y el cliente valida TLS. AmazonProvidedDNS proporciona resolución dentro de la VPC. Los puertos de entrada, incluidos 22, 80, 443 y los de aplicación y monitoreo, quedan cerrados. [Reglas de red](../../infra/aws/security-groups.md)
- La futura EC2 `t3.small` AMD64 con Ubuntu 24.04 y EBS gp3 cifrado de 30 GiB usará IPv4 pública explícita y SSM. Validar imágenes de GHCR por digest y el perfil IAM con IMDSv2, incluido el hop limit 2 para el bridge Docker. El hostname futuro en Cloudflare es `buenvecino.omarlab.dev`. Caddy/HTTPS requiere aprobación posterior. [ADR 0005](../adrs/0005-aws-ohio-amd64-terraform.md)
- Usar `DATABASE_URL` de `app_runtime` y `ADMIN_DATABASE_URL` exclusivamente en el CLI administrativo, con TLS `verify-full` y el Session Pooler en 5432. Separar el bucket de objetos del bucket de backups y revisar en CLOUD-003 si los procesos pueden asumir permisos del mismo Instance Profile. El contrato de preflight preserva el esquema v1. La aplicación debe acreditar `/ready` y Nginx permanece en 8080 interno. [Contrato AWS](../../infra/aws/README.md) · [Conexión PostgreSQL](https://supabase.com/docs/guides/database/connecting-to-postgres)

## Costos y riesgos

El costo directo previsto de la fase de red es **USD 0 al mes** para VPC, dos subredes, tablas y asociaciones, IGW y SG, con el alcance descrito. Las futuras instancias pueden generar transferencia facturable incluso con un IGW sin tarifa propia. Una eventual IPv4 pública tiene una tarifa base de USD 0.005/h, equivalente a USD 3.65 por 730 h antes de créditos o beneficios aplicables. Estimar además EC2, EBS, S3 y transferencia antes de autorizar componentes futuros. El presupuesto existente alerta y el saldo de créditos requiere verificación separada. [Tarifas VPC](https://aws.amazon.com/vpc/pricing/) · [Tarifas EC2](https://aws.amazon.com/ec2/pricing/on-demand/)

Single-AZ y una sola futura EC2 condicionan disponibilidad. Validar capacidad de 2 GiB, créditos CPU Standard, latencia hasta Supabase, concurrencia y estabilidad de la IP pública. Una SCP o un límite de cuenta puede restringir operaciones aunque el plan local y el esquema sean válidos.

## Procedencia y cierre de CLOUD-002C

El operador confirmó que un compañero autorizado aplicó el plan histórico de CLOUD-002B desde la estación Windows `USER` y autorizó conservar los 12 recursos. CloudTrail correlacionó los identificadores del estado con eventos de una misma sesión `AssumedRole` y el cliente Terraform `1.17.2` con AWS Provider `6.74.0`. La atribución al compañero proviene del operador. `JENNIFER` realizó las comprobaciones de lectura posteriores al aprovisionamiento. El binario histórico se conserva exclusivamente como evidencia privada invalidada para futuras aplicaciones.

El plan final refrescó los 12 recursos en Ohio y devolvió código `0`, con cero altas, cambios o destrucciones. El contrato `infra/aws/infrastructure-contract.local.json` usa los outputs reales e indica la red efectiva. Git ignora el archivo. La AZ `us-east-2a` se documenta aquí porque el esquema v1 carece de una clave para ella. El preflight validó la red y devolvió `3` por dependencias pendientes de EC2, EBS, acceso, S3, DNS, Supabase y GHCR.

## Custodia y recuperación

El responsable actual custodia el estado desde `JENNIFER`, única estación autorizada. Coordinar las operaciones con un solo operador a la vez y conservar el bloqueo local. Una copia anterior en `USER`, si se conserva, es evidencia privada fuera de operación. En CLOUD-003B el operador confirmó que el checkout actual es la única copia operativa, que el nombre histórico de OneDrive no corresponde a sincronización activa y que no hubo traslado. Se conserva el backend local y se verifica el estado y su respaldo antes y después de una operación Terraform. [Verificación de custodia](CLOUD-003-identidad-almacenamiento.md#custodia-y-plan-real-de-cloud-003b)

- Conservar respaldos versionados como `terraform-<fecha-y-hora-UTC>.tfstate` bajo `$env:USERPROFILE\CloudStateBackups\BuenVecino\demo\`. En esta transferencia se verificaron la ACL exclusiva del custodio, la ubicación fuera del repositorio y de OneDrive, y la coincidencia SHA-256 con el original. El cifrado del volumen queda por acreditar.
- Generar y verificar otro respaldo después de cada modificación autorizada de infraestructura. Conservar los respaldos previos en privado, junto con el registro de fecha, SHA-256, lineage y serial. Las copias y sus metadatos de recuperación se conservan fuera de Git y de canales públicos.
- Para recuperar, suspender las operaciones Terraform, seleccionar el respaldo verificado correspondiente a la última operación autorizada y cotejar SHA-256, lineage, serial e inventario. Validar la copia en un directorio privado aislado y confirmar cuenta y región antes de ejecutar un plan de lectura. Una sustitución del estado operativo requiere autorización explícita del custodio y preservar el original para investigación.

## Roadmap de Cloud

**CLOUD-003** reutiliza el estado local custodiado y los outputs de la VPC, subredes y SG para preparar IAM y S3. El operador ratificó la ubicación operativa en CLOUD-003B. Las futuras escrituras AWS requieren confirmar MFA de AWS Builder ID y obtener las aprobaciones de la fase. Evaluar las dependencias y la protección de datos persistentes al diseñar el ciclo de vida.

**CLOUD-008 — Automatización del ciclo de vida y FinOps.** Iniciativa futura para el script `infra/scripts/cloud.ps1`, con los comandos `deploy`, `start`, `stop`, `status`, `restart`, `backup` y `destroy`.

- `stop` debe conservar los datos persistentes y esperar a que EC2 confirme el estado `stopped`.
- `destroy` requiere un plan revisado, confirmación explícita y protección de los buckets persistentes y sus respaldos.
- Evaluar el apagado automático como control adicional de costos durante ventanas autorizadas.

[Validaciones y estado del plan](evidencias/cloud-002/validaciones.md)
