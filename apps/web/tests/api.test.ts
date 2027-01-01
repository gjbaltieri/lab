import test from 'node:test';
import assert from 'node:assert/strict';
import { setImmediate } from 'node:timers/promises';
import {
  ApiError, request, followVersion, upload, locationLabel, retryDelay,
  highlightParts, centerExcerpt, formatStats, versionLabel, safeMarkdownUrl,
  computeNextZoomScale, computeSpanHighlightSegments, findExactReadyVersion,
  handleViewerDownloadError, handleOrgActionError, isVersionReadyInLibrary,
  listCollectionMetadata, renameMaterial, moveMaterial, duplicateMaterial,
  defaultDuplicateName, splitMaterialName, type LibraryItem,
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

test('renameMaterial envia POST com novo nome, Idempotency-Key e expectedVersionId/expectedName e trata conflito 409', async t => {
  const renamed: LibraryItem = {
    materialId: 'm1',
    versionId: 'v1',
    name: 'Resumo de Biologia.pdf',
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
  const result = await renameMaterial('/knowledge/v1/collections/c1', 'm1', 'Resumo de Biologia.pdf', {
    idempotencyKey: 'idem-rename-1',
    expectedVersionId: 'v1',
    expectedName: 'biologia.pdf',
  });
  assert.deepEqual(result, renamed);
  assert.equal(fetch.mock.calls[0].arguments[0], '/knowledge/v1/collections/c1/materials/m1/rename');
  const init = fetch.mock.calls[0].arguments[1] as RequestInit;
  assert.equal(init.method, 'POST');
  assert.equal((init.headers as Record<string, string>)['Idempotency-Key'], 'idem-rename-1');
  assert.deepEqual(JSON.parse(String(init.body)), {
    name: 'Resumo de Biologia.pdf',
    expectedVersionId: 'v1',
    expectedName: 'biologia.pdf',
  });

  fetch.mock.mockImplementationOnce(async () =>
    Response.json({ code: 'VERSION_CONFLICT', message: 'Versão desatualizada.' }, { status: 409 }));
  await assert.rejects(
    renameMaterial('/knowledge/v1/collections/c1', 'm1', 'Duplicado.pdf'),
    (err: unknown) => err instanceof ApiError && err.status === 409 && err.code === 'VERSION_CONFLICT',
  );
});

test('moveMaterial envia targetCollectionId, Idempotency-Key e expectedVersionId/expectedName e não repete mutação após 429', async t => {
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
  const result = await moveMaterial('/knowledge/v1/collections/c1', 'm1', 'c2', {
    idempotencyKey: 'idem-move-1',
    expectedVersionId: 'v1',
    expectedName: 'Apostila.pdf',
  });
  assert.deepEqual(result, moved);
  assert.equal(fetch.mock.calls[0].arguments[0], '/knowledge/v1/collections/c1/materials/m1/move');
  const init = fetch.mock.calls[0].arguments[1] as RequestInit;
  assert.equal(init.method, 'POST');
  assert.equal((init.headers as Record<string, string>)['Idempotency-Key'], 'idem-move-1');
  assert.deepEqual(JSON.parse(String(init.body)), {
    targetCollectionId: 'c2',
    expectedVersionId: 'v1',
    expectedName: 'Apostila.pdf',
  });

  fetch.mock.mockImplementationOnce(async () =>
    Response.json({ message: 'Limite atingido.' }, { status: 429, headers: { 'Retry-After': '7' } }));
  await assert.rejects(
    moveMaterial('/knowledge/v1/collections/c1', 'm1', 'c2'),
    (err: unknown) => err instanceof ApiError && err.status === 429 && /7 s/.test(err.message),
  );
  assert.equal(fetch.mock.callCount(), 2);
});

test('duplicateMaterial envia payload com Idempotency-Key, expectedVersionId/expectedName e trata 409', async t => {
  const copy: LibraryItem = {
    materialId: 'm2',
    versionId: 'v1',
    name: 'Cópia de Guia.pdf',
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
  const res1 = await duplicateMaterial('/knowledge/v1/collections/c1', 'm1', 'c2', 'Cópia de Guia.pdf', {
    idempotencyKey: 'idem-dup-1',
    expectedVersionId: 'v1',
    expectedName: 'Guia.pdf',
  });
  assert.deepEqual(res1, copy);
  assert.equal(fetch.mock.calls[0].arguments[0], '/knowledge/v1/collections/c1/materials/m1/duplicate');
  const init0 = fetch.mock.calls[0].arguments[1] as RequestInit;
  assert.equal((init0.headers as Record<string, string>)['Idempotency-Key'], 'idem-dup-1');
  assert.deepEqual(
    JSON.parse(String(init0.body)),
    {
      targetCollectionId: 'c2',
      name: 'Cópia de Guia.pdf',
      expectedVersionId: 'v1',
      expectedName: 'Guia.pdf',
    },
  );

  await duplicateMaterial('/knowledge/v1/collections/c1', 'm1', 'c2', '   ');
  assert.deepEqual(
    JSON.parse(String((fetch.mock.calls[1].arguments[1] as RequestInit).body)),
    { targetCollectionId: 'c2' },
  );

  fetch.mock.mockImplementationOnce(async () =>
    Response.json({ code: 'IDEMPOTENCY_CONFLICT', message: 'Chave reutilizada.' }, { status: 409 }));
  await assert.rejects(
    duplicateMaterial('/knowledge/v1/collections/c1', 'm1', 'c2', 'Guia.pdf'),
    (err: unknown) => err instanceof ApiError && err.status === 409 && err.code === 'IDEMPOTENCY_CONFLICT',
  );
});

test('listCollectionMetadata consulta /materials/metadata sem exigir originalName em LibraryItem', async t => {
  const fetch = t.mock.method(globalThis, 'fetch', async () =>
    Response.json({ items: [{ materialId: 'm1', originalName: 'original.pdf' }] }, { status: 200 }));
  const res = await listCollectionMetadata('/knowledge/v1/collections/c1');
  assert.equal(fetch.mock.calls[0].arguments[0], '/knowledge/v1/collections/c1/materials/metadata');
  assert.deepEqual(res, { items: [{ materialId: 'm1', originalName: 'original.pdf' }] });
});

test('splitMaterialName e defaultDuplicateName preservam extensão .md/.pdf no truncamento para 255 caracteres', () => {
  assert.deepEqual(splitMaterialName('guia.md', 'text/markdown'), { baseName: 'guia', extension: '.md' });
  assert.deepEqual(splitMaterialName('guia', 'text/markdown'), { baseName: 'guia', extension: '.md' });
  assert.deepEqual(splitMaterialName('aula.PDF', 'application/pdf'), { baseName: 'aula', extension: '.PDF' });

  assert.equal(defaultDuplicateName('  Aula 01.pdf  ', 'application/pdf'), 'Cópia de Aula 01.pdf');
  assert.equal(defaultDuplicateName('   '), 'Cópia de material');

  const longPdf = 'A'.repeat(260) + '.pdf';
  const resPdf = defaultDuplicateName(longPdf, 'application/pdf');
  assert.equal(resPdf.length, 255);
  assert.ok(resPdf.startsWith('Cópia de '));
  assert.ok(resPdf.endsWith('.pdf'));

  const longMd = 'B'.repeat(260) + '.md';
  const resMd = defaultDuplicateName(longMd, 'text/markdown');
  assert.equal(resMd.length, 255);
  assert.ok(resMd.startsWith('Cópia de '));
  assert.ok(resMd.endsWith('.md'));

  const unicodeExact = 'a'.repeat(241) + '📚z.pdf';
  const unicodeTrunc = defaultDuplicateName(unicodeExact, 'application/pdf');
  assert.ok(unicodeTrunc.length <= 255 && unicodeTrunc.endsWith('.pdf'));
  assert.equal(unicodeTrunc.isWellFormed(), true);
  assert.ok(!unicodeTrunc.includes('\uFFFD'));
});

test('handleOrgActionError (B1) invalida privacidade em 403/404/503, revalida origem quando destino falha e mantém 409/400/429 no modal', async () => {
  // 1. 401 -> onExpire
  let expired = false;
  await handleOrgActionError(new ApiError(401, 'Expirada'), {
    isTargetOperation: false,
    revalidateSource: async () => assert.fail(),
    onExpire: () => { expired = true; },
    onInvalidateAll: () => assert.fail(),
    onModalRecoverableError: () => assert.fail(),
  });
  assert.equal(expired, true);

  // 2. 403/404/503 em operação na origem (rename) -> invalida tudo imediatamente
  for (const status of [403, 404, 503]) {
    let invalidated = '';
    await handleOrgActionError(new ApiError(status, 'Indisponível'), {
      isTargetOperation: false,
      revalidateSource: async () => assert.fail(),
      onExpire: () => assert.fail(),
      onInvalidateAll: msg => { invalidated = msg; },
      onModalRecoverableError: () => assert.fail(),
    });
    assert.equal(invalidated, 'Indisponível');
  }

  // 3. 403 em operação de destino (move/duplicate) com origem válida -> invalida leitor/busca primeiro e revalida origem
  const events: string[] = [];
  await handleOrgActionError(new ApiError(403, 'Destino proibido'), {
    isTargetOperation: true,
    revalidateSource: async () => { events.push('revalidated'); },
    onExpire: () => assert.fail(),
    onInvalidateAll: msg => { events.push(`invalidated:${msg}`); },
    onModalRecoverableError: () => assert.fail(),
  });
  assert.deepEqual(events, ['invalidated:Destino proibido', 'revalidated']);

  // 4. 404 em operação de destino onde revalidação da origem também falha -> permanece tudo invalidado
  const eventsFail: string[] = [];
  await handleOrgActionError(new ApiError(404, 'Destino não encontrado'), {
    isTargetOperation: true,
    revalidateSource: async () => { throw new ApiError(404, 'Origem também sumiu'); },
    onExpire: () => assert.fail(),
    onInvalidateAll: msg => { eventsFail.push(`invalidated:${msg}`); },
    onModalRecoverableError: () => assert.fail(),
  });
  assert.deepEqual(eventsFail, [
    'invalidated:Destino não encontrado',
    'invalidated:Origem também sumiu',
  ]);

  // 5. 409 (VERSION_CONFLICT / IDEMPOTENCY_CONFLICT / NOT_READY), 400 e 429 -> recuperável no modal
  for (const [status, code] of [[409, 'VERSION_CONFLICT'], [409, 'IDEMPOTENCY_CONFLICT'], [409, 'NOT_READY'], [400, undefined], [429, undefined]] as const) {
    let modalMsg = '';
    await handleOrgActionError(new ApiError(status, `Erro ${status}`, code), {
      isTargetOperation: true,
      revalidateSource: async () => assert.fail(),
      onExpire: () => assert.fail(),
      onInvalidateAll: () => assert.fail(),
      onModalRecoverableError: msg => { modalMsg = msg; },
    });
    assert.equal(modalMsg, `Erro ${status}`);
  }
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
