# HTTPS 443 en EC2 (certificado autofirmado)

## Orden de ejecución en la instancia

1. `sudo bash deploy/ec2-https/setup-selfsigned-ssl.sh TU_IP_O_DOMINIO`
2. Actualizar `~/Podologia/PaginaWeb-Podologia/.env` con `https://...` (ver `.env.ec2.example`)
3. `docker compose -f docker-compose.ec2.yml up -d --force-recreate backend frontend`
4. `sudo bash deploy/ec2-https/install-host-nginx.sh`
5. Abrir **443/tcp** en el Security Group de AWS
6. En `~/whatsapp-qr-bridge/.env`: `PODOCLINIC_PUBLIC_API_BASE` y montaje del `.crt` (ver `.env.ec2.example`)
7. `docker compose -f docker-compose.ec2.yml up -d --force-recreate python-worker`

Guía completa: [DEPLOY_EC2_52.15.58.248.md](../../DEPLOY_EC2_52.15.58.248.md) sección HTTPS.
