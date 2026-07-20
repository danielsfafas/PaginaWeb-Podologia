# Login y branding tras un deploy

## Importante: no se borraron tus imágenes con el fix de seguridad

Logo, hero y foto lateral **no van dentro de la imagen Docker del frontend**. Se guardan en:

1. **MongoDB** (`clinic_info`: URLs como `/api/clinic-site-images/...`)
2. **Volumen Docker** `product_images` → en el backend `/app/product-images/site-public/`

Un `docker compose pull frontend` **no** restaura el logo viejo en la base de datos.  
Si ves el logo antiguo (libélula Emergent), suele ser porque:

- El **API no responde** y el navegador usa el logo por defecto del código, o
- Los **archivos del volumen** ya no existen (404) pero Mongo sigue con la ruta antigua.

## 1. Comprobar que el stack está arriba

```bash
docker ps | grep podoclinic
curl -s https://podologia.danysolutions.online/api/products?active_only=true | head -c 80
curl -s https://podologia.danysolutions.online/api/clinic-info | head -c 400
```

En `clinic-info` deben aparecer `logo_url`, `hero_image_url`, `clinic_section_image_url` con tus rutas `/api/clinic-site-images/...`.

```bash
docker exec podoclinic-backend ls -la /app/product-images/site-public/ | head
```

Si la carpeta está vacía pero Mongo tiene URLs, hay que **volver a subir** las imágenes en **Admin → Sitio público** (super admin).

## 2. Login «Credenciales inválidas»

Al **recrear el backend**, la contraseña del admin se **sincroniza** con el `.env` de la EC2:

| Variable | Uso |
|----------|-----|
| `ADMIN_EMAIL` + `ADMIN_PASSWORD` | Usuario `admin@podoclinicam.com` |
| `SUPER_ADMIN_USERNAME` + `SUPER_ADMIN_PASSWORD` | Ej. `dortega` |

```bash
cd ~/podologa/PaginaWeb-Podologia
grep -E '^ADMIN_|^SUPER_ADMIN_' .env | sed 's/PASSWORD=.*/PASSWORD=***/'
docker exec podoclinic-backend cat /app/memory/test_credentials.md 2>/dev/null
```

Prueba login directo:

```bash
curl -sS -X POST http://127.0.0.1:8000/api/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"login":"dortega","password":"LA_CLAVE_DE_SUPER_ADMIN_PASSWORD_EN_ENV"}'
```

Si devuelve `token`, usa **esa misma clave** en el navegador (usuario `dortega` o el email del super admin).

Si solo quieres el admin por correo:

```bash
# Tras cambiar ADMIN_PASSWORD en .env:
docker compose -f docker-compose.ec2.yml up -d --force-recreate backend
```

## 3. Frontend en bucle (nginx `map`)

Si `podoclinic-frontend` está en **Restarting**, el login y `/api` fallan. Usa la imagen frontend con `nginx-csp-map.conf` en **`conf.d/`** (último push), no la que incluía `map` dentro de `server`.

```bash
docker logs podoclinic-frontend --tail 20
```

## 4. Volver a dejar logo e imágenes como los tenías

1. Entra con **super admin** (`dortega` + `SUPER_ADMIN_PASSWORD` del `.env`).
2. **Admin → Sitio público** → vuelve a subir logo, hero e imagen lateral.
3. Guarda cambios.

Eso actualiza Mongo y el volumen; no hace falta tocar el código de vulnerabilidades.
