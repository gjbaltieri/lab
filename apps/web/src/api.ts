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
export interface MaterialMetadataItem {
  materialId: string;
  originalName: string;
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
  code?: string;
  constructor(status: number, message: string, code?: string) {
    super(message);
    this.status = status;
    this.code = code;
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
    const code = typeof data?.code === 'string' ? data.code : undefined;
    const message = data?.message || (status === 413 ? 'Arquivo acima do limite.' : 'Não foi possível concluir a operação.');
    if (status === 429 || status === 503) {
      const delay = retryDelay(response.headers.get('Retry-After'));
      if (attempt === 0 && (!options.method || options.method === 'GET') && data?.retryable !== false && delay <= 15000) {
        await sleep(delay, options.signal);
        continue;
      }
      throw new ApiError(status, data?.retryable === false ? message :
        `${message} Tente novamente em ${Math.ceil(delay / 1000)} s.`, code);
    }
    throw new ApiError(status, message, code);
  }
}

export async function request<T>(url: string, options: RequestInit = {}): Promise<T> {
  const response = await fetchWithRetry(url, options);
  return response.status === 204 ? undefined as T : response.json();
}

export function post(body: object, idempotencyKey?: string): RequestInit {
  const headers: Record<string, string> = { 'Content-Type': 'application/json' };
  if (idempotencyKey) headers['Idempotency-Key'] = idempotencyKey;
  return { method: 'POST', headers, body: JSON.stringify(body) };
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

export function listCollectionMetadata(base: string, signal?: AbortSignal) {
  return request<{ items: MaterialMetadataItem[] }>(`${base}/materials/metadata`, { signal });
}

export interface OrgMutationOptions {
  idempotencyKey?: string;
  expectedVersionId?: string;
  expectedName?: string;
  signal?: AbortSignal;
}

function normalizeMutationOptions(optionsOrSignal?: OrgMutationOptions | AbortSignal): OrgMutationOptions {
  if (!optionsOrSignal) return {};
  if (optionsOrSignal instanceof AbortSignal) {
    return { signal: optionsOrSignal };
  }
  return optionsOrSignal;
}

export function renameMaterial(
  base: string,
  materialId: string,
  name: string,
  optionsOrSignal?: OrgMutationOptions | AbortSignal,
) {
  const opts = normalizeMutationOptions(optionsOrSignal);
  const body: { name: string; expectedVersionId?: string; expectedName?: string } = { name };
  if (opts.expectedVersionId) body.expectedVersionId = opts.expectedVersionId;
  if (opts.expectedName) body.expectedName = opts.expectedName;
  return request<LibraryItem>(`${base}/materials/${materialId}/rename`, {
    ...post(body, opts.idempotencyKey),
    signal: opts.signal,
  });
}

export function moveMaterial(
  base: string,
  materialId: string,
  targetCollectionId: string,
  optionsOrSignal?: OrgMutationOptions | AbortSignal,
) {
  const opts = normalizeMutationOptions(optionsOrSignal);
  const body: { targetCollectionId: string; expectedVersionId?: string; expectedName?: string } = { targetCollectionId };
  if (opts.expectedVersionId) body.expectedVersionId = opts.expectedVersionId;
  if (opts.expectedName) body.expectedName = opts.expectedName;
  return request<LibraryItem>(`${base}/materials/${materialId}/move`, {
    ...post(body, opts.idempotencyKey),
    signal: opts.signal,
  });
}

export function duplicateMaterial(
  base: string,
  materialId: string,
  targetCollectionId: string,
  name?: string,
  optionsOrSignal?: OrgMutationOptions | AbortSignal,
) {
  const opts = normalizeMutationOptions(optionsOrSignal);
  const body: {
    targetCollectionId: string;
    name?: string;
    expectedVersionId?: string;
    expectedName?: string;
  } = { targetCollectionId };
  const trimmed = name?.trim();
  if (trimmed) body.name = trimmed;
  if (opts.expectedVersionId) body.expectedVersionId = opts.expectedVersionId;
  if (opts.expectedName) body.expectedName = opts.expectedName;
  return request<LibraryItem>(`${base}/materials/${materialId}/duplicate`, {
    ...post(body, opts.idempotencyKey),
    signal: opts.signal,
  });
}

export function splitMaterialName(
  name: string,
  mediaType?: LibraryItem['mediaType'],
): { baseName: string; extension: string } {
  const trimmed = name.trim();
  if (mediaType === 'application/pdf') {
    const match = trimmed.match(/^(.*?)(\.pdf)$/i);
    if (match && match[1]) return { baseName: match[1], extension: match[2] };
    return { baseName: trimmed, extension: '.pdf' };
  }
  if (mediaType === 'text/markdown') {
    const match = trimmed.match(/^(.*?)(\.(?:md|markdown))$/i);
    if (match && match[1]) return { baseName: match[1], extension: match[2] };
    return { baseName: trimmed, extension: '.md' };
  }
  const match = trimmed.match(/^(.*?)(\.(?:pdf|md|markdown))$/i);
  if (match && match[1]) return { baseName: match[1], extension: match[2] };
  return { baseName: trimmed, extension: '' };
}

function sliceByCodePoints(value: string, maxUnits: number): string {
  let out = '';
  for (const ch of value) {
    if (out.length + ch.length > maxUnits) break;
    out += ch;
  }
  return out;
}

export function defaultDuplicateName(name: string, mediaType?: LibraryItem['mediaType']): string {
  const { baseName, extension } = splitMaterialName(name, mediaType);
  const base = baseName.trim() || 'material';
  const maxPrefixAndBase = Math.max(1, 255 - extension.length);
  return sliceByCodePoints(`Cópia de ${base}`, maxPrefixAndBase) + extension;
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

function buildNormalizedIndexMap(text: string): {
  normText: string;
  origStarts: number[];
  origEnds: number[];
} {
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
      // Mapeia cada unidade UTF-16 de `stripped` para manter alinhamento exato com `RegExp.matchAll`.
      for (let k = 0; k < stripped.length; k++) {
        normChars.push(stripped[k]);
        origStarts.push(i);
        origEnds.push(i + chLen);
      }
    }
    i += chLen;
  }

  return { normText: normChars.join(''), origStarts, origEnds };
}

export function findNormalizedMatches(text: string, query: string): Array<{ start: number; end: number }> {
  if (!text) return [];
  const rawTerms = query.trim().split(/\s+/).map(stripDiacritics).filter(Boolean);
  if (!rawTerms.length) return [];

  const uniqueTerms = Array.from(new Set(rawTerms)).sort((a, b) => b.length - a.length);
  const pattern = new RegExp(uniqueTerms.map(escapeRegExp).join('|'), 'g');

  const { normText, origStarts, origEnds } = buildNormalizedIndexMap(text);
  const ranges: Array<{ start: number; end: number }> = [];
  for (const m of normText.matchAll(pattern)) {
    const normStart = m.index ?? 0;
    const normEnd = normStart + m[0].length;
    if (normEnd <= normStart) continue;
    ranges.push({ start: origStarts[normStart], end: origEnds[normEnd - 1] });
  }
  return ranges;
}

export function highlightParts(text: string, query: string): Array<{ text: string; match: boolean }> {
  if (!text) return [];
  const matches = findNormalizedMatches(text, query);
  if (!matches.length) return [{ text, match: false }];

  const parts: Array<{ text: string; match: boolean }> = [];
  let lastOrigEnd = 0;

  for (const { start, end } of matches) {
    if (start > lastOrigEnd) {
      parts.push({ text: text.slice(lastOrigEnd, start), match: false });
    }
    parts.push({ text: text.slice(start, end), match: true });
    lastOrigEnd = end;
  }

  if (lastOrigEnd < text.length) {
    parts.push({ text: text.slice(lastOrigEnd), match: false });
  }
  return parts.length ? parts : [{ text, match: false }];
}

export function centerExcerpt(text: string, query: string, maxLength = 340): string {
  if (!text || text.length <= maxLength) return text;
  const matches = findNormalizedMatches(text, query);
  if (!matches.length) {
    let end = maxLength;
    if (end < text.length && !/\s/.test(text[end])) {
      const lastSpace = text.lastIndexOf(' ', end);
      if (lastSpace > Math.floor(maxLength * 0.6)) end = lastSpace;
    }
    return text.slice(0, end).trimEnd() + '…';
  }

  const first = matches[0];
  const mid = Math.floor((first.start + first.end) / 2);
  let start = Math.max(0, mid - Math.floor(maxLength / 2));
  let end = start + maxLength;
  if (end > text.length) {
    end = text.length;
    start = Math.max(0, end - maxLength);
  }
  if (start > first.start) {
    start = Math.max(0, first.start - 20);
    end = Math.min(text.length, start + maxLength);
  }

  if (start > 0 && !/\s/.test(text[start - 1]) && !/\s/.test(text[start])) {
    const nextSpace = text.indexOf(' ', start);
    if (nextSpace !== -1 && nextSpace < first.start) start = nextSpace + 1;
  }
  if (end < text.length && !/\s/.test(text[end - 1]) && !/\s/.test(text[end])) {
    const prevSpace = text.lastIndexOf(' ', end);
    if (prevSpace >= first.end) end = prevSpace;
  }

  const prefix = start > 0 ? '…' : '';
  const suffix = end < text.length ? '…' : '';
  return prefix + text.slice(start, end).trim() + suffix;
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

export function findExactReadyVersion(
  items: LibraryItem[],
  source: Pick<Material, 'materialId' | 'versionId'>,
): LibraryItem | undefined {
  return items.find(
    m => m.materialId === source.materialId && m.versionId === source.versionId && m.status === 'READY',
  );
}

export function isVersionReadyInLibrary(
  items: LibraryItem[],
  source: Pick<Material, 'materialId' | 'versionId'>,
): boolean {
  return Boolean(findExactReadyVersion(items, source));
}

export function computeNextZoomScale(
  currentEffectiveScale: number,
  direction: 'in' | 'out',
  step = 0.25,
  min = 0.5,
  max = 5,
): number {
  const base = Number.isFinite(currentEffectiveScale) && currentEffectiveScale > 0 ? currentEffectiveScale : 1;
  if (direction === 'in') {
    const effectiveMax = Math.max(max, base);
    return Math.min(effectiveMax, Math.max(base, Number((base + step).toFixed(2))));
  }
  const effectiveMin = Math.min(min, base);
  return Math.max(effectiveMin, Math.min(base, Number((base - step).toFixed(2))));
}

export function handleViewerDownloadError(
  err: unknown,
  callbacks: {
    onExpire: () => void;
    onUnavailable: (err: ApiError) => void;
    clearLocal: () => void;
    setError: (message: string) => void;
  },
): void {
  if (err instanceof ApiError && err.status === 401) {
    callbacks.onExpire();
    return;
  }
  if (err instanceof ApiError && [403, 404, 503].includes(err.status)) {
    callbacks.clearLocal();
    callbacks.onUnavailable(err);
    return;
  }
  callbacks.setError(errorText(err));
}

export async function handleOrgActionError(
  err: unknown,
  options: {
    isTargetOperation: boolean;
    revalidateSource: () => Promise<void>;
    onExpire: () => void;
    onInvalidateAll: (message: string) => void;
    onModalRecoverableError: (message: string) => void;
  },
): Promise<void> {
  if (err instanceof ApiError && err.status === 401) {
    options.onExpire();
    return;
  }
  if (err instanceof ApiError && [403, 404, 503].includes(err.status)) {
    const message = errorText(err);
    options.onInvalidateAll(message);
    if (options.isTargetOperation) {
      try {
        await options.revalidateSource();
      } catch (revalErr) {
        if (revalErr instanceof ApiError && revalErr.status === 401) {
          options.onExpire();
          return;
        }
        options.onInvalidateAll(errorText(revalErr));
      }
    }
    return;
  }
  options.onModalRecoverableError(errorText(err));
}

function collapseNormalizedWithMap(text: string): {
  collapsed: string;
  origStarts: number[];
  origEnds: number[];
} {
  const { normText, origStarts, origEnds } = buildNormalizedIndexMap(text);
  const chars: string[] = [];
  const starts: number[] = [];
  const ends: number[] = [];
  let inSpace = false;

  for (let i = 0; i < normText.length; i++) {
    const ch = normText[i];
    if (/\s/.test(ch)) {
      if (!inSpace && chars.length > 0) {
        chars.push(' ');
        starts.push(origStarts[i]);
        ends.push(origEnds[i]);
        inSpace = true;
      }
    } else {
      chars.push(ch);
      starts.push(origStarts[i]);
      ends.push(origEnds[i]);
      inSpace = false;
    }
  }
  if (chars.length > 0 && chars[chars.length - 1] === ' ') {
    chars.pop();
    starts.pop();
    ends.pop();
  }
  return { collapsed: chars.join(''), origStarts: starts, origEnds: ends };
}

function stripSpacesNormalizedWithMap(text: string): {
  stripped: string;
  origStarts: number[];
  origEnds: number[];
} {
  const { normText, origStarts, origEnds } = buildNormalizedIndexMap(text);
  const chars: string[] = [];
  const starts: number[] = [];
  const ends: number[] = [];

  for (let i = 0; i < normText.length; i++) {
    const ch = normText[i];
    if (!/\s/.test(ch)) {
      chars.push(ch);
      starts.push(origStarts[i]);
      ends.push(origEnds[i]);
    }
  }
  return { stripped: chars.join(''), origStarts: starts, origEnds: ends };
}

function buildSnippetCandidates(snippet: string, query: string, maxNonSpaceChars = 90): string[] {
  const snipMatches = findNormalizedMatches(snippet, query);
  const queryLenNoSpace = stripSpacesNormalizedWithMap(query).stripped.length;
  const minDistinctiveLen = queryLenNoSpace + 6;
  const rawWindows: string[] = [];

  if (snipMatches.length > 0) {
    const m = snipMatches[0];
    const center = Math.floor((m.start + m.end) / 2);
    rawWindows.push(snippet.slice(Math.max(0, center - maxNonSpaceChars), Math.min(snippet.length, center + maxNonSpaceChars)));
    rawWindows.push(snippet.slice(m.start, Math.min(snippet.length, m.start + 64)));
    rawWindows.push(snippet.slice(Math.max(0, m.end - 64), m.end));
  } else {
    rawWindows.push(snippet);
  }

  return rawWindows.filter(w => stripSpacesNormalizedWithMap(w).stripped.length >= minDistinctiveLen);
}

export function findTargetMatchRange(
  fullPageText: string,
  query: string,
  snippet?: string,
): { ranges: Array<{ start: number; end: number }>; targetRange: { start: number; end: number } | null } {
  const ranges = findNormalizedMatches(fullPageText, query);
  if (!ranges.length) return { ranges: [], targetRange: null };

  if (snippet && snippet.trim()) {
    const candidates = buildSnippetCandidates(snippet, query);
    const pageNorm = collapseNormalizedWithMap(fullPageText);
    const pageNoSpace = stripSpacesNormalizedWithMap(fullPageText);

    for (const candidate of candidates) {
      const snipCollapsed = collapseNormalizedWithMap(candidate).collapsed;
      if (snipCollapsed) {
        const snipIdx = pageNorm.collapsed.indexOf(snipCollapsed);
        if (snipIdx !== -1) {
          const origSnipStart = pageNorm.origStarts[snipIdx];
          const origSnipEnd = pageNorm.origEnds[snipIdx + snipCollapsed.length - 1];
          const inside = ranges.find(r => r.start >= origSnipStart && r.end <= origSnipEnd)
            ?? ranges.find(r => r.end > origSnipStart && r.start < origSnipEnd);
          if (inside) return { ranges, targetRange: inside };
        }
      }

      const snipNoSpaceFull = stripSpacesNormalizedWithMap(candidate).stripped;
      const snipNoSpace = snipNoSpaceFull.length > 90 ? snipNoSpaceFull.slice(0, 90) : snipNoSpaceFull;
      if (snipNoSpace) {
        const snipIdx = pageNoSpace.stripped.indexOf(snipNoSpace);
        if (snipIdx !== -1) {
          const origSnipStart = pageNoSpace.origStarts[snipIdx];
          const origSnipEnd = pageNoSpace.origEnds[snipIdx + snipNoSpace.length - 1];
          const inside = ranges.find(r => r.start >= origSnipStart && r.end <= origSnipEnd)
            ?? ranges.find(r => r.end > origSnipStart && r.start < origSnipEnd);
          if (inside) return { ranges, targetRange: inside };
        }
      }
    }

    // Sem fallback silencioso para a primeira ocorrência quando o snippet não corresponde.
    return { ranges, targetRange: null };
  }

  return { ranges, targetRange: ranges[0] };
}

export interface SpanHighlightSegment {
  text: string;
  match: boolean;
  isTarget: boolean;
}

export function computeSpanHighlightSegments(
  spanTexts: string[],
  query: string,
  snippet?: string,
): SpanHighlightSegment[][] {
  const fullPageText = spanTexts.join('');
  const { ranges, targetRange } = findTargetMatchRange(fullPageText, query, snippet);
  if (!ranges.length) {
    return spanTexts.map(text => (text ? [{ text, match: false, isTarget: false }] : []));
  }

  const result: SpanHighlightSegment[][] = [];
  let cursor = 0;

  for (const spanText of spanTexts) {
    const spanStart = cursor;
    const spanEnd = cursor + spanText.length;
    cursor = spanEnd;
    if (!spanText) {
      result.push([]);
      continue;
    }

    const segs: SpanHighlightSegment[] = [];
    let pos = spanStart;

    for (const r of ranges) {
      if (r.end <= spanStart || r.start >= spanEnd) continue;
      const overlapStart = Math.max(spanStart, r.start);
      const overlapEnd = Math.min(spanEnd, r.end);
      if (overlapStart > pos) {
        segs.push({ text: spanText.slice(pos - spanStart, overlapStart - spanStart), match: false, isTarget: false });
      }
      const isTarget = Boolean(targetRange && r.start === targetRange.start && r.end === targetRange.end);
      segs.push({ text: spanText.slice(overlapStart - spanStart, overlapEnd - spanStart), match: true, isTarget });
      pos = overlapEnd;
    }

    if (pos < spanEnd) {
      segs.push({ text: spanText.slice(pos - spanStart), match: false, isTarget: false });
    }
    result.push(segs);
  }

  return result;
}
