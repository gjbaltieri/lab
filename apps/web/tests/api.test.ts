import test from 'node:test';
import assert from 'node:assert/strict';
import { setImmediate } from 'node:timers/promises';
import {
  ApiError, request, followVersion, upload, locationLabel, retryDelay,
  highlightParts, centerExcerpt, formatStats, versionLabel, safeMarkdownUrl,
  computeNextZoomScale, computeSpanHighlightSegments, findExactReadyVersion,
  handleViewerDownloadError, isVersionReadyInLibrary, renameMaterial,
  moveMaterial, duplicateMaterial, defaultDuplicateName, type LibraryItem,
} from '../src/api.ts';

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

test('highlightParts realiza busca insensível a acentos, escapa regex e preserva <script> literal', () => {
  const accented = highlightParts('Ação de revisão em educação básica', 'acao educacao');
  assert.deepEqual(
    accented.filter(p => p.match).map(p => p.text),
    ['Ação', 'educação'],
  );
  assert.equal(accented.map(p => p.text).join(''), 'Ação de revisão em educação básica');

  const regexChars = highlightParts('Uso de C++ (teste) [1] na prática', 'c++ (teste) [1]');
  assert.deepEqual(
    regexChars.filter(p => p.match).map(p => p.text),
    ['C++', '(teste)', '[1]'],
  );

  const xss = highlightParts('Texto <script>alert(1)</script> seguro', '<script>');
  assert.deepEqual(xss, [
    { text: 'Texto ', match: false },
    { text: '<script>', match: true },
    { text: 'alert(1)</script> seguro', match: false },
  ]);

  assert.deepEqual(highlightParts('Sem consulta', '   '), [{ text: 'Sem consulta', match: false }]);
});

test('formatStats formata páginas, palavras e trechos para PDF e Markdown', () => {
  assert.equal(
    formatStats({ pageCount: 12, wordCount: 1450, chunkCount: 18 }, 'application/pdf'),
    '12 páginas · 1.450 palavras · 18 trechos',
  );
  assert.equal(
    formatStats({ pageCount: 1, wordCount: 1, chunkCount: 1 }, 'application/pdf'),
    '1 página · 1 palavra · 1 trecho',
  );
  assert.equal(
    formatStats({ wordCount: 320, chunkCount: 5 }, 'text/markdown'),
    '320 palavras · 5 trechos',
  );
});

test('versionLabel formata versão e data em pt-BR sem expor UUID', () => {
  const label = versionLabel(3, '2026-04-10T14:30:00Z');
  assert.match(label, /^Versão 3 · \d{2}\/\d{2}\/\d{2,4}/);
  assert.equal(versionLabel(2), 'Versão 2');
});

test('safeMarkdownUrl permite apenas http, https e âncoras #', () => {
  assert.equal(safeMarkdownUrl('https://exemplo.com/guia'), 'https://exemplo.com/guia');
  assert.equal(safeMarkdownUrl('http://localhost:8080/doc'), 'http://localhost:8080/doc');
  assert.equal(safeMarkdownUrl('#secao-2'), '#secao-2');
  assert.equal(safeMarkdownUrl('javascript:alert(1)'), '');
  assert.equal(safeMarkdownUrl('  JAVASCRIPT:alert(1)  '), '');
  assert.equal(safeMarkdownUrl('data:text/html,<script>alert(1)</script>'), '');
  assert.equal(safeMarkdownUrl('/caminho/relativo'), '');
});

test('centerExcerpt centraliza trecho ao redor da ocorrência, ignora acentos e trata ausência de match', () => {
  const prefix = 'Introdução longa repetida sobre fundamentos teóricos da disciplina. '.repeat(9);
  const longText = `${prefix}Aqui surge educação inclusiva como eixo principal. ${'Complemento final do texto. '.repeat(4)}`;
  assert.ok(longText.length > 500);

  const centered = centerExcerpt(longText, 'educacao', 160);
  assert.ok(centered.startsWith('…'));
  assert.ok(centered.endsWith('…'));
  assert.ok(centered.includes('educação inclusiva'));
  assert.ok(centered.length <= 165);

  const noMatch = centerExcerpt(longText, 'termoinexistente', 120);
  assert.ok(!noMatch.startsWith('…'));
  assert.ok(noMatch.endsWith('…'));
  assert.ok(noMatch.startsWith('Introdução longa'));

  assert.equal(centerExcerpt('Texto curto.', 'curto', 340), 'Texto curto.');
});

test('highlightParts preserva alinhamento UTF-16 com emojis surrogate e acentos NFD decompostos', () => {
  const emojiText = '📚 revisão';
  const emojiParts = highlightParts(emojiText, 'revisão');
  assert.deepEqual(emojiParts, [
    { text: '📚 ', match: false },
    { text: 'revisão', match: true },
  ]);
  assert.equal(emojiParts.map(p => p.text).join(''), emojiText);

  const nfdText = 'Plano de revisa\u0303o em 📚 educac\u0327a\u0303o';
  const nfdParts = highlightParts(nfdText, 'revisao educacao');
  assert.deepEqual(
    nfdParts.filter(p => p.match).map(p => p.text),
    ['revisa\u0303o', 'educac\u0327a\u0303o'],
  );
  assert.equal(nfdParts.map(p => p.text).join(''), nfdText);
});

test('computeNextZoomScale incrementa a partir da escala efetiva em modo fit até 5.0 e nunca encolhe página estreita', () => {
  assert.equal(computeNextZoomScale(1.52, 'in'), 1.77);
  assert.equal(computeNextZoomScale(0.85, 'in'), 1.1);
  assert.equal(computeNextZoomScale(3.29, 'in'), 3.54);
  assert.equal(computeNextZoomScale(5.2, 'in'), 5.2);
  assert.equal(computeNextZoomScale(0.6, 'out'), 0.5);
});

test('computeSpanHighlightSegments trata quebras de linha entre spans e não faz fallback silencioso quando snippet diverge', () => {
  const spans = [
    'Clorofila inicial na folha. ',
    'Texto intermediário longo. ',
    'Clo',
    'rofila\nfinal\nno caule.',
  ];
  const segs = computeSpanHighlightSegments(spans, 'clorofila', 'Resumo de contexto: Clorofila final no caule.');

  assert.deepEqual(segs[0], [
    { text: 'Clorofila', match: true, isTarget: false },
    { text: ' inicial na folha. ', match: false, isTarget: false },
  ]);
  assert.deepEqual(segs[2], [
    { text: 'Clo', match: true, isTarget: true },
  ]);
  assert.deepEqual(segs[3], [
    { text: 'rofila', match: true, isTarget: true },
    { text: '\nfinal\nno caule.', match: false, isTarget: false },
  ]);

  const noFallback = computeSpanHighlightSegments(spans, 'clorofila', 'Trecho totalmente diferente sem correspondência.');
  const targetFlags = noFallback.flat().filter(s => s.match).map(s => s.isTarget);
  assert.deepEqual(targetFlags, [false, false, false]);
});

test('handleViewerDownloadError invalida leitor local e notifica indisponibilidade em 403, 404 e 503', () => {
  for (const status of [403, 404, 503]) {
    let cleared = false;
    let unavailableStatus = 0;
    let expired = false;
    let errorMsg = '';
    handleViewerDownloadError(new ApiError(status, 'Indisponível'), {
      onExpire: () => { expired = true; },
      onUnavailable: err => { unavailableStatus = err.status; },
      clearLocal: () => { cleared = true; },
      setError: msg => { errorMsg = msg; },
    });
    assert.equal(cleared, true);
    assert.equal(unavailableStatus, status);
    assert.equal(expired, false);
    assert.equal(errorMsg, '');
  }

  let expired401 = false;
  handleViewerDownloadError(new ApiError(401, 'Expirada'), {
    onExpire: () => { expired401 = true; },
    onUnavailable: () => assert.fail(),
    clearLocal: () => assert.fail(),
    setError: () => assert.fail(),
  });
  assert.equal(expired401, true);
});

test('findExactReadyVersion e isVersionReadyInLibrary exigem materialId, versionId exato e status READY', () => {
  const baseItem: LibraryItem = {
    materialId: 'm1',
    versionId: 'v2',
    name: 'Guia.pdf',
    status: 'READY',
    coverage: 'FULL',
    pagesWithoutText: [],
    versionNumber: 2,
    createdAt: '2026-04-10T10:00:00Z',
    mediaType: 'application/pdf',
    stats: { pageCount: 3, wordCount: 100, chunkCount: 4 },
    topTerms: ['guia'],
  };

  assert.equal(findExactReadyVersion([baseItem], { materialId: 'm1', versionId: 'v1' }), undefined);
  assert.equal(isVersionReadyInLibrary([baseItem], { materialId: 'm1', versionId: 'v1' }), false);
  assert.equal(findExactReadyVersion([baseItem], { materialId: 'm1', versionId: 'v2' }), baseItem);
  assert.equal(isVersionReadyInLibrary([{ ...baseItem, status: 'PROCESSING' }], { materialId: 'm1', versionId: 'v2' }), false);
});

test('renameMaterial envia POST com novo nome e trata conflito 409', async t => {
  const renamed: LibraryItem = {
    materialId: 'm1',
    versionId: 'v1',
    name: 'Resumo de Biologia',
    originalName: 'biologia.pdf',
    status: 'READY',
    coverage: 'FULL',
    pagesWithoutText: [],
    versionNumber: 1,
    createdAt: '2026-04-10T10:00:00Z',
    mediaType: 'application/pdf',
    stats: { pageCount: 2, wordCount: 80, chunkCount: 2 },
    topTerms: ['biologia'],
  };

  const fetch = t.mock.method(globalThis, 'fetch', async () => Response.json(renamed, { status: 200 }));
  const result = await renameMaterial('/knowledge/v1/collections/c1', 'm1', 'Resumo de Biologia');
  assert.deepEqual(result, renamed);
  assert.equal(fetch.mock.calls[0].arguments[0], '/knowledge/v1/collections/c1/materials/m1/rename');
  const init = fetch.mock.calls[0].arguments[1] as RequestInit;
  assert.equal(init.method, 'POST');
  assert.deepEqual(JSON.parse(String(init.body)), { name: 'Resumo de Biologia' });

  fetch.mock.mockImplementationOnce(async () =>
    Response.json({ message: 'Já existe um material com esse nome.' }, { status: 409 }));
  await assert.rejects(
    renameMaterial('/knowledge/v1/collections/c1', 'm1', 'Duplicado'),
    (err: unknown) => err instanceof ApiError && err.status === 409 && /Já existe/.test(err.message),
  );
});

test('moveMaterial envia targetCollectionId e não repete mutação após 429', async t => {
  const moved: LibraryItem = {
    materialId: 'm1',
    versionId: 'v1',
    name: 'Apostila.pdf',
    status: 'READY',
    coverage: 'FULL',
    pagesWithoutText: [],
    versionNumber: 1,
    createdAt: '2026-04-10T10:00:00Z',
    mediaType: 'application/pdf',
    stats: { pageCount: 1, wordCount: 50, chunkCount: 1 },
    topTerms: [],
  };

  const fetch = t.mock.method(globalThis, 'fetch', async () => Response.json(moved, { status: 200 }));
  const result = await moveMaterial('/knowledge/v1/collections/c1', 'm1', 'c2');
  assert.deepEqual(result, moved);
  assert.equal(fetch.mock.calls[0].arguments[0], '/knowledge/v1/collections/c1/materials/m1/move');
  const init = fetch.mock.calls[0].arguments[1] as RequestInit;
  assert.equal(init.method, 'POST');
  assert.deepEqual(JSON.parse(String(init.body)), { targetCollectionId: 'c2' });

  fetch.mock.mockImplementationOnce(async () =>
    Response.json({ message: 'Limite atingido.' }, { status: 429, headers: { 'Retry-After': '7' } }));
  await assert.rejects(
    moveMaterial('/knowledge/v1/collections/c1', 'm1', 'c2'),
    (err: unknown) => err instanceof ApiError && err.status === 429 && /7 s/.test(err.message),
  );
  assert.equal(fetch.mock.callCount(), 2);
});

test('duplicateMaterial envia payload com ou sem name opcional e trata 409', async t => {
  const copy: LibraryItem = {
    materialId: 'm2',
    versionId: 'v1',
    name: 'Cópia de Guia.pdf',
    originalName: 'Guia.pdf',
    status: 'READY',
    coverage: 'FULL',
    pagesWithoutText: [],
    versionNumber: 1,
    createdAt: '2026-04-10T11:00:00Z',
    mediaType: 'application/pdf',
    stats: { pageCount: 3, wordCount: 100, chunkCount: 4 },
    topTerms: ['guia'],
  };

  const fetch = t.mock.method(globalThis, 'fetch', async () => Response.json(copy, { status: 201 }));
  const res1 = await duplicateMaterial('/knowledge/v1/collections/c1', 'm1', 'c2', 'Cópia de Guia.pdf');
  assert.deepEqual(res1, copy);
  assert.equal(fetch.mock.calls[0].arguments[0], '/knowledge/v1/collections/c1/materials/m1/duplicate');
  assert.deepEqual(
    JSON.parse(String((fetch.mock.calls[0].arguments[1] as RequestInit).body)),
    { targetCollectionId: 'c2', name: 'Cópia de Guia.pdf' },
  );

  await duplicateMaterial('/knowledge/v1/collections/c1', 'm1', 'c1', '   ');
  assert.deepEqual(
    JSON.parse(String((fetch.mock.calls[1].arguments[1] as RequestInit).body)),
    { targetCollectionId: 'c1' },
  );

  fetch.mock.mockImplementationOnce(async () =>
    Response.json({ message: 'Nome já existente na coleção de destino.' }, { status: 409 }));
  await assert.rejects(
    duplicateMaterial('/knowledge/v1/collections/c1', 'm1', 'c2', 'Guia.pdf'),
    (err: unknown) => err instanceof ApiError && err.status === 409,
  );
});

test('defaultDuplicateName gera prefixo em português e respeita limite de 255 caracteres', () => {
  assert.equal(defaultDuplicateName('  Aula 01.pdf  '), 'Cópia de Aula 01.pdf');
  assert.equal(defaultDuplicateName('   '), 'Cópia de material');
  const unicodeLong = '📚_' + 'á'.repeat(260);
  const unicodeResult = defaultDuplicateName(unicodeLong);
  assert.ok(unicodeResult.length <= 255 && unicodeResult.startsWith('Cópia de '));
  const longName = 'A'.repeat(260);
  const result = defaultDuplicateName(longName);
  assert.equal(result.length, 255);
  assert.ok(result.startsWith('Cópia de '));
});

test('renameMaterial e duplicateMaterial não repetem mutação em 429/503 e respeitam AbortSignal', async t => {
  const fetch = t.mock.method(globalThis, 'fetch', async () =>
    Response.json({ message: 'Limite atingido.' }, { status: 429, headers: { 'Retry-After': '1' } }));
  await assert.rejects(
    renameMaterial('/knowledge/v1/collections/c1', 'm1', 'Novo'),
    (err: unknown) => err instanceof ApiError && err.status === 429,
  );
  assert.equal(fetch.mock.calls.length, 1);

  fetch.mock.mockImplementationOnce(async () =>
    Response.json({ message: 'Indisponível.' }, { status: 503, headers: { 'Retry-After': '1' } }));
  await assert.rejects(
    duplicateMaterial('/knowledge/v1/collections/c1', 'm1', 'c2'),
    (err: unknown) => err instanceof ApiError && err.status === 503,
  );
  assert.equal(fetch.mock.calls.length, 2);

  const ac = new AbortController();
  ac.abort();
  fetch.mock.mockImplementationOnce(async (_url, init) => {
    assert.equal((init as RequestInit)?.signal?.aborted, true);
    throw new DOMException('Aborted', 'AbortError');
  });
  await assert.rejects(
    renameMaterial('/knowledge/v1/collections/c1', 'm1', 'Abortado', ac.signal),
    { name: 'AbortError' },
  );
});
