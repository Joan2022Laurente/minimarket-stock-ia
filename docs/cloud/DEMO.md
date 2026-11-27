# Demostración privada de El Buen Vecino

EC2 está en SSM y el monitoreo responde en loopback. La demostración de aplicación requiere que se complete la conexión PostgreSQL y el despliegue pase `/ready`. Usar cuentas sintéticas provisionadas por canal privado.

Agrega los ejecutables AWS CLI y Terraform al `PATH` de la sesión. Si el operador usará port forwarding, instala el complemento Session Manager desde Windows con derechos administrativos. [Instalación de AWS](https://docs.aws.amazon.com/systems-manager/latest/userguide/install-plugin-windows.html)

1. Consultar el estado con `.\infra\scripts\cloud.ps1 status`. Si está detenida y el operador autoriza el arranque, ejecutar `.\infra\scripts\cloud.ps1 start -ApproveWrite`.
2. Con AWS CLI y Session Manager Plugin disponibles, abrir un túnel hacia la aplicación. Usar una consola separada para cada panel.

   ```powershell
   $id = terraform -chdir=infra/environments/demo output -raw ec2_instance_id
   aws --profile buenvecino-tf --region us-east-2 ssm start-session --target $id --document-name AWS-StartPortForwardingSession --parameters 'portNumber=["8080"],localPortNumber=["8080"]'
   ```

   Aplicación en `http://localhost:8080/` y readiness en `http://localhost:8080/ready`. Para Grafana y Prometheus, repetir con los puertos `3000` y `9090` respectivamente.

3. Iniciar sesión como administrador y como cajero en sesiones separadas. Consultar un producto de prueba.
4. Registrar una venta sintética, cotejar el stock y comprobar el historial y la persistencia.
5. Mostrar la recomendación de reposición si el estado del artefacto y los datos lo permiten.
6. Mostrar targets activos, dashboards y recursos del host. Mostrar el respaldo verificado sin publicar su clave, datos ni metadatos privados.
7. Al terminar y con autorización, ejecutar `.\infra\scripts\cloud.ps1 backup -ApproveWrite` si se desea un respaldo manual y `.\infra\scripts\cloud.ps1 stop -ApproveWrite` para el apagado ordenado. Verificar `stopped` con `status`.
