# HTTPS dentro del frontend (certificado de confianza)

El mensaje **«No seguro»** con HTTPS tachado aparece porque el certificado es **autofirmado** o el CN no coincide con `podologia.danysolutions.online`. Los navegadores solo confían en certificados emitidos por una CA (p. ej. **Let's Encrypt**).

## Arquitectura recomendada

| Antes (autofirmado en host) | Ahora (TLS en frontend) |
|-----------------------------|-------------------------|
| nginx host :443 → 127.0.0.1:9080 | Contenedor frontend :443 con cert montado |
| Certificado autofirmado | Let's Encrypt en `/etc/letsencrypt/live/...` |

## Pasos en la EC2

### 1. DNS

`podologia.danysolutions.online` debe apuntar a la IP pública de la EC2.

### 2. Obtener certificado Let's Encrypt

```bash
cd ~/podologa/PaginaWeb-Podologia/deploy/ec2-https
sudo bash obtain-letsencrypt-cert.sh podologia.danysolutions.online tu@email.com
```

### 3. Dejar de usar nginx del host en 443

```bash
sudo systemctl stop nginx
sudo systemctl disable nginx
```

### 4. Imagen frontend con entrypoint TLS

En tu PC (con el repo actualizado):

```bash
cd frontend
docker build -t danielortegalozano/podoclinicam-frontend:latest .
docker push danielortegalozano/podoclinicam-frontend:latest
```

En la EC2: `docker compose ... pull frontend`

### 5. Certificados planos para `tls-flat` (recomendado en EC2)

Si usas `docker-compose.ec2.tls-flat.yml`, el entrypoint busca **`/etc/nginx/ssl/fullchain.pem`** (no solo Let's Encrypt en `live/`):

```bash
sudo bash prepare-ssl-for-docker.sh podologia.danysolutions.online
ls -la /opt/podoclinic-ssl/
```

### 6. Levantar con TLS en el contenedor

`.env` (junto al compose):

```env
FRONTEND_URL=https://podologia.danysolutions.online
PUBLIC_BASE_URL=https://podologia.danysolutions.online
CORS_ORIGINS=https://podologia.danysolutions.online
SSL_CERT_DIR=/etc/letsencrypt/live/podologia.danysolutions.online
```

```bash
cd ~/podologa/PaginaWeb-Podologia
docker compose -f docker-compose.ec2.yml -f docker-compose.ec2.tls.yml up -d --force-recreate frontend backend
```

Comprueba:

```bash
docker ps | grep frontend
# Debe mostrar 0.0.0.0:443->443/tcp y :80->80/tcp
curl -I https://podologia.danysolutions.online/
```

### 6. Renovación (cada ~90 días)

```bash
sudo certbot renew --quiet
docker compose -f docker-compose.ec2.yml -f docker-compose.ec2.tls.yml up -d --force-recreate frontend
```

Cron sugerido: `0 3 * * * root certbot renew --quiet && cd ... && docker compose ... up -d --force-recreate frontend`

## Security Group

- **443** → frontend (HTTPS público)
- **80** → frontend (redirección a HTTPS y renovación certbot)

No hace falta exponer **9080** ni nginx del host.

## OWASP ZAP (alertas medias)

Lista completa y comprobaciones: **[SECURITY-ZAP.md](./SECURITY-ZAP.md)**.

## Cabeceras de seguridad (CSP / OWASP ZAP)

La imagen `podoclinicam-frontend` envía `Content-Security-Policy` y cabeceras relacionadas desde nginx (`frontend/nginx-csp-ssl.conf` en HTTPS). Tras cambiar esos archivos, **rebuild + push + pull** en EC2:

```bash
cd frontend && docker build -t danielortegalozano/podoclinicam-frontend:latest . && docker push danielortegalozano/podoclinicam-frontend:latest
# En EC2:
docker compose -f docker-compose.ec2.yml -f docker-compose.ec2.tls-flat.yml pull frontend
docker compose -f docker-compose.ec2.yml -f docker-compose.ec2.tls-flat.yml up -d --force-recreate frontend
```

Comprobar: `curl -sI https://podologia.danysolutions.online/ | findstr /i content-security`

**Anti-clickjacking (ZAP 10020):** `X-Frame-Options: SAMEORIGIN` y CSP `frame-ancestors 'self'` en HTTPS; la redirección `:80` → HTTPS también envía esas cabeceras (`nginx-ssl.conf` bloque `listen 80`).

**PostHog / CORS (OWASP “Cross-Domain Misconfiguration”):** el snippet cargaba `us-assets.i.posthog.com` con `Access-Control-Allow-Origin: *`. En producción PostHog va por `/phk` (proxy nginx, mismo origen) y el SDK está en el bundle (`posthog-js`). Tras deploy, ZAP ya no debería ver ese dominio externo.

## Nota

Meter el certificado **dentro** del contenedor significa **montar** los archivos de Let's Encrypt (`volumes` en compose), no copiarlos a la imagen. Así puedes renovar sin rebuild.
