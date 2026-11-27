# ADR 0005 — AWS Ohio, AMD64 y Terraform para Demo

## Estado

Aprobado como arquitectura de Demo. CLOUD-002A/B cubre código y planificación. CLOUD-002C requiere autorización humana para aprovisionar la red.

## Contexto y decisión

El laboratorio académico temporal de Servicios Cloud UTP opera en AWS Ohio (`us-east-2`), el ámbito regional autorizado de Index Zero. El acceso usa una sesión temporal y las restricciones efectivas de IAM, del plan de cuenta y de cualquier SCP aplicable. Un rechazo de política debe registrarse con la operación afectada y escalarse por el canal autorizado. El plan de lectura tampoco acredita permiso para aprovisionar.

La futura instancia EC2 será `t3.small` AMD64 (`x86_64`, 2 vCPU y 2 GiB), Ubuntu Server 24.04 LTS, On-Demand con créditos CPU Standard y EBS gp3 cifrado de 30 GiB. La elección alinea el objetivo con AMD64 y las validaciones previas de contenedores. Sustituye la elección Graviton ARM64 de ADR 0001. La compatibilidad del release por digest, el dimensionamiento bajo carga y la latencia y disponibilidad del trayecto a Supabase PostgreSQL en Virginia (`us-east-1`) requieren mediciones en la EC2 autorizada.

Terraform modela una VPC dedicada con dos subredes IPv4 en una AZ. La pública tiene ruta a Internet por IGW y la privada mantiene la ruta local de la VPC. La futura EC2 solicitará explícitamente una IPv4 pública para su salida, con administración por Session Manager y sin ingress inicial. El diseño prescinde de NAT Gateway, Elastic IP, balanceadores y RDS. Si la IPv4 cambia al reiniciar desde estado detenido, la publicación futura tendrá que reconciliar la resolución DNS de Cloudflare.

## Consecuencias

- Una sola AZ y una futura EC2 concentran el riesgo de indisponibilidad. El objetivo es una demostración académica, con validación de readiness, latencia, CPU, memoria, disco y créditos antes de decidir si la capacidad es suficiente.
- La fase de red tiene un costo directo previsto de USD 0. La instancia, EBS, IPv4 pública, S3 y transferencia se estimarán antes de habilitar fases posteriores. El presupuesto existente se usa para alertas y requiere seguimiento del consumo. La elegibilidad Free Tier depende de las condiciones vigentes de la cuenta. [Precios de VPC](https://aws.amazon.com/vpc/pricing/) · [AWS Free Tier](https://aws.amazon.com/free/)
- El estado es local, protegido y bajo custodia de un operador de Cloud. [Operación de Terraform](../../infra/environments/demo/README.md)
