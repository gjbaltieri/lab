export interface Session {
  mode: 'PRIVATE' | 'DEMO';
  expiresAt: string;
}
export interface Collection {
  collectionId: string;
  name: string;
  visibility: 'PRIVATE' | 'PUBLIC';
}
export interface Material {
  materialId: string;
  versionId: string;
  name: string;
  status: 'PENDING' | 'PROCESSING' | 'READY' | 'FAILED';
  errorCode?: 'INVALID_DOCUMENT' | 'NO_EXTRACTABLE_TEXT' | 'PAGE_LIMIT_EXCEEDED' | 'PROCESSING_FAILED';
  coverage: 'UNKNOWN' | 'FULL' | 'PARTIAL';
  pagesWithoutText: number[];
}
export interface Hit {
  source: { materialId: string; versionId: string; chunkId: string };
  location: { page: number } | { section: string };
  text: string;
}

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export function errorText(error: unknown) {
  return error instanceof ApiError ? error.message : 'Falha de conexão. Verifique a rede e tente novamente.';
}

export function retryDelay(value: string | null, now = Date.now()) {
  if (value && /^\d+$/.test(value)) return Number(value) * 1000;
  const date = value ? Date.parse(value) : NaN;
  return Number.isFinite(date) ? Math.max(0, date - now) : 3000;
}

function sleep(ms: number, signal?: AbortSignal | null) {
  return new Promise<void>((resolve, reject) => {
    const abort = () => {
      clearTimeout(timer);
      reject(signal?.reason);
    };
    const timer = setTimeout(() => {
      signal?.removeEventListener('abort', abort);
      resolve();
    }, ms);
    if (signal?.aborted) abort();
    else signal?.addEventListener('abort', abort, { once: true });
  });
}

// Só uma repetição automática, para leitura. Envios sempre exigem ação explícita.
export async function request<T>(url: string, options: RequestInit = {}): Promise<T> {
  for (let attempt = 0; ; attempt++) {
    const response = await fetch(url, { cache: 'no-store', ...options });
    const { status } = response;
    if (response.ok) return status === 204 ? undefined as T : response.json();
    const data = await response.json().catch(() => null);
    const message = data?.message || (status === 413 ? 'Arquivo acima do limite.' : 'Não foi possível concluir a operação.');
    if (status === 429 || status === 503) {
      const delay = retryDelay(response.headers.get('Retry-After'));
      if (attempt === 0 && (!options.method || options.method === 'GET') && data?.retryable !== false && delay <= 15000) {
        await sleep(delay, options.signal);
        continue;
      }
      throw new ApiError(status, data?.retryable === false ? message :
        `${message} Tente novamente em ${Math.ceil(delay / 1000)} s.`);
    }
    throw new ApiError(status, message);
  }
}

export function post(body: object): RequestInit {
  return { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) };
}

export function upload(file: File): RequestInit {
  const pdf = /\.pdf$/i.test(file.name);
  if (!pdf && !/\.(md|markdown)$/i.test(file.name)) throw new ApiError(415, 'Escolha um PDF ou Markdown.');
  if (!file.size) throw new ApiError(422, 'Escolha um arquivo com conteúdo.');
  if (file.size > 5 * 1024 * 1024) throw new ApiError(413, 'O arquivo ultrapassa 5 MiB.');
  const data = new FormData();
  // Alguns navegadores enviam .md como application/octet-stream.
  data.set('file', file.slice(0, file.size, pdf ? 'application/pdf' : 'text/markdown'), file.name);
  return { method: 'POST', body: data };
}

export function versionPath(source: Pick<Material, 'materialId' | 'versionId'>) {
  return `/materials/${source.materialId}/versions/${source.versionId}`;
}

export function locationLabel(location: Hit['location']) {
  return 'page' in location ? `Página ${location.page}` : `Seção · ${location.section}`;
}

export async function followVersion(base: string, initial: Material, signal: AbortSignal, changed: (item: Material) => void) {
  let current = initial;
  let interval = 1000;
  while (current.status === 'PENDING' || current.status === 'PROCESSING') {
    await sleep(interval, signal);
    current = await request<Material>(base + versionPath(initial), { signal });
    if (signal.aborted) return;
    changed(current);
    interval = Math.min(15000, interval * 2);
  }
}
