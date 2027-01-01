// Teste local sem dependências. Perfil novo, conexão privada por pipe e apenas localhost.
import { spawn } from 'node:child_process';
import { mkdtemp, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { once } from 'node:events';
import { setTimeout as wait } from 'node:timers/promises';

const port = Number(process.env.GATEWAY_PORT || 8080);
const profile = await mkdtemp(join(tmpdir(), 'gaplab-e2e-'));
const chrome = spawn(process.env.CHROME || (process.platform === 'win32'
  ? 'C:/Program Files/Google/Chrome/Application/chrome.exe' : 'google-chrome'), [
  '--headless', '--remote-debugging-pipe', '--no-first-run', '--disable-background-networking',
  '--user-data-dir=' + profile, 'about:blank',
], { stdio: ['ignore', 'ignore', 'ignore', 'pipe', 'pipe'], windowsHide: true });

let pending = '', id = 0, sessionId;
const calls = new Map();
chrome.stdio[4].setEncoding('utf8').on('data', part => {
  const frames = (pending + part).split('\0');
  pending = frames.pop();
  for (const frame of frames) {
    const message = JSON.parse(frame);
    calls.get(message.id)?.(message);
  }
});
function call(method, params = {}) {
  return new Promise((resolve, reject) => {
    const key = ++id;
    const timer = setTimeout(() => reject(Error('Tempo excedido em ' + method)), 12000);
    calls.set(key, message => {
      clearTimeout(timer);
      calls.delete(key);
      if (message.error) reject(Error(message.error.message));
      else resolve(message.result);
    });
    chrome.stdio[3].write(JSON.stringify({ id: key, sessionId, method, params }) + '\0');
  });
}

async function check(expression, label) {
  for (let i = 0; i < 120; ++i) {
    const { result, exceptionDetails } = await call('Runtime.evaluate', { expression, returnByValue: true });
    if (exceptionDetails) throw Error(label + ': ' + exceptionDetails.text);
    if (result.value) return;
    await wait(200);
  }
  throw Error('Condição não alcançada: ' + label);
}
const click = label => check(`(() => {
  const b = [...document.querySelectorAll('button')].find(x => x.innerText.trim() === ${JSON.stringify(label)});
  if (!b || b.disabled) return false;
  b.click(); return true;
})()`, label);
const visible = text => check(`document.body?.innerText.includes(${JSON.stringify(text)})`, text);
const fill = (name, value) => check(`(() => {
  const input = document.querySelector('input[name="${name}"]');
  if (!input || input.disabled) return false;
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(input,${JSON.stringify(value)});
  input.dispatchEvent(new Event('input', {bubbles:true})); return true;
})()`, name);
const selectFile = (name, content) => check(`(() => {
  const input = document.querySelector('input[type=file]');
  if (!input || input.disabled) return false;
  const transfer = new DataTransfer();
  transfer.items.add(new File([${JSON.stringify(content)}], ${JSON.stringify(name)}));
  input.files = transfer.files;
  input.dispatchEvent(new Event('change', {bubbles:true})); return true;
})()`, name);

// PDF ASCII com texto na primeira página e a segunda em branco.
function mixedPdf() {
  const content = 'BT /F1 16 Tf 20 100 Td (Clorofila vegetal) Tj ET\n';
  const objects = [
    '<< /Type /Catalog /Pages 2 0 R >>',
    '<< /Type /Pages /Kids [3 0 R 4 0 R] /Count 2 /MediaBox [0 0 320 240] >>',
    '<< /Type /Page /Parent 2 0 R /Resources << /Font << /F1 5 0 R >> >> /Contents 6 0 R >>',
    '<< /Type /Page /Parent 2 0 R /Resources << >> >>',
    '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
    `<< /Length ${content.length} >>\nstream\n${content}endstream`,
  ];
  let pdf = '%PDF-1.4\n';
  const offsets = ['0000000000 65535 f '];
  objects.forEach((object, i) => {
    offsets.push(String(pdf.length).padStart(10, '0') + ' 00000 n ');
    pdf += `${i + 1} 0 obj\n${object}\nendobj\n`;
  });
  return pdf + `xref\n0 ${offsets.length}\n${offsets.join('\n')}\n` +
    `trailer\n<< /Size ${offsets.length} /Root 1 0 R >>\nstartxref\n${pdf.length}\n%%EOF\n`;
}

// PDF com duas ocorrências distintas ("Clorofila inicial" e "Clorofila final") na página 2.
function multiOccurrencePdf() {
  const p1 = 'BT /F1 16 Tf 40 740 Td (Pagina 1 Introducao) Tj ET\n';
  const filler = Array.from({ length: 55 }, (_, i) =>
    `BT /F1 10 Tf 40 ${700 - i * 11} Td (Vegetacao verde folhagem plantas agua terra luz) Tj ET`
  ).join('\n');
  const p2 = 'BT /F1 18 Tf 40 740 Td (Clorofila inicial) Tj ET\n' + filler + '\nBT /F1 18 Tf 40 50 Td (Clorofila final) Tj ET\n';
  const p3 = 'BT /F1 16 Tf 40 740 Td (Pagina 3 Conclusao) Tj ET\n';
  const objects = [
    '<< /Type /Catalog /Pages 2 0 R >>',
    '<< /Type /Pages /Kids [3 0 R 4 0 R 5 0 R] /Count 3 /MediaBox [0 0 612 792] >>',
    '<< /Type /Page /Parent 2 0 R /Resources << /Font << /F1 6 0 R >> >> /Contents 7 0 R >>',
    '<< /Type /Page /Parent 2 0 R /Resources << /Font << /F1 6 0 R >> >> /Contents 8 0 R >>',
    '<< /Type /Page /Parent 2 0 R /Resources << /Font << /F1 6 0 R >> >> /Contents 9 0 R >>',
    '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
    `<< /Length ${p1.length} >>\nstream\n${p1}endstream`,
    `<< /Length ${p2.length} >>\nstream\n${p2}endstream`,
    `<< /Length ${p3.length} >>\nstream\n${p3}endstream`,
  ];
  let pdf = '%PDF-1.4\n';
  const offsets = ['0000000000 65535 f '];
  objects.forEach((object, i) => {
    offsets.push(String(pdf.length).padStart(10, '0') + ' 00000 n ');
    pdf += `${i + 1} 0 obj\n${object}\nendobj\n`;
  });
  return pdf + `xref\n0 ${offsets.length}\n${offsets.join('\n')}\n` +
    `trailer\n<< /Size ${offsets.length} /Root 1 0 R >>\nstartxref\n${pdf.length}\n%%EOF\n`;
}

try {
  const { targetId } = await call('Target.createTarget', { url: 'about:blank' });
  ({ sessionId } = await call('Target.attachToTarget', { targetId, flatten: true }));
  await call('Page.navigate', { url: 'http://localhost:' + port });
  await click('Criar conta');
  await visible('Cadastrar');
  await fill('email', crypto.randomUUID() + '@example.invalid');
  await fill('password', crypto.randomUUID());
  await click('Cadastrar');
  await fill('name', 'Ecologia');
  await click('Criar coleção');
  const filename = 'flora<mark data-gaplab>.md';
  const heading = '<em data-gaplab>Florestas</em>';
  const excerpt = '<script type="text/plain" data-gaplab>inverno</script>';
  await selectFile(filename, '# ' + heading + '\nO ipê floresce no ' + excerpt);
  await click('Enviar material');
  await visible(filename);
  await visible('Pronto');
  // O analisador lexical do PostgreSQL ignora o interior de script.
  await fill('query', 'floresce');
  await click('Pesquisar');
  const plainText = () => check(`
    document.querySelector('.result-head')?.textContent.includes(${JSON.stringify(filename)}) &&
    document.querySelector('.result-head')?.textContent.includes(${JSON.stringify(heading)}) &&
    document.querySelector('.excerpt')?.textContent.includes(${JSON.stringify(excerpt)}) &&
    !document.querySelector('[data-gaplab]')`, 'nome, seção e trecho renderizados como texto');
  await plainText();
  await click('Abrir trecho');
  await visible('Fechar trecho');
  await plainText();
  const docVersions = '[...document.querySelectorAll(".document small:not(.stats)")].map(n => n.textContent)';
  const { result } = await call('Runtime.evaluate', { expression: docVersions, returnByValue: true });
  const [v1Label] = result.value;
  if (!v1Label || !v1Label.includes('Versão 1')) throw Error('Versão amigável ausente na versão inicial');
  await check('!/[0-9a-f]{8}-[0-9a-f]{4}-/i.test(document.querySelector(".document")?.textContent || "")', 'sem UUID exposto no card');
  const v2Markdown = '# Cerrado\nVegetação adaptada à estiagem.';
  await selectFile(filename, v2Markdown);
  await click('Enviar material');
  await check(`(() => {
    const labels = ${docVersions};
    return document.querySelectorAll('.document').length === 1
      && labels.some(t => t.includes('Versão 2'))
      && !!document.querySelector('.document .READY');
  })()`, 'nova versão pronta no mesmo material');
  await fill('query', 'estiagem');
  await click('Pesquisar');
  await visible('Seção · Cerrado');
  await selectFile('multi.pdf', multiOccurrencePdf());
  await click('Enviar material');
  await visible('multi.pdf');
  await check('document.querySelectorAll(".document .READY").length === 2', 'multi.pdf pronto');
  await fill('query', 'clorofila');
  await click('Pesquisar');
  await visible('Clorofila final');
  await check(`(() => {
    const cards = [...document.querySelectorAll('.result')];
    const finalCard = cards.find(c => c.textContent.includes('Clorofila final'));
    const btn = finalCard && [...finalCard.querySelectorAll('button')].find(b => b.textContent.includes('Abrir na página 2'));
    if (!btn) return false;
    btn.click();
    return true;
  })()`, 'abrir ocorrencia final na pagina 2');
  await check(`(() => {
    const container = document.querySelector('.pdf-pages');
    const mark = document.querySelector('.pdf-text-layer mark[data-target-match="true"]');
    if (!container || !mark) return false;
    const c = container.getBoundingClientRect();
    const r = mark.getBoundingClientRect();
    const spanText = mark.parentElement?.textContent || '';
    return spanText.includes('final') && r.height > 0 && r.top >= c.top - 2 && r.bottom <= c.bottom + 2;
  })()`, 'ocorrencia final visivel no leitor PDF');
  await click('Fechar leitor');
  await check(`(() => {
    const cards = [...document.querySelectorAll('.result')];
    const initCard = cards.find(c => c.textContent.includes('Clorofila inicial'));
    const btn = initCard && [...initCard.querySelectorAll('button')].find(b => b.textContent.includes('Abrir na página 2'));
    if (!btn) return false;
    btn.click();
    return true;
  })()`, 'abrir ocorrencia inicial na pagina 2');
  await check(`(() => {
    const container = document.querySelector('.pdf-pages');
    const mark = document.querySelector('.pdf-text-layer mark[data-target-match="true"]');
    if (!container || !mark) return false;
    const c = container.getBoundingClientRect();
    const r = mark.getBoundingClientRect();
    const spanText = mark.parentElement?.textContent || '';
    return spanText.includes('inicial') && r.height > 0 && r.top >= c.top - 2 && r.bottom <= c.bottom + 2;
  })()`, 'ocorrencia inicial visivel no leitor PDF');
  await click('Fechar leitor');
  const openMenuFor = (name, label) => check(`(() => {
    const card = [...document.querySelectorAll('.document')].find(c => c.textContent.includes(${JSON.stringify(name)}));
    const b = card?.querySelector('button[aria-haspopup=menu]');
    if (!b) return false;
    b.click();
    return true;
  })()`, label);
  const checkMenuTopRight = label => check(`(() => {
    const card = document.querySelector('.document');
    const btn = card?.querySelector('.menu-trigger');
    const svg = btn?.querySelector('svg');
    if (!card || !btn || !svg) return false;
    const cr = card.getBoundingClientRect();
    const br = btn.getBoundingClientRect();
    return br.top - cr.top <= 40 && cr.right - br.right <= 40 && br.height >= 44 && br.width >= 44;
  })()`, label);
  await checkMenuTopRight('menu-trigger svg no canto superior direito desktop');
  await call('Emulation.setDeviceMetricsOverride', {width: 375, height: 812, deviceScaleFactor: 1, mobile:true});
  await check('document.documentElement.scrollWidth <= innerWidth', 'largura móvel');
  await checkMenuTopRight('menu-trigger svg no canto superior direito mobile');
  await openMenuFor(filename, 'abrir menu de acoes');
  await check(`(() => {
    const m = document.querySelector('.menu-dropdown');
    if (!m) return false;
    const r = m.getBoundingClientRect();
    return r.left >= 0 && r.right <= innerWidth;
  })()`, 'menu dropdown visivel dentro da viewport mobile');
  await click('Renomear');
  await check('document.querySelector(".modal-dialog .name-ext")?.textContent.trim() === ".md"', 'extensao fixa .md no modal Renomear');
  await check(`(() => {
    const input = document.querySelector('.modal-dialog input[type=text]');
    if (!input || input.disabled) return false;
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(input, 'Guia Organizado <img src=x onerror=alert(1)>');
    input.dispatchEvent(new Event('input', {bubbles: true}));
    return true;
  })()`, 'preencher novo nome no modal');
  await click('Salvar nome');
  const renamedName = 'Guia Organizado <img src=x onerror=alert(1)>.md';
  await visible(`Material renomeado para "${renamedName}".`);
  await visible('Arquivo original:');
  await check('!document.querySelector(".document img")', 'nome HTML inerte no card');
  await check('document.activeElement?.classList.contains("menu-trigger")', 'foco restaurado no menu-trigger apos Renomear');
  await openMenuFor(renamedName, 'abrir menu para Abrir pelo menu');
  await click('Abrir');
  await check('!!document.querySelector(".markdown-body")', 'leitor Markdown aberto pelo menu');
  await click('Fechar leitor');
  await openMenuFor(renamedName, 'abrir menu para Baixar pelo menu');
  await click('Baixar');
  await check('![...document.querySelectorAll("button")].some(b => b.textContent.includes("Baixando")) && !document.querySelector("[role=alert]")', 'download pelo menu sem erro');
  const { result: dlCheck, exceptionDetails: dlErr } = await call('Runtime.evaluate', {
    awaitPromise: true,
    returnByValue: true,
    expression: `(async () => {
      const cols = await fetch('/study/v1/collections', { credentials: 'same-origin' }).then(r => r.json());
      const col = cols.find(c => c.name === 'Ecologia');
      const [libRes, matRes] = await Promise.all([
        fetch('/knowledge/v1/collections/' + col.collectionId + '/library', { credentials: 'same-origin' }),
        fetch('/knowledge/v1/collections/' + col.collectionId + '/materials', { credentials: 'same-origin' }),
      ]);
      if (libRes.status !== 200 || matRes.status !== 200) return { ok: false, reason: 'status', lib: libRes.status, mat: matRes.status };
      const lib = await libRes.json();
      const mats = await matRes.json();
      if (lib.items.some(i => 'originalName' in i) || mats.some(i => 'originalName' in i)) {
        return { ok: false, reason: 'originalName_exposed' };
      }
      const mat = lib.items.find(i => i.name === ${JSON.stringify(renamedName)});
      if (!mat) return { ok: false, reason: 'material_not_found' };
      const fileRes = await fetch(
        '/knowledge/v1/collections/' + col.collectionId + '/materials/' + mat.materialId + '/versions/' + mat.versionId + '/file?disposition=attachment',
        { credentials: 'same-origin' },
      );
      if (fileRes.status !== 200) return { ok: false, reason: 'file_status', status: fileRes.status };
      const disp = fileRes.headers.get('content-disposition') || '';
      if (!disp.startsWith('attachment')) return { ok: false, reason: 'disposition', disp };
      const got = new Uint8Array(await fileRes.arrayBuffer());
      const expected = new TextEncoder().encode(${JSON.stringify(v2Markdown)});
      if (got.length !== expected.length || got.some((b, idx) => b !== expected[idx])) {
        return { ok: false, reason: 'bytes_mismatch', gotLen: got.length, expLen: expected.length };
      }
      return { ok: true };
    })()`,
  });
  if (dlErr || !dlCheck.value?.ok) {
    throw Error('Falha na validação de download/v1 em Ecologia: ' + (dlErr?.text || JSON.stringify(dlCheck.value)));
  }
  await openMenuFor(renamedName, 'abrir menu para duplicar');
  await click('Duplicar');
  await check('document.querySelector(".modal-note")?.textContent.includes("Versão 1")', 'texto de impacto na cota no modal Duplicar');
  await check('document.querySelector(".modal-dialog button[type=submit]")?.disabled === true', 'confirmar Duplicar desabilitado sem destino');
  await check(`(() => {
    if (document.querySelector('.inline-create-box')) return true;
    const b = [...document.querySelectorAll('button')].find(x => x.innerText.trim() === '+ Criar nova coleção');
    if (!b) return false;
    b.click();
    return true;
  })()`, 'abrir criacao inline de colecao');
  await check(`(() => {
    const input = document.querySelector('.inline-create-box input[type=text]');
    if (!input || input.disabled) return false;
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(input, 'Coleção Duplicada');
    input.dispatchEvent(new Event('input', {bubbles: true}));
    return true;
  })()`, 'preencher nome da nova colecao no modal');
  await check('document.querySelector(".modal-dialog button[type=submit]")?.disabled === false', 'confirmar Duplicar habilitado ao preencher nova colecao');
  await click('Criar e selecionar');
  await click('Cancelar');
  await openMenuFor(renamedName, 'reabrir menu para validar select de Duplicar');
  await click('Duplicar');
  await check('document.querySelector(".modal-dialog button[type=submit]")?.disabled === true', 'confirmar Duplicar desabilitado com select vazio');
  await check(`(() => {
    const sel = document.querySelector('.modal-dialog select');
    if (!sel) return false;
    const opts = [...sel.options].map(o => o.textContent.trim());
    return sel.value === '' && opts[0] === 'Selecione uma coleção...'
      && !opts.some(o => o.includes('Ecologia'))
      && opts.some(o => o.includes('Coleção Duplicada'));
  })()`, 'escolha explicita de destino e ausencia da colecao atual em Duplicar');
  await check(`(() => {
    const sel = document.querySelector('.modal-dialog select');
    const opt = [...sel.options].find(o => o.textContent.includes('Coleção Duplicada'));
    if (!opt) return false;
    sel.value = opt.value;
    sel.dispatchEvent(new Event('change', {bubbles: true}));
    return true;
  })()`, 'selecionar Colecao Duplicada em Duplicar');
  await check('document.querySelector(".modal-dialog button[type=submit]")?.disabled === false', 'confirmar Duplicar habilitado ao selecionar colecao');
  await click('Duplicar');
  await visible('Material duplicado para "Coleção Duplicada".');
  await openMenuFor('multi.pdf', 'abrir menu para mover');
  await click('Mover');
  await check('document.querySelector(".modal-dialog button[type=submit]")?.disabled === true', 'confirmar Mover desabilitado sem destino selecionado');
  await check(`(() => {
    const sel = document.querySelector('.modal-dialog select');
    const opt = [...sel.options].find(o => o.textContent.includes('Coleção Duplicada'));
    if (!opt) return false;
    sel.value = opt.value;
    sel.dispatchEvent(new Event('change', {bubbles: true}));
    return true;
  })()`, 'selecionar Colecao Duplicada em Mover');
  await check('document.querySelector(".modal-dialog button[type=submit]")?.disabled === false', 'confirmar Mover habilitado ao selecionar colecao');
  await click('Mover');
  await visible('Material movido para "Coleção Duplicada".');
  await check(`(() => {
    const b = [...document.querySelectorAll('nav[aria-label="Coleções"] button')].find(x => x.textContent.includes('Coleção Duplicada'));
    if (!b) return false;
    b.click();
    return true;
  })()`, 'selecionar Coleção Duplicada');
  const copiedName = `Cópia de ${renamedName}`;
  await visible(copiedName);
  await visible('multi.pdf');
  const { result: dupSchemaCheck, exceptionDetails: dupSchemaErr } = await call('Runtime.evaluate', {
    awaitPromise: true,
    returnByValue: true,
    expression: `(async () => {
      const cols = await fetch('/study/v1/collections', { credentials: 'same-origin' }).then(r => r.json());
      const col = cols.find(c => c.name === 'Coleção Duplicada');
      const [libRes, matRes] = await Promise.all([
        fetch('/knowledge/v1/collections/' + col.collectionId + '/library', { credentials: 'same-origin' }),
        fetch('/knowledge/v1/collections/' + col.collectionId + '/materials', { credentials: 'same-origin' }),
      ]);
      if (libRes.status !== 200 || matRes.status !== 200) return { ok: false, reason: 'status', lib: libRes.status, mat: matRes.status };
      const lib = await libRes.json();
      const mats = await matRes.json();
      if (lib.items.length < 2 || mats.length < 2) return { ok: false, reason: 'missing_items' };
      if (lib.items.some(i => 'originalName' in i) || mats.some(i => 'originalName' in i)) {
        return { ok: false, reason: 'originalName_exposed' };
      }
      return { ok: true };
    })()`,
  });
  if (dupSchemaErr || !dupSchemaCheck.value?.ok) {
    throw Error('Falha na validação v1 sem originalName em Coleção Duplicada: ' + (dupSchemaErr?.text || JSON.stringify(dupSchemaCheck.value)));
  }
  // B1: abrir material no leitor, abrir modal Renomear, excluir via fetch DELETE, tentar Salvar nome -> 404 limpa modal, leitor e resultados
  await fill('query', 'estiagem');
  await click('Pesquisar');
  await check('document.querySelectorAll(".result").length >= 1', 'resultado visivel antes de excluir via fetch');
  await click('Abrir no material');
  await check('!!document.querySelector(".markdown-body")', 'leitor Markdown aberto antes de excluir via fetch');
  await openMenuFor(copiedName, 'abrir menu para Renomear antes de DELETE externo');
  await click('Renomear');
  await check('!!document.querySelector(".modal-dialog")', 'modal Renomear aberto');
  const { result: delRes, exceptionDetails: delErr } = await call('Runtime.evaluate', {
    awaitPromise: true,
    returnByValue: true,
    expression: `(async () => {
      const cols = await fetch('/study/v1/collections', { credentials: 'same-origin' }).then(r => r.json());
      const col = cols.find(c => c.name === 'Coleção Duplicada');
      const lib = await fetch('/knowledge/v1/collections/' + col.collectionId + '/library', { credentials: 'same-origin' }).then(r => r.json());
      const mat = lib.items.find(i => i.name.includes('Guia Organizado'));
      const res = await fetch('/knowledge/v1/collections/' + col.collectionId + '/materials/' + mat.materialId, {
        method: 'DELETE',
        credentials: 'same-origin',
      });
      return res.status;
    })()`,
  });
  if (delErr || delRes.value !== 202) throw Error('Falha no DELETE externo para B1: ' + (delErr?.text || delRes.value));
  await click('Salvar nome');
  await check(`(() => !document.querySelector('.modal-dialog')
    && !document.querySelector('.markdown-body')
    && !document.querySelector('.pdf-pages')
    && document.querySelectorAll('.result').length === 0
    && document.querySelectorAll('.document').length === 0
    && !!document.querySelector('[role="alert"]'))()`, 'B1: 404 fecha modal, remove leitor e limpa resultados e catalogo');
  await click('Atualizar');
  await openMenuFor('multi.pdf', 'abrir menu para excluir');
  await click('Excluir');
  await click('Confirmar exclusão');
  await visible('Acesso bloqueado');
  await selectFile('plantas.pdf', mixedPdf());
  await click('Enviar material');
  await visible('Cobertura parcial. Páginas sem texto extraível: 2.');
  await fill('query', 'clorofila');
  await click('Pesquisar');
  await visible('Página 1');
  await visible('Clorofila vegetal');
  await click('Abrir na página 1');
  await check('document.querySelectorAll(".pdf-page-frame canvas").length >= 1 && !!document.querySelector(".pdf-text-layer mark.pdf-match")', 'leitor PDF original com camada de texto e destaque');
  await click('Fechar leitor');
  await selectFile('invalido.pdf', '%PDF-1.4 corrompido');
  await click('Enviar material');
  await visible('Arquivo inválido');
  await click('Encerrar sessão');
  await click('Iniciar demonstração');
  await fill('query', 'revisão');
  await click('Pesquisar');
  await visible('Abrir trecho');
  await check('!document.querySelector("input[type=file]")', 'demo sem upload');
  console.log('CT-16 T-007 OK: conta, coleção, texto seguro, versões, busca, referência, móvel, exclusão, PDF misto e inválido, demo');
} finally {
  const stopped = chrome.exitCode === null ? once(chrome, 'exit') : Promise.resolve();
  if (chrome.exitCode === null) await call('Browser.close').catch(() => chrome.kill());
  await stopped;
  await rm(profile, {recursive: true, force: true, maxRetries: 5});
}
