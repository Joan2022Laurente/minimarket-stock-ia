# CLOUD-004 — EC2, EBS y SSM

CLOUD-004 pasó. El operador autorizó el binario revisado y Terraform aplicó una alta de `module.compute.aws_instance.demo` con EBS raíz integrado, sin cambios ni destrucciones. La instancia está `running`, los dos status checks dieron `ok` y SSM está `Online`. El grupo permanece sin ingress. Terraform confirmó formato y esquema, y la prueba simulada de cómputo pasó en un entorno aislado.

| Control | Configuración |
|---|---|
| AMI | Ubuntu Server 24.04 LTS AMD64, Canonical `099720109477`. AMI publicada en el parámetro oficial de Ohio, verificada y fijada para evitar reemplazos automáticos. |
| Instancia | `t3.small`, Standard, subred pública en `us-east-2a`, IPv4 dinámica, EBS raíz gp3 cifrado de 30 GiB. AWS informó oferta y elegibilidad Free Tier del tipo y la imagen. La capacidad de lanzamiento se verifica al aprovisionar. |
| Acceso | Instance Profile de CLOUD-003, SSM, IMDSv2 requerido, sin llave SSH. SG inicial sin ingress. DNS de la VPC, TCP/443 para AWS y paquetes HTTPS, y TCP/5432 para Supabase. Verificar disponibilidad de los repositorios Ubuntu por HTTPS antes de preparar apt. |
| IMDS | Hop Limit inicial 2 para evaluar la red bridge de Docker. Los contenedores que alcancen IMDS reciben la misma identidad de instancia. Verificar exposición efectiva y limitar el alcance antes de un despliegue público. |
| Bootstrap | Cloud-init fija America/Lima. La instalación y comprobación de herramientas del host pertenece a CLOUD-005. |

La excepción interna de MFA de AWS Builder ID fue aprobada solo para la demostración privada de CLOUD-004 a CLOUD-008. El MFA continúa sin configurar. La excepción no cambia controles de AWS ni habilita publicación.

La revisión efectiva confirmó perfil, metadatos, volumen cifrado e IPv4 dinámica. El contrato privado v1 incorporó los campos EC2 y EBS verificados. Su preflight sigue pendiente de un umbral de disco para el respaldo y de integraciones de aplicación. El estado tiene 34 recursos y serial 37, con respaldo privado verificado y convergencia `0/0/0` de código `0`. [Evidencias](evidencias/cloud-004/validaciones.md)

Para apagar con autorización un host recién creado y aún sin aplicación, resolver su ID con `terraform -chdir=infra/environments/demo output -raw ec2_instance_id` y usar `aws --profile buenvecino-tf --region us-east-2 ec2 stop-instances --instance-ids $id`. Verificar con `aws --profile buenvecino-tf --region us-east-2 ec2 wait instance-stopped --instance-ids $id`. Con una aplicación operativa, seguir el apagado ordenado de CLOUD-008.

Costos referenciales antes de créditos, impuestos y transferencia. EC2 USD 0,0209/h e IPv4 dinámica USD 0,005/h mientras esté encendida. EBS USD 2,40/mes para 30 GiB y S3 según uso. Encendida 730 horas, EC2, IPv4 y EBS suman aproximadamente USD 21,31/mes. Detener la instancia conserva EBS y S3. [EC2 T3](https://aws.amazon.com/ec2/instance-types/t3/) · [IPv4](https://aws.amazon.com/vpc/pricing/) · [EBS](https://aws.amazon.com/ebs/pricing/) · [AMI de Canonical](https://documentation.ubuntu.com/aws/aws-how-to/instances/launch-ubuntu-ec2-instance/)
