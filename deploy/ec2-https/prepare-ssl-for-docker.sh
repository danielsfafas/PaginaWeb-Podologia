#!/usr/bin/env bash
# Copia certificados Let's Encrypt a archivos reales (sin symlinks rotos en Docker).
# Uso: sudo bash prepare-ssl-for-docker.sh podologia.danysolutions.online

set -euo pipefail

DOMAIN="${1:-podologia.danysolutions.online}"
SRC="/etc/letsencrypt/live/${DOMAIN}"
DEST="/opt/podoclinic-ssl"

if [[ ! -f "${SRC}/fullchain.pem" ]]; then
  echo "No existe ${SRC}/fullchain.pem — ejecuta antes obtain-letsencrypt-cert.sh"
  exit 1
fi

mkdir -p "$DEST"
cp -L "${SRC}/fullchain.pem" "${DEST}/fullchain.pem"
cp -L "${SRC}/privkey.pem" "${DEST}/privkey.pem"
chmod 644 "${DEST}/fullchain.pem"
chmod 600 "${DEST}/privkey.pem"

echo "OK: certificados listos en ${DEST}/"
ls -la "$DEST"
