# Expedientes clínicos en producción (404 en crear expediente)

## Diagnóstico en la EC2

```bash
curl -s https://podologia.danysolutions.online/api/health/clinical-module
```

| Respuesta | Significado |
|-----------|-------------|
| `{"ok":true,"module":"clinical_records",...}` | Backend correcto; si falla crear expediente, revisar id de cita en Mongo |
| `{"detail":"Not Found"}` o HTML 404 | **Imagen backend antigua** sin `clinical_records.py` |

```bash
docker logs podoclinic-backend 2>&1 | grep -i "Rutas clínicas"
# Debe aparecer: Rutas clínicas registradas ...
```

## Desplegar backend + frontend

En PC:

```bash
cd PaginaWeb-Podologia/backend
docker build -t danielortegalozano/podoclinicam-backend:latest .
docker push danielortegalozano/podoclinicam-backend:latest

cd ../frontend
docker build -t danielortegalozano/podoclinicam-frontend:latest .
docker push danielortegalozano/podoclinicam-frontend:latest
```

En EC2:

```bash
cd ~/podologa/PaginaWeb-Podologia
docker compose -f docker-compose.ec2.yml -f docker-compose.ec2.tls-flat.yml pull backend frontend
docker compose -f docker-compose.ec2.yml -f docker-compose.ec2.tls-flat.yml up -d --force-recreate backend frontend
```

## CSP (consola del navegador)

Si ves `style-src 'self'` bloqueando estilos del diálogo, redeploy **frontend** con `nginx-csp-map.conf` actualizado (`style-src 'unsafe-inline'` para Radix/shadcn).

Imágenes externas (p. ej. Google Calendar) requieren `img-src https:` en la misma CSP.

---

## Teléfono compartido (varios pacientes, un celular)

Casos típicos: un familiar agenda citas por WhatsApp con el mismo número para distintas personas (mamá, hijo, etc.).

### Comportamiento del sistema

| Área | Qué hace |
|------|----------|
| **Agenda / WhatsApp** | Cada cita guarda su propio `patient_name` y `patient_phone`. Los recordatorios usan el nombre de **esa** cita. |
| **Expedientes** | Varios expedientes pueden tener el mismo `phone_digits_10` (no es único). |
| **Vincular cita** | En Citas → Historia clínica: se listan coincidencias ordenadas por **similitud de nombre**, no solo por teléfono. |
| **Desvincular** | Botón «Cambiar o desvincular expediente» → `DELETE /api/admin/appointments/{id}/link-patient-record`. |
| **Buscar expedientes** | Pantalla Expedientes: pestaña búsqueda por **Teléfono** (lista todos los expedientes de ese número). |

### Flujo recomendado en recepción

1. Abrir historia clínica desde la cita y leer el **nombre en la cita**.
2. Si coincide un expediente sugerido (badge «Mejor por nombre») → **Vincular**.
3. Si es otra persona con el mismo celular → **Crear nuevo expediente** (el sistema pedirá confirmación si ya hay expedientes con ese teléfono).
4. No vincular solo porque el teléfono coincida si el nombre es distinto.

### API nuevas / cambios (mayo 2026)

- `GET .../clinical-context` incluye `appointment_patient_name`, `same_phone_expediente_count`, `matches[].name_score`, `matches[].recommended`.
- `DELETE .../link-patient-record` desvincula la cita del expediente.
- Coincidencias: puntuación prioriza nombre (`name_score`) sobre teléfono compartido.

---

## Inasistencias («No llegó paciente»)

### Panel Citas (web)

- Botón **No llegó paciente** en detalle del día y en la tabla (citas pendientes/confirmadas).
- Estado `no_show` en Mongo; contador por teléfono en colección `booking_phone_stats`.
- **Leyenda** en la página Citas: borde ámbar = teléfono con inasistencia(s) previa(s) en citas **pendientes**.
- Filtro de estado: **Inasistencia** (`no_show`).

### Settings (admin)

- **Inasistencias antes de mostrar costo de transferencia** (`no_show_max_before_block`, default 2).
- **Monto de transferencia** (`booking_transfer_amount_label`, ej. `$300 MXN`).
- **Plantilla recordatorio** (`booking_transfer_reminder_template`, use `{amount}`).

### Bloqueo y saludo WhatsApp

- Si `no_show_count >= límite`: no se bloquea la agenda; saludo, confirmación y éxito WhatsApp muestran la plantilla con `{amount}`.
- Saludo dinámico: `GET /api/public/wa-tree-greeting-text?phone=5512345678` (o `phone_digits`).
  - Con inasistencias y aún puede agendar: añade línea de transferencia.
  - Si está bloqueado: mensaje de que debe contactar a la clínica.

**Worker del puente WhatsApp:** debe pasar el teléfono del chat en la query al obtener el saludo (antes solo `GET .../wa-tree-greeting-text` sin parámetros). Sin ese cambio, el recordatorio de transferencia no aparece en WhatsApp.

---

## Confirmación de asistencia (recordatorio matutino)

### Horarios (Settings)

- **Recordatorio del día** (`appointment_daily_reminder_time`, ej. `08:00`): un solo lote por día en ventana corta (~20 min, 08:00–08:20). No se dispara al confirmar citas en el panel.
- **Hora límite** (`appointment_daily_attendance_deadline_time`, ej. `10:00`): barrido de cancelación en ventana corta (~10:00–10:20) solo para citas que recibieron el lote de la mañana y no respondieron *1* o *SÍ* por WhatsApp.
- Flags en Mongo (`daily_reminder_batch_sent_on`, `daily_attendance_sweep_done_on`) evitan reenvíos o barridos al reiniciar el backend fuera de esas ventanas.

### API

- `POST /api/admin/appointments/{id}/restore-after-attendance-cancel` — reactiva citas canceladas por `cancel_reason=no_attendance_confirmation`.

### API (inasistencias)

- `POST /api/admin/appointments/{id}/mark-no-show`
- Citas pendientes en `GET /api/appointments` incluyen `booking_flag`, `booking_no_show_count`, `booking_blocked`.
