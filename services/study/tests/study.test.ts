import assert from 'node:assert/strict';
import { randomUUID } from 'node:crypto';
import { createServer } from 'node:http';
import { after, before, describe, it } from 'node:test';
import { createStudyHandler } from '../src/app.ts';
import { DEMO_TTL_MS } from '../src/auth.ts';
import { InMemoryStudyStore, PUBLIC_DEMO_COLLECTION_ID } from '../src/store.ts';

const ORIGIN = 'http://localhost:8080';
const INTERNAL_TOKEN = 'test-internal-token';

describe('Study API — T-006 (Fundação, isolamento e autenticação)', () => {
  let nowMs = Date.UTC(2026, 11, 30, 12, 0, 0);
  const store = new InMemoryStudyStore(() => nowMs);
  const server = createServer((req, res) => {
    void createStudyHandler({
      store,
      publicOrigin: ORIGIN,
      internalServiceToken: INTERNAL_TOKEN,
      cookieSecure: false,
    })(req, res);
  });
  let baseUrl = '';

  before(async () => {
    await new Promise<void>((resolve) => {
      server.listen(0, '127.0.0.1', () => {
        const addr = server.address();
        if (addr && typeof addr === 'object') {
          baseUrl = `http://127.0.0.1:${addr.port}`;
        }
        resolve();
      });
    });
  });

  after(async () => {
    await new Promise<void>((resolve) => server.close(() => resolve()));
  });

  it('GET /study/v1/health retorna 200 OK', async () => {
    const res = await fetch(`${baseUrl}/study/v1/health`);
    assert.equal(res.status, 200);
    const body = await res.json();
    assert.equal(body.status, 'ok');
  });

  it('rejeita mutação pública sem Origin válido com 403 (CSRF)', async () => {
    const noOrigin = await fetch(`${baseUrl}/study/v1/demo/sessions`, { method: 'POST' });
    assert.equal(noOrigin.status, 403);

    const wrongOrigin = await fetch(`${baseUrl}/study/v1/demo/sessions`, {
      method: 'POST',
      headers: { Origin: 'https://evil.example' },
    });
    assert.equal(wrongOrigin.status, 403);
  });

  it('cria sessão demo isolada, expira após 24h e invalida cookie em endSession (T005-S4)', async () => {
    const startRes = await fetch(`${baseUrl}/study/v1/demo/sessions`, {
      method: 'POST',
      headers: { Origin: ORIGIN },
    });
    assert.equal(startRes.status, 201);
    const setCookie = startRes.headers.get('set-cookie') ?? '';
    assert.match(setCookie, /gaplab_session=/);
    assert.match(setCookie, /HttpOnly/);
    assert.match(setCookie, /SameSite=Lax/);
    const cookiePair = setCookie.split(';')[0];

    // getSession funciona sem renovar
    const beforeCheck = await fetch(`${baseUrl}/study/v1/session`, {
      headers: { Cookie: cookiePair },
    });
    assert.equal(beforeCheck.status, 200);
    const sessionData = await beforeCheck.json();
    assert.equal(sessionData.mode, 'DEMO');

    // Demo não pode criar coleção privada
    const createCol = await fetch(`${baseUrl}/study/v1/collections`, {
      method: 'POST',
      headers: { Origin: ORIGIN, Cookie: cookiePair, 'Content-Type': 'application/json' },
      body: JSON.stringify({ title: 'Proibida' }),
    });
    assert.equal(createCol.status, 403);

    // endSession limpa cookie e rejeita reutilização
    const endRes = await fetch(`${baseUrl}/study/v1/session`, {
      method: 'DELETE',
      headers: { Origin: ORIGIN, Cookie: cookiePair },
    });
    assert.equal(endRes.status, 204);
    const clearCookie = endRes.headers.get('set-cookie') ?? '';
    assert.match(clearCookie, /gaplab_session=;/);
    assert.match(clearCookie, /Max-Age=0/);
    assert.match(clearCookie, /Path=\//);

    const reuseRes = await fetch(`${baseUrl}/study/v1/session`, {
      headers: { Cookie: cookiePair },
    });
    assert.equal(reuseRes.status, 401);
  });

  it('autorização delegada renova 24h uma única vez por interactionId USER e expira após 24h', async () => {
    const startRes = await fetch(`${baseUrl}/study/v1/demo/sessions`, {
      method: 'POST',
      headers: { Origin: ORIGIN },
    });
    const cookiePair = (startRes.headers.get('set-cookie') ?? '').split(';')[0];
    const token = cookiePair.split('=')[1];
    const interactionId = randomUUID();

    // Avança 1h
    nowMs += 60 * 60 * 1000;

    // BACKGROUND não renova
    const bgRes = await fetch(
      `${baseUrl}/study/v1/internal/collections/${PUBLIC_DEMO_COLLECTION_ID}/authorization`,
      {
        method: 'POST',
        headers: {
          Authorization: `Bearer ${INTERNAL_TOKEN}`,
          'X-Delegated-Session': token,
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ action: 'READ', activity: 'BACKGROUND', interactionId }),
      },
    );
    assert.equal(bgRes.status, 200);
    const bgBody = await bgRes.json();
    const initialExp = bgBody.expiresAt;

    // USER renova uma vez
    const userRes1 = await fetch(
      `${baseUrl}/study/v1/internal/collections/${PUBLIC_DEMO_COLLECTION_ID}/authorization`,
      {
        method: 'POST',
        headers: {
          Authorization: `Bearer ${INTERNAL_TOKEN}`,
          'X-Delegated-Session': token,
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ action: 'READ', activity: 'USER', interactionId }),
      },
    );
    assert.equal(userRes1.status, 200);
    const userBody1 = await userRes1.json();
    assert.notEqual(userBody1.expiresAt, initialExp);

    // Mesmo interactionId após +1h não renova novamente
    nowMs += 60 * 60 * 1000;
    const userRes2 = await fetch(
      `${baseUrl}/study/v1/internal/collections/${PUBLIC_DEMO_COLLECTION_ID}/authorization`,
      {
        method: 'POST',
        headers: {
          Authorization: `Bearer ${INTERNAL_TOKEN}`,
          'X-Delegated-Session': token,
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ action: 'READ', activity: 'USER', interactionId }),
      },
    );
    const userBody2 = await userRes2.json();
    assert.equal(userBody2.expiresAt, userBody1.expiresAt);

    // Sem credencial de serviço ou sem sessão delegada -> 401
    const noService = await fetch(
      `${baseUrl}/study/v1/internal/collections/${PUBLIC_DEMO_COLLECTION_ID}/authorization`,
      {
        method: 'POST',
        headers: { 'X-Delegated-Session': token, 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'READ', activity: 'BACKGROUND', interactionId }),
      },
    );
    assert.equal(noService.status, 401);

    // Avança 24h além da última renovação -> expirada (401)
    nowMs += DEMO_TTL_MS + 1000;
    const expiredRes = await fetch(`${baseUrl}/study/v1/session`, {
      headers: { Cookie: cookiePair },
    });
    assert.equal(expiredRes.status, 401);
  });

  it('isola coleções privadas entre usuários autenticados', async () => {
    const regA = await fetch(`${baseUrl}/study/v1/auth/register`, {
      method: 'POST',
      headers: { Origin: ORIGIN, 'Content-Type': 'application/json' },
      body: JSON.stringify({ email: 'alice@example.com', password: 'Password123!' }),
    });
    assert.equal(regA.status, 201);
    const cookieA = (regA.headers.get('set-cookie') ?? '').split(';')[0];

    const regB = await fetch(`${baseUrl}/study/v1/auth/register`, {
      method: 'POST',
      headers: { Origin: ORIGIN, 'Content-Type': 'application/json' },
      body: JSON.stringify({ email: 'bob@example.com', password: 'Password123!' }),
    });
    assert.equal(regB.status, 201);
    const cookieB = (regB.headers.get('set-cookie') ?? '').split(';')[0];
    const tokenB = cookieB.split('=')[1];

    const colRes = await fetch(`${baseUrl}/study/v1/collections`, {
      method: 'POST',
      headers: { Origin: ORIGIN, Cookie: cookieA, 'Content-Type': 'application/json' },
      body: JSON.stringify({ title: 'Coleção Privada Alice' }),
    });
    assert.equal(colRes.status, 201);
    const colA = await colRes.json();

    // Bob não vê coleção privada de Alice
    const listB = await fetch(`${baseUrl}/study/v1/collections`, {
      headers: { Cookie: cookieB },
    });
    const colsB = (await listB.json()) as Array<{ id: string }>;
    assert.equal(colsB.some((c) => c.id === colA.id), false);

    // Bob não obtém autorização para coleção de Alice
    const authB = await fetch(
      `${baseUrl}/study/v1/internal/collections/${colA.id}/authorization`,
      {
        method: 'POST',
        headers: {
          Authorization: `Bearer ${INTERNAL_TOKEN}`,
          'X-Delegated-Session': tokenB,
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ action: 'READ', activity: 'BACKGROUND', interactionId: randomUUID() }),
      },
    );
    assert.equal(authB.status, 403);
  });
});
