# El sitio no abre (frontend sin puerto en el host)

## Síntoma

```bash
docker ps
# podoclinic-frontend   ...   80/tcp, 443/tcp    # ← MAL: no aparece 0.0.0.0:80->80 ni 127.0.0.1:80->80
```

Sin mapeo de puertos, **https://podologia.danysolutions.online** no llega al contenedor.

## Arquitectura en EC2 (recomendada)

1. Contenedor **frontend** escucha en **127.0.0.1:80** (solo local).
2. **nginx del host** en **:443** hace proxy → `http://127.0.0.1:80`.

## Arreglo rápido

Desde la carpeta del proyecto (donde está `docker-compose.ec2.yml`):

```bash
cd ~/podologa/PaginaWeb-Podologia   # o ~/Podologia/PaginaWeb-Podologia

docker compose -f docker-compose.ec2.yml up -d --force-recreate frontend

docker ps --filter name=podoclinic-frontend
# Debe verse: 127.0.0.1:80->80/tcp
```

Nginx del host:

```bash
sudo systemctl status nginx
curl -sI http://127.0.0.1:80/ | head -5
curl -skI https://127.0.0.1/ | head -5
```

Si nginx no está activo:

```bash
sudo bash deploy/ec2-https/setup-selfsigned-ssl.sh podologia.danysolutions.online
sudo bash deploy/ec2-https/install-host-nginx.sh
```

## HTTPS dentro del contenedor (alternativa)

Solo si **no** usas nginx del host:

```bash
sudo bash deploy/ec2-https/prepare-ssl-for-docker.sh podologia.danysolutions.online

docker compose -f docker-compose.ec2.yml -f docker-compose.ec2.tls-flat.yml up -d --force-recreate frontend

docker ps --filter name=podoclinic-frontend
# Debe verse: 0.0.0.0:80->80/tcp y 0.0.0.0:443->443/tcp
```

**Importante:** usa **siempre** `-f docker-compose.ec2.yml` como base; no levantes solo `tls-flat.yml`.

## No hagas esto

```bash
docker run -d --name podoclinic-frontend danielortegalozano/podoclinicam-frontend:latest
# Sin -p 80:80 el sitio no abre desde fuera del contenedor
```

## Security Group AWS

Abrir **443/tcp** (y **80/tcp** si rediriges HTTP→HTTPS).
