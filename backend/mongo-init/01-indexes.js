/**
 * Índices alineados con server.py (@app.on_event("startup")).
 * MongoDB usa colecciones (no tablas SQL).
 */
const dbName = "podoclinic_db";
const db = db.getSiblingDB(dbName);

db.users.createIndex({ email: 1 }, { unique: true });
db.users.createIndex({ username: 1 }, { unique: true, sparse: true });
db.products.createIndex({ id: 1 }, { unique: true });
db.appointments.createIndex({ id: 1 }, { unique: true });
db.reviews.createIndex({ id: 1 }, { unique: true });

print(`[mongo-init] Índices creados en ${dbName}`);
