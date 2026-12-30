import { readFileSync } from 'node:fs';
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

const pool = new pg.Pool({ connectionString: databaseUrl });
const migrationSql = readFileSync(join(__dirname, '../migrations/001_init.sql'), 'utf8');
await pool.query(migrationSql);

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
