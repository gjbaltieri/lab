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
  embeddingStatus?: 'NOT_REQUESTED' | 'PENDING' | 'READY' | 'FAILED';
  errorCode?: 'INVALID_DOCUMENT' | 'NO_EXTRACTABLE_TEXT' | 'PAGE_LIMIT_EXCEEDED' | 'PROCESSING_FAILED';
  coverage: 'UNKNOWN' | 'FULL' | 'PARTIAL';
  pagesWithoutText: number[];
}
export interface LibraryStats {
  pageCount?: number;
  wordCount: number;
  chunkCount: number;
}
export interface LibraryItem extends Material {
  versionNumber: number;
  createdAt: string;
  mediaType: 'application/pdf' | 'text/markdown';
  stats: LibraryStats;
  topTerms: string[];
}
export interface Hit {
  source: { materialId: string; versionId: string; chunkId: string };
  location: { page: number } | { section: string };
  text: string;
}
export interface VersionChunkPage {
  items: Hit[];
  total: number;
  limit: number;
  offset: number;
  hasMore: boolean;
}
export interface ChunkContext {
  target: Hit;
  before: Hit[];
  after: Hit[];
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
async function fetchWithRetry(url: string, options: RequestInit = {}): Promise<Response> {
  for (let attempt = 0; ; attempt++) {
    const response = await fetch(url, { cache: 'no-store', credentials: 'include', ...options });
    const { status } = response;
    if (response.ok) return response;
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

export async function request<T>(url: string, options: RequestInit = {}): Promise<T> {
  const response = await fetchWithRetry(url, options);
  return response.status === 204 ? undefined as T : response.json();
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

export function getCollectionLibrary(base: string, signal?: AbortSignal) {
  return request<{ items: LibraryItem[] }>(`${base}/library`, { signal });
}

export function listVersionChunks(
  base: string,
  source: Pick<Material, 'materialId' | 'versionId'>,
  offset = 0,
  limit = 20,
  signal?: AbortSignal,
) {
  const params = new URLSearchParams({ offset: String(offset), limit: String(limit) });
  return request<VersionChunkPage>(`${base}${versionPath(source)}/chunks?${params.toString()}`, { signal });
}

export function getChunkContext(
  base: string,
  source: Hit['source'],
  before = 1,
  after = 1,
  signal?: AbortSignal,
) {
  const params = new URLSearchParams({ before: String(before), after: String(after) });
  return request<ChunkContext>(
    `${base}${versionPath(source)}/chunks/${source.chunkId}/context?${params.toString()}`,
    { signal },
  );
}

export async function fetchVersionFileBlob(
  base: string,
  source: Pick<Material, 'materialId' | 'versionId'>,
  disposition: 'inline' | 'attachment' = 'inline',
  signal?: AbortSignal,
): Promise<Blob> {
  const response = await fetchWithRetry(
    `${base}${versionPath(source)}/file?disposition=${disposition}`,
    { signal },
  );
  return response.blob();
}

export async function downloadVersionFile(
  base: string,
  source: Pick<Material, 'materialId' | 'versionId'>,
  filename: string,
  signal?: AbortSignal,
): Promise<void> {
  const blob = await fetchVersionFileBlob(base, source, 'attachment', signal);
  const objectUrl = URL.createObjectURL(blob);
  try {
    const link = document.createElement('a');
    link.href = objectUrl;
    link.download = filename;
    link.style.display = 'none';
    document.body.appendChild(link);
    link.click();
    link.remove();
  } finally {
    setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
  }
}

function stripDiacritics(value: string): string {
  return value.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
}

function escapeRegExp(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

export function highlightParts(text: string, query: string): Array<{ text: string; match: boolean }> {
  if (!text) return [];
  const rawTerms = query.trim().split(/\s+/).map(stripDiacritics).filter(Boolean);
  if (!rawTerms.length) return [{ text, match: false }];

  const uniqueTerms = Array.from(new Set(rawTerms)).sort((a, b) => b.length - a.length);
  const pattern = new RegExp(uniqueTerms.map(escapeRegExp).join('|'), 'g');

  const normChars: string[] = [];
  const origStarts: number[] = [];
  const origEnds: number[] = [];

  for (let i = 0; i < text.length; ) {
    const cp = text.codePointAt(i)!;
    const chLen = cp > 0xffff ? 2 : 1;
    const stripped = stripDiacritics(text.slice(i, i + chLen));
    if (!stripped) {
      if (origEnds.length > 0) origEnds[origEnds.length - 1] = i + chLen;
    } else {
      for (const sc of stripped) {
        normChars.push(sc);
        origStarts.push(i);
        origEnds.push(i + chLen);
      }
    }
    i += chLen;
  }

  const normText = normChars.join('');
  const parts: Array<{ text: string; match: boolean }> = [];
  let lastOrigEnd = 0;

  for (const m of normText.matchAll(pattern)) {
    const normStart = m.index ?? 0;
    const normEnd = normStart + m[0].length;
    if (normEnd <= normStart) continue;
    const origStart = origStarts[normStart];
    const origEnd = origEnds[normEnd - 1];
    if (origStart > lastOrigEnd) {
      parts.push({ text: text.slice(lastOrigEnd, origStart), match: false });
    }
    parts.push({ text: text.slice(origStart, origEnd), match: true });
    lastOrigEnd = origEnd;
  }

  if (lastOrigEnd < text.length) {
    parts.push({ text: text.slice(lastOrigEnd), match: false });
  }
  return parts.length ? parts : [{ text, match: false }];
}

export function formatStats(stats: LibraryStats, mediaType?: LibraryItem['mediaType']): string {
  const parts: string[] = [];
  if (stats.pageCount != null && mediaType !== 'text/markdown') {
    parts.push(`${stats.pageCount.toLocaleString('pt-BR')} ${stats.pageCount === 1 ? 'página' : 'páginas'}`);
  }
  parts.push(`${stats.wordCount.toLocaleString('pt-BR')} ${stats.wordCount === 1 ? 'palavra' : 'palavras'}`);
  parts.push(`${stats.chunkCount.toLocaleString('pt-BR')} ${stats.chunkCount === 1 ? 'trecho' : 'trechos'}`);
  return parts.join(' · ');
}

export function versionLabel(versionNumber: number, createdAt?: string): string {
  const base = `Versão ${versionNumber}`;
  if (!createdAt) return base;
  const parsed = new Date(createdAt);
  if (Number.isNaN(parsed.getTime())) return base;
  const formatted = new Intl.DateTimeFormat('pt-BR', {
    dateStyle: 'short',
    timeStyle: 'short',
  }).format(parsed);
  return `${base} · ${formatted}`;
}

export function safeMarkdownUrl(url: string): string {
  const trimmed = url.trim();
  if (!trimmed) return '';
  if (trimmed.startsWith('#')) return trimmed;
  try {
    const parsed = new URL(trimmed);
    if (parsed.protocol === 'http:' || parsed.protocol === 'https:') {
      return trimmed;
    }
  } catch {
    return '';
  }
  return '';
}
