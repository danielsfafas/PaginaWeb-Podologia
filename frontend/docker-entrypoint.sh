#!/bin/sh
set -e

CONF_DIR="/etc/nginx/conf.d"
mkdir -p "$CONF_DIR"

DOMAIN="${SSL_DOMAIN:-podologia.danysolutions.online}"
# tls-flat.yml: prepare-ssl-for-docker.sh → /opt/podoclinic-ssl montado aquí
FLAT_SSL="/etc/nginx/ssl"
# tls.yml: certbot live (symlinks bajo archive/)
LE_LIVE="/etc/letsencrypt/live/${DOMAIN}"

if [ -r "${FLAT_SSL}/fullchain.pem" ] && [ -r "${FLAT_SSL}/privkey.pem" ]; then
  echo "podoclinic-frontend: modo HTTPS (${FLAT_SSL})"
  cp /etc/nginx/podoclinic-ssl.conf "$CONF_DIR/default.conf"
elif [ -r "${LE_LIVE}/fullchain.pem" ] && [ -r "${LE_LIVE}/privkey.pem" ]; then
  echo "podoclinic-frontend: modo HTTPS (${LE_LIVE})"
  sed "s|/etc/nginx/ssl|${LE_LIVE}|g" /etc/nginx/podoclinic-ssl.conf > "$CONF_DIR/default.conf"
else
  echo "podoclinic-frontend: modo HTTP (sin certificados TLS)"
  echo "  tls-flat: sudo bash deploy/ec2-https/prepare-ssl-for-docker.sh ${DOMAIN}"
  echo "  y montar /opt/podoclinic-ssl:/etc/nginx/ssl:ro (compose tls-flat)"
  echo "  o tls.yml: -v /etc/letsencrypt:/etc/letsencrypt:ro y certbot en ${LE_LIVE}"
  cp /etc/nginx/podoclinic-http.conf "$CONF_DIR/default.conf"
fi

exec nginx -g 'daemon off;'
