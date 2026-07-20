# OWASP ZAP — por qué “hay más” alertas y qué hacer

## Por qué el informe muestra más vulnerabilidades que antes

**No significa que el servidor esté peor.** Cambió el tipo de revisión:

| Antes (sin CSP) | Ahora (con CSP endurecida) |
|-----------------|---------------------------|
| 1 alerta: “CSP Header Not Set” | El plugin **CSP (10055)** analiza **cada directiva** y genera varias alertas Medium |
| Menos reglas activas | Más reglas activas (meta inválida, wildcard, unsafe-inline, form-action, etc.) |

Muchas capturas de ZAP siguen mostrando la **política antigua** en “Evidence”, por ejemplo:

- `script-src 'self' 'unsafe-inline'`
- `img-src ... https:`
- solo `frame-ancestors 'self'` (meta HTML)

Eso **no coincide** con producción actual. Comprueba siempre en vivo:

```bash
curl -sI https://podologia.danysolutions.online/ | grep -i content-security
curl -sI https://podologia.danysolutions.online/robots.txt | grep -i content-security
curl -s https://podologia.danysolutions.online/ | grep -i googleapis
```

Si ves `script-src 'self'` **sin** `unsafe-inline` y `img-src` **sin** `https:`, el sitio está bien y el informe ZAP es **antiguo o mezclado**.

### Causa raíz que sí existía (ya corregida en repo)

1. **`/robots.txt` devolvía `index.html`** → ZAP leía `<meta CSP>` inválida y creía que faltaba `form-action`.
2. **Google Fonts / PostHog en CDN** → SRI y CORS en dominios externos.
3. **Escaneo HTTP** sin cabeceras en el 301.

## Solución de raíz en el código

- `public/robots.txt` real + `location = /robots.txt` en nginx.
- Sin `<meta http-equiv="Content-Security-Policy">` en `index.html`.
- CSP solo por **cabecera HTTP**, con mapa por tipo (`nginx-csp-map.conf`): HTML vs `text/plain` vs JSON.
- Fuentes `@fontsource` (mismo origen).
- PostHog: solo en producción vía `/phk`, sin grabación de sesión que tire de `us-assets`.
- Script de error en archivo externo (`podoclinic-error-filter.js`).

## Cómo escanear bien (obligatorio)

1. En ZAP: **File → New Session** (no reutilizar el informe anterior).
2. URL semilla: `https://podologia.danysolutions.online/` (solo HTTPS).
3. Tras cada deploy: **pull + recreate frontend** y volver a escanear.

```bash
docker compose -f docker-compose.ec2.yml -f docker-compose.ec2.tls-flat.yml pull frontend
docker compose -f docker-compose.ec2.yml -f docker-compose.ec2.tls-flat.yml up -d --force-recreate frontend
```

## Mapa alerta → estado esperado tras deploy

| Alerta | Estado si `curl` muestra CSP nueva |
|--------|-----------------------------------|
| CSP Header Not Set | Debe desaparecer en `/` |
| CSP Meta Invalid / form-action en robots.txt | Debe desaparecer (robots = text/plain) |
| CSP Wildcard `img-src https:` | Debe desaparecer |
| CSP script-src unsafe-inline | Debe desaparecer |
| CSP style-src unsafe-inline | Puede quedar 1 ( `style-src-attr` en React ) |
| Anti-clickjacking | Debe desaparecer en HTTPS |
| SRI Google Fonts | Debe desaparecer |
| CORS PostHog `us-assets` | Debe desaparecer si no hay peticiones a ese host |

## PostHog y ZAP

El bundle puede contener **cadenas** `posthog.com` (librería). ZAP **activo** a veces pide `us-assets.i.posthog.com` aunque la app use `/phk`.

- Producción: analytics por `/phk` únicamente.
- Escaneo sin analytics: build con `REACT_APP_POSTHOG_ENABLED=false` (ver abajo).

```dockerfile
# En Dockerfile build stage, opcional para auditoría:
# ENV REACT_APP_POSTHOG_ENABLED=false
```

## Posible aviso residual aceptable

**style-src-attr 'unsafe-inline'**: necesario para algunos estilos inline en React. Riesgo bajo frente a `script-src` abierto.
