# Despliegue en EC2 — Podología (PaginaWeb-Podologia)

> **Servidor compartido con Restaurante (DO `138.197.180.72`):** usa la guía detallada  
> [`docs/DEPLOY_DO_PODOLOGIA_RESTAURANTE.md`](../../docs/DEPLOY_DO_PODOLOGIA_RESTAURANTE.md)  
> (red Docker WA, puertos, checklist post-deploy, errores frecuentes).

Guía práctica para levantar el sitio y la API con Docker. Sustituye `TU_IP` (o dominio HTTPS) donde corresponda; la IP pública actual de referencia es **3.147.93.172**.

## Antes de nada — checklist rápido

| Requisito | Acción |
|-----------|--------|
| Instancia EC2 | Amazon Linux o Ubuntu LTS recomendado |
| Security Group | **80/tcp** abierto al público; **8000/tcp** opcional |
| WhatsApp opcional | **8787** solo desde la propia máquina o Docker (no público) |
| Google Calendar opcional | Archivo **`google-calendar-sa.json`** en el servidor (véase rutas más abajo) |
| Tokens | **`JWT_SECRET`**, **`ADMIN_PASSWORD`**, **`SUPER_ADMIN_PASSWORD`** propios |

## Primera vez en la EC2 (Docker)

**Amazon Linux 2023** (adapta si usas Ubuntu):

```bash
sudo yum update -y
sudo yum install -y git
sudo dnf install -y docker || sudo yum install -y docker
sudo systemctl enable --now docker
sudo usermod -aG docker $USER
newgrp docker
sudo curl -L "https://github.com/docker/compose/releases/latest/download/docker-compose-$(uname -s)-$(uname -m)" -o /usr/local/bin/docker-compose
sudo chmod +x /usr/local/bin/docker-compose
docker compose version
```

En **Ubuntu**:

```bash
sudo apt update && sudo apt install -y ca-certificates curl git docker.io docker-compose-plugin
sudo usermod -aG docker $USER
newgrp docker
```

## Repositorios en la instancia

```bash
mkdir -p ~/Podologia ~/whatsapp-qr-bridge   # opcional segundo repo
cd ~/Podologia
git clone TU_REPO_GIT PaginaWeb-Podologia || true
```

Copia **`google-calendar-sa.json`** a la máquina (solo si usarás Calendar), por ejemplo:

```bash
# desde tu laptop
scp -i TU_CLAVE.pem google-calendar-sa.json ec2-user@TU_IP:~/whatsapp-qr-bridge/
```

Si no usas el repo `whatsapp-qr-bridge`, coloca el JSON donde apunte **`docker-compose.ec2.yml`** (por defecto:  
`/home/ec2-user/whatsapp-qr-bridge/google-calendar-sa.json`). En **Ubuntu** suele ser `ubuntu` en lugar de `ec2-user`: **edita el volumen del servicio `backend`** en ese caso.

---

## 1) Bridge WhatsApp + **worker Python** (proyecto `whatsapp-qr-bridge`)

El archivo `docker-compose.ec2.yml` levanta **tres** servicios:

| Servicio | Contenedor | Puerto host | Rol |
|----------|------------|-------------|-----|
| `redis` | `wa-bridge-redis` | (interno) | Cola entre Node y worker |
| `node-bridge` | `wa-node-bridge` | **8787** | Baileys + HTTP estado / QR |
| **`python-worker`** | **`wa-python-worker`** | **8080** | Recepcionista (árbol/IA), Calendar, sync a Podología |

**Imágenes Docker Hub** (sube con `docker push` desde tu PC si cambiaste código):

- `danielortegalozano/whatsapp-baileys-bridge:latest`
- `danielortegalozano/whatsapp-python-worker:latest`

En la EC2:

```bash
cd ~/whatsapp-qr-bridge

# Coloca google-calendar-sa.json en ESTA carpeta (el compose lo monta con ruta ./google-calendar-sa.json)
# cp .env.ec2.example .env  &&  nano .env
# Asegúrate: WA_BRIDGE_STATUS_TOKEN = WA_BRIDGE_TOKEN de Podología
#             PODOCLINIC_SYNC_TOKEN = PODOCLINIC_INTERNAL_SYNC_TOKEN de Podología

docker compose -f docker-compose.ec2.yml pull
docker compose -f docker-compose.ec2.yml up -d
docker compose -f docker-compose.ec2.yml ps
```

Comprobaciones:

```bash
# Deben salir 3 contenedores "running" o "healthy"
docker compose -f docker-compose.ec2.yml ps

# Worker (health)
curl -s http://127.0.0.1:8080/health

# Puente (401 sin token es normal)
curl -i http://127.0.0.1:8787/status
curl -s -H "X-Bridge-Token: TU_TOKEN" http://127.0.0.1:8787/status
```

El backend Podología llama al puente en **8787** vía `host.docker.internal:8787`. El **worker** llama a la API Podología en **8000** vía `PODOCLINIC_SYNC_URL` (por defecto `http://host.docker.internal:8000/api`). Por eso conviene **arrancar Mongo + backend Podología** antes o en paralelo, y luego el stack del bridge.

**8080** en el Security Group puede quedar **cerrado al mundo** (solo comprobar con `curl` desde la propia EC2).

---

## 2) Podología (proyecto `PaginaWeb-Podologia`)

En la EC2:

```bash
cd ~/Podologia/PaginaWeb-Podologia

# Variables de producción (revisa IPs, JWT, contraseñas y SUPER_ADMIN_*)
cp .env.ec2.example .env
nano .env

# Variables en .deb del backend local no son obligatorias en EC2 si todo va en la raíz .env

docker compose -f docker-compose.ec2.yml pull
docker compose -f docker-compose.ec2.yml up -d
docker compose -f docker-compose.ec2.yml ps
```

**Imágenes en Docker Hub:** el compose usa `danielortegalozano/podoclinicam-backend:latest` y `...frontend:latest`. Tras cada cambio de código tienes que **build + push** desde tu máquina de desarrollo (o CI) antes de hacer **`pull`** en la EC2. Alternativa:

```bash
docker compose up -build -d    # usando docker-compose.yml en dev
```

Para EC2 suele bastar **`pull`** si ya subiste etiquetas `:latest`.

---

## 3) Variables importantes del `.env` en EC2

- **`JWT_SECRET`, `ADMIN_PASSWORD`, `SUPER_ADMIN_PASSWORD`** — valores fuertes.
- **`FRONTEND_URL`, `PUBLIC_BASE_URL`, `CORS_ORIGINS`** — deben usar tu **`http(s)://TU_IP`** o **`https://tu-dominio.com`**. Si añades HTTPS, incluye el origen `https://...` en **`CORS_ORIGINS`** y reinicia backend.
- **`SUPER_ADMIN_PASSWORD`** vacío ⇒ el backend **no crea ni actualiza** el super administrador por variable de entorno.
- **`WA_BRIDGE_TOKEN`** (Podología) = **`WA_BRIDGE_STATUS_TOKEN`** (puente).

---

## Verificaciones rápidas

```bash
curl -I http://TU_IP/
curl -i http://TU_IP/api/
curl -i http://TU_IP/api/auth/me
```

Puente WhatsApp (**mismo** token que en el `.env` del bridge):

```bash
curl -i -H "X-Bridge-Token: TU_TOKEN" http://127.0.0.1:8787/status
```

Logs:

```bash
docker logs podoclinic-backend --tail=120
docker logs podoclinic-frontend --tail=60
docker logs podoclinic-mongodb --tail=30
```

## Seguridad AWS (Security Group)

- Abrir **`80/tcp`** al público (u **443** detrás de un proxy HTTPS).
- **`8000/tcp`** solo si necesitas API directa (opcional).
- **`8787/tcp`** idealmente **no** abierto desde Internet.

## El QR en “Vincular WhatsApp” no aparece

Ver sección anterior en esta guía (puente escuchando, tokens, logs). Resumen:

1. **`docker ps`** y **`curl`** a `8787/status` desde la EC2.
2. Tokens alineados entre bridge y **`WA_BRIDGE_TOKEN`**.
3. **`docker logs podoclinic-backend --tail=100`**.

---

## HTTPS (recomendado en producción)

Opciones típicas: **Caddy**, **nginx** del host como reverse proxy ante el contenedor en `:80`, o **ACM + ALB**. Tras tener HTTPS:

1. Pon **`PUBLIC_BASE_URL`**, **`FRONTEND_URL`** y **`CORS_ORIGINS`** con `https://...`.
2. Reconstruye/actualiza el frontend si cambiabas `REACT_APP_*` (en EC2 suele bastar **`REACT_APP_BACKEND_URL` vacío** para proxy `/api`).
