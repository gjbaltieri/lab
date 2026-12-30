import { readdirSync, readFileSync } from 'node:fs';
import { createServer } from 'node:http';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import amqplib from 'amqplib';
import pg from 'pg';
import { createStudyHandler } from './app.ts';
import { PgStudyStore } from './store.ts';

const __dirname = dirname(fileURLToPath(import.meta.url));
const port = Number(process.env.PORT ?? 3001);
const databaseUrl = process.env.DATABASE_URL ?? '';
const rabbitmqUrl = process.env.RABBITMQ_URL ?? '';
const internalServiceToken = process.env.INTERNAL_SERVICE_TOKEN ?? '';
const publicOrigin = process.env.PUBLIC_ORIGIN ?? 'http://localhost:8080';
const cookieSecure = process.env.COOKIE_SECURE === 'true';

if (!databaseUrl || !internalServiceToken) {
  throw new Error('DATABASE_URL e INTERNAL_SERVICE_TOKEN são obrigatórios');
}

const MIGRATIONS_LOCK_ID = 748290;

async function runMigrations(dbPool: pg.Pool, migrationsDir: string): Promise<void> {
  const client = await dbPool.connect();
  try {
    await client.query('SELECT pg_advisory_lock($1)', [MIGRATIONS_LOCK_ID]);
    await client.query(`
      CREATE TABLE IF NOT EXISTS schema_migrations (
        id TEXT PRIMARY KEY,
        applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
      )
    `);
    const files = readdirSync(migrationsDir)
      .filter((file) => file.endsWith('.sql'))
      .sort((a, b) => a.localeCompare(b));
    for (const file of files) {
      const existing = await client.query('SELECT 1 FROM schema_migrations WHERE id = $1', [file]);
      if ((existing.rowCount ?? 0) > 0) {
        continue;
      }
      const sql = readFileSync(join(migrationsDir, file), 'utf8');
      await client.query('BEGIN');
      try {
        await client.query(sql);
        await client.query('INSERT INTO schema_migrations (id) VALUES ($1)', [file]);
        await client.query('COMMIT');
      } catch (err) {
        await client.query('ROLLBACK').catch(() => undefined);
        throw err;
      }
    }
  } finally {
    await client.query('SELECT pg_advisory_unlock($1)', [MIGRATIONS_LOCK_ID]).catch(() => undefined);
    client.release();
  }
}

const pool = new pg.Pool({ connectionString: databaseUrl });
await runMigrations(pool, join(__dirname, '../migrations'));

const store = new PgStudyStore(pool);

async function checkBrokerHealth(): Promise<boolean> {
  if (!rabbitmqUrl) return true;
  const conn = await amqplib.connect(rabbitmqUrl);
  try {
    const ch = await conn.createChannel();
    await ch.assertExchange('knowledge.events', 'direct', { durable: true });
    await ch.assertQueue('study.materials.v1.dlq', { durable: true });
    await ch.assertQueue('study.materials.v1', {
      durable: true,
      deadLetterExchange: '',
      deadLetterRoutingKey: 'study.materials.v1.dlq',
    });
    const routingKeys = [
      'DocumentReady.v1',
      'DocumentFailed.v1',
      'EmbeddingStatusChanged.v1',
      'DocumentDeleted.v1',
    ];
    for (const rk of routingKeys) {
      await ch.bindQueue('study.materials.v1', 'knowledge.events', rk);
    }
    await ch.close();
    return true;
  } finally {
    await conn.close();
  }
}

// Limpeza periódica de sessões anônimas expiradas (D-014)
setInterval(() => {
  store.purgeExpiredDemoSessions().catch(() => undefined);
}, 60_000).unref();

const handler = createStudyHandler({
  store,
  publicOrigin,
  internalServiceToken,
  cookieSecure,
  checkBrokerHealth,
});

const server = createServer((req, res) => {
  void handler(req, res);
});

server.listen(port, () => {
  console.log(JSON.stringify({ level: 'info', service: 'study', msg: 'listening', port }));
});
