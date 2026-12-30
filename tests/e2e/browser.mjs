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
  await selectFile('flora.md', '# Florestas\nO ipê floresce no inverno.');
  await click('Enviar material');
  await visible('flora.md');
  await visible('Pronto');
  await fill('query', 'inverno');
  await click('Pesquisar');
  await visible('Florestas');
  await click('Abrir trecho');
  await visible('Fechar trecho');
  await call('Emulation.setDeviceMetricsOverride', {width: 375, height: 812, deviceScaleFactor: 1, mobile:true});
  await check('document.documentElement.scrollWidth <= innerWidth', 'largura móvel');
  await click('Excluir');
  await click('Confirmar exclusão');
  await visible('Acesso bloqueado');
  await selectFile('invalido.pdf', '%PDF-1.4 corrompido');
  await click('Enviar material');
  await visible('Arquivo inválido');
  await click('Encerrar sessão');
  await click('Iniciar demonstração');
  await fill('query', 'revisão');
  await click('Pesquisar');
  await visible('Abrir trecho');
  await check('!document.querySelector("input[type=file]")', 'demo sem upload');
  console.log('CT-16 T-007 OK: conta, coleção, envio, busca, referência, móvel, exclusão, PDF inválido e demo');
} finally {
  const stopped = chrome.exitCode === null ? once(chrome, 'exit') : Promise.resolve();
  if (chrome.exitCode === null) await call('Browser.close').catch(() => chrome.kill());
  await stopped;
  await rm(profile, {recursive: true, force: true, maxRetries: 5});
}
