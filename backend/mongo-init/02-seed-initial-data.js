/**
 * Datos iniciales alineados con ScheduleConfigBase, ClinicInfo y usuario admin
 * del arranque de FastAPI (server.py).
 *
 * Contraseña del admin (coincide con backend/.env por defecto): PodoAdmin2024!
 * Hash bcrypt $2b$, generado con el mismo esquema que bcrypt en Python.
 *
 * Si cambias ADMIN_PASSWORD en .env, al levantar la API el startup sincroniza el hash;
 * o borra el volumen ./data/mongodb y vuelve a crear el contenedor.
 */
const dbName = "podoclinic_db";
const db = db.getSiblingDB(dbName);

const adminEmail = "admin@podoclinicam.com";
// PodoAdmin2024! — debe coincidir con ADMIN_PASSWORD del .env por defecto
const adminPasswordHash =
  "$2b$12$JjKa51/STsNgw1DKl56g5OsgIMk9v.m/x8K6K8nbtg7vGbHcxHS5C";

if (db.users.countDocuments({ email: adminEmail }) === 0) {
  db.users.insertOne({
    email: adminEmail,
    password_hash: adminPasswordHash,
    name: "Administrador",
    role: "admin",
    created_at: new Date().toISOString(),
  });
  print(`[mongo-init] Usuario admin insertado: ${adminEmail}`);
} else {
  print(`[mongo-init] Usuario admin ya existe, se omite inserción`);
}

if (db.schedule_config.countDocuments({}) === 0) {
  db.schedule_config.insertOne({
    opening_time: "09:00",
    closing_time: "17:00",
    lunch_start: "14:00",
    lunch_end: "15:00",
    working_days: [1, 2, 3, 4, 5],
    appointment_duration: 30,
  });
  print("[mongo-init] Horario por defecto insertado");
} else {
  print("[mongo-init] schedule_config ya tiene datos, se omite");
}

if (db.clinic_info.countDocuments({}) === 0) {
  db.clinic_info.insertOne({
    name: "PodoclinicAM",
    address: "Imán, Miguel Hidalgo, 43998 Cd Sahagún, Hgo.",
    phone: "+52 1 595 108 9300",
    email: "danielortegalozano@gmail.com",
    description: "Clínica especializada en podología y cuidado de los pies",
  });
  print("[mongo-init] Datos de clínica insertados");
} else {
  print("[mongo-init] clinic_info ya tiene datos, se omite");
}

print("[mongo-init] Seed inicial completado");
