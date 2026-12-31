import test from 'node:test';
import assert from 'node:assert/strict';
import { setImmediate } from 'node:timers/promises';
import { ApiError, request, followVersion, upload, locationLabel, retryDelay } from '../src/api.ts';

const pending = {
  materialId: 'material', versionId: 'version', name: 'notas.md',
  status: 'PENDING', coverage: 'UNKNOWN', pagesWithoutText: [],
} as const;

for (const [status, header, delay] of [[429, '4', 4000], [503, null, 3000]] as const) {
  test(`aguarda ${delay}ms após ${status} antes de repetir GET uma vez`, async t => {
    t.mock.timers.enable({ apis: ['setTimeout'] });
    const fetch = t.mock.method(globalThis, 'fetch', async () => Response.json({ ok: true }));
    fetch.mock.mockImplementationOnce(async () => Response.json({ retryable: true }, {
      status, headers: header ? { 'Retry-After': header } : {},
    }));
    const response = request('/knowledge/v1/test');
    await setImmediate();
    t.mock.timers.tick(delay - 1);
    assert.equal(fetch.mock.callCount(), 1);
    t.mock.timers.tick(1);
    assert.deepEqual(await response, { ok: true });
    assert.equal(fetch.mock.callCount(), 2);
  });
}

test('aceita Retry-After em data HTTP e usa espera padrão para valor inválido', () => {
  assert.equal(retryDelay('Thu, 01 Jan 1970 00:00:10 GMT', 4000), 6000);
  assert.equal(retryDelay('inválido'), 3000);
});

test('não reenvia mutação após 503', async t => {
  const fetch = t.mock.method(globalThis, 'fetch', async () =>
    Response.json({ message: 'Indisponível' }, { status: 503, headers: { 'Retry-After': '9' } }));
  await assert.rejects(request('/upload', { method: 'POST' }), /9 s/);
  assert.equal(fetch.mock.callCount(), 1);
});

for (const [status, seconds, retryable, expected] of [
  [429, '16', true, 'Limite atingido. Tente novamente em 16 s.'],
  [503, '1', false, 'Limite atingido.'],
] as const) {
  test(`não repete GET com Retry-After de ${seconds}s e retryable=${retryable}`, async t => {
    const fetch = t.mock.method(globalThis, 'fetch', async () =>
      Response.json({ message: 'Limite atingido.', retryable }, { status, headers: { 'Retry-After': seconds } }));
    const sleep = t.mock.method(globalThis, 'setTimeout');
    await assert.rejects(request('/knowledge/v1/test'), { name: 'Error', status, message: expected });
    assert.equal(fetch.mock.callCount(), 1);
    assert.equal(sleep.mock.callCount(), 0);
  });
}

test('polling usa a versão original e intervalos crescentes até READY', async t => {
  t.mock.timers.enable({ apis: ['setTimeout'] });
  const fetch = t.mock.method(globalThis, 'fetch', async () => Response.json({ ...pending, status: 'READY' }));
  fetch.mock.mockImplementationOnce(async () => Response.json({ ...pending, status: 'PROCESSING' }));
  const states: string[] = [];
  const done = followVersion('/c', pending, new AbortController().signal, item => states.push(item.status));
  t.mock.timers.tick(1000);
  await setImmediate();
  assert.equal(fetch.mock.calls[0].arguments[0], '/c/materials/material/versions/version');
  t.mock.timers.tick(1999);
  assert.deepEqual(states, ['PROCESSING']);
  t.mock.timers.tick(1);
  await done;
  assert.deepEqual(states, ['PROCESSING', 'READY']);
});

test('cancelar a consulta na troca de coleção evita nova sondagem', async t => {
  const fetch = t.mock.method(globalThis, 'fetch', async () => Response.json({}));
  const controller = new AbortController();
  const task = followVersion('/c', pending, controller.signal, () => assert.fail());
  controller.abort();
  await assert.rejects(task, { name: 'AbortError' });
  assert.equal(fetch.mock.callCount(), 0);
});

test('perda de acesso encerra sondagem', async t => {
  t.mock.timers.enable({ apis: ['setTimeout'] });
  const fetch = t.mock.method(globalThis, 'fetch', async () => Response.json({}, { status: 403 }));
  const task = followVersion('/c', pending, new AbortController().signal, () => assert.fail());
  t.mock.timers.tick(1000);
  await assert.rejects(task, (error: unknown) => error instanceof ApiError && error.status === 403);
  assert.equal(fetch.mock.callCount(), 1);
});

test('mantém o nome e o tipo esperados no FormData e rejeita formatos inválidos', () => {
  for (const [name, type] of [['notas.md', 'text/markdown'], ['aula.PDF', 'application/pdf']]) {
    const payload = upload(new File(['texto'], name));
    const file = (payload.body as FormData).get('file') as File;
    assert.equal(file.type, type);
    assert.equal(file.name, name);
  }
  assert.throws(() => upload(new File(['x'], 'a.txt')), ApiError);
  assert.throws(() => upload(new File([], 'vazio.md')), ApiError);
  assert.throws(() => upload(new File([new Uint8Array(5242881)], 'grande.pdf')), ApiError);
});

test('página e seção são referências distintas', () => {
  assert.equal(locationLabel({ page: 2 }), 'Página 2');
  assert.equal(locationLabel({ section: 'Método' }), 'Seção · Método');
});
