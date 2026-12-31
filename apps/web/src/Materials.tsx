import { useCallback, useEffect, useRef, useState } from 'react';
import {
  ApiError, centerExcerpt, downloadVersionFile, errorText, findExactReadyVersion, followVersion,
  formatStats, getChunkContext, getCollectionLibrary, isVersionReadyInLibrary, locationLabel,
  post, request, upload, versionLabel,
  type ChunkContext, type Collection, type Hit, type LibraryItem, type Material,
} from './api.ts';
import { HighlightedText } from './HighlightedText.tsx';
import { MarkdownViewer } from './MarkdownViewer.tsx';
import { PdfViewer } from './PdfViewer.tsx';

const states = { PENDING: 'Na fila', PROCESSING: 'Processando', FAILED: 'Falha', READY: 'Pronto' };
const reasons = {
  INVALID_DOCUMENT: 'Arquivo inválido. Confira o formato e envie um arquivo corrigido.',
  NO_EXTRACTABLE_TEXT: 'Nenhum texto extraível. Envie um documento com texto selecionável.',
  PAGE_LIMIT_EXCEEDED: 'O PDF ultrapassa o limite de 50 páginas.',
  PROCESSING_FAILED: 'Não foi possível processar este arquivo. Verifique o documento.',
};

function Progress({
  base,
  item,
  failed,
  onReady,
}: {
  base: string;
  item: LibraryItem;
  failed: (err: unknown) => void;
  onReady: () => void;
}) {
  const [current, setCurrent] = useState<Material>(item);
  useEffect(() => {
    setCurrent(item);
    if (item.status !== 'PENDING' && item.status !== 'PROCESSING') return;
    const controller = new AbortController();
    void followVersion(base, item, controller.signal, next => {
      setCurrent(next);
      if (next.status === 'READY') onReady();
    }).catch(err => {
      if (!controller.signal.aborted) failed(err);
    });
    return () => controller.abort();
  }, [base, item, failed, onReady]);

  return (
    <div role="status">
      <span className={'badge ' + current.status}>{states[current.status]}</span>
      {current.errorCode && <p>{reasons[current.errorCode]}</p>}
      {current.coverage === 'PARTIAL' &&
        <p>Cobertura parcial. Páginas sem texto extraível: {current.pagesWithoutText.join(', ')}.</p>}
    </div>
  );
}

export function Materials({ collection, expire }: { collection: Collection; expire: () => void }) {
  const base = '/knowledge/v1/collections/' + collection.collectionId;
  const writable = collection.visibility === 'PRIVATE';
  const [items, setItems] = useState<LibraryItem[]>([]);
  const [query, setQuery] = useState('');
  const [submittedQuery, setSubmittedQuery] = useState('');
  const [hits, setHits] = useState<Hit[]>();
  const [context, setContext] = useState<ChunkContext>();
  const [openingChunkId, setOpeningChunkId] = useState('');
  const [downloadingId, setDownloadingId] = useState('');
  const [viewer, setViewer] = useState<{
    item: LibraryItem;
    initialPage?: number;
    highlightQuery?: string;
    highlightSnippet?: string;
  } | null>(null);
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [deleting, setDeleting] = useState('');
  const active = useRef<AbortController | null>(null);
  const chunkAbort = useRef<AbortController | null>(null);

  const clearResults = useCallback(() => {
    chunkAbort.current?.abort();
    setHits(undefined);
    setContext(undefined);
    setOpeningChunkId('');
  }, []);

  const failed = useCallback((err: unknown) => {
    if (err instanceof ApiError && err.status === 401) return expire();
    if (err instanceof ApiError && [403, 404, 503].includes(err.status)) {
      setItems([]);
      clearResults();
      setViewer(null);
    }
    setError(errorText(err));
  }, [expire, clearResults]);

  const run = useCallback(async (status: string, action: (signal: AbortSignal) => Promise<void>) => {
    active.current?.abort();
    const controller = new AbortController();
    active.current = controller;
    setError('');
    setNotice('');
    setBusy(status);
    try {
      await action(controller.signal);
    } catch (err) {
      if (!controller.signal.aborted) failed(err);
    } finally {
      if (!controller.signal.aborted) setBusy('');
    }
  }, [failed]);

  const applyLibraryItems = useCallback((nextItems: LibraryItem[], clearSearchOnStale = false) => {
    setItems(nextItems);
    setViewer(current => {
      if (current && !isVersionReadyInLibrary(nextItems, current.item)) {
        if (clearSearchOnStale) clearResults();
        return null;
      }
      return current;
    });
  }, [clearResults]);

  const refresh = useCallback(() => run('Atualizando materiais…', async signal => {
    clearResults();
    setDeleting('');
    const library = await getCollectionLibrary(base, signal);
    if (!signal.aborted) applyLibraryItems(library.items);
  }), [run, base, clearResults, applyLibraryItems]);

  const silentReloadLibrary = useCallback(async () => {
    try {
      const library = await getCollectionLibrary(base);
      applyLibraryItems(library.items, true);
    } catch (err) {
      failed(err);
    }
  }, [base, failed, applyLibraryItems]);

  useEffect(() => {
    void refresh();
    return () => {
      active.current?.abort();
      chunkAbort.current?.abort();
    };
  }, [refresh]);

  function send(form: HTMLFormElement) {
    void run('Enviando material…', async signal => {
      const file = new FormData(form).get('file') as File;
      const item = await request<Material>(base + '/materials', { ...upload(file), signal });
      if (signal.aborted) return;
      form.reset();
      clearResults();
      setDeleting('');
      // O mesmo conteúdo pode apontar para uma versão anterior.
      const library = await getCollectionLibrary(base, signal);
      if (signal.aborted) return;
      applyLibraryItems(library.items);
      if (!library.items.some(current => current.versionId === item.versionId)) {
        setNotice('Este conteúdo já existe em uma versão anterior. A versão atual foi mantida.');
      } else if (items.some(old => old.versionId === item.versionId)) {
        setNotice('Este conteúdo já está na coleção.');
      } else {
        setNotice('Arquivo recebido. Acompanhe o processamento em Materiais.');
      }
    });
  }

  function remove(id: string) {
    void run('Excluindo todas as versões…', async signal => {
      clearResults();
      if (viewer?.item.materialId === id) setViewer(null);
      await request(base + '/materials/' + id, { method: 'DELETE', signal });
      if (signal.aborted) return;
      setDeleting('');
      setItems(previous => previous.filter(m => m.materialId !== id));
      setNotice('Acesso bloqueado. A exclusão de todas as versões foi solicitada.');
    });
  }

  const executeSearch = useCallback((rawTerm: string) => {
    void run('Pesquisando…', async signal => {
      clearResults();
      const trimmed = rawTerm.trim();
      if (!trimmed) throw new ApiError(400, 'Digite um termo para pesquisar.');
      const response = await request<{ results: Hit[] }>(
        base + '/search',
        { ...post({ query: trimmed, mode: 'LEXICAL' }), signal },
      );
      if (!signal.aborted) {
        setSubmittedQuery(trimmed);
        setHits(response.results);
      }
    });
  }, [run, clearResults, base]);

  function openChunk(hit: Hit) {
    chunkAbort.current?.abort();
    const controller = new AbortController();
    chunkAbort.current = controller;
    setError('');
    setOpeningChunkId(hit.source.chunkId);
    getChunkContext(base, hit.source, 1, 1, controller.signal)
      .then(full => {
        if (!controller.signal.aborted) setContext(full);
      })
      .catch(err => {
        if (!controller.signal.aborted) failed(err);
      })
      .finally(() => {
        if (!controller.signal.aborted) setOpeningChunkId('');
      });
  }

  async function handleDownloadItem(item: LibraryItem) {
    setError('');
    setDownloadingId(item.versionId);
    try {
      await downloadVersionFile(base, item, item.name);
    } catch (err) {
      failed(err);
    } finally {
      setDownloadingId('');
    }
  }

  async function openViewerForHit(hit: Hit) {
    setError('');
    let exact = findExactReadyVersion(items, hit.source);
    if (!exact) {
      try {
        const library = await getCollectionLibrary(base);
        applyLibraryItems(library.items);
        exact = findExactReadyVersion(library.items, hit.source);
      } catch (err) {
        failed(err);
        return;
      }
    }
    if (!exact) {
      setError('A versão referenciada não está mais disponível.');
      return;
    }
    const initialPage = 'page' in hit.location ? hit.location.page : undefined;
    setViewer({
      item: exact,
      initialPage,
      highlightQuery: submittedQuery,
      highlightSnippet: hit.text,
    });
  }

  return (
    <section className="workspace">
      <p className="eyebrow">{writable ? 'Coleção privada' : 'Coleção pública'}</p>
      <h1>{collection.name}</h1>
      {!writable && <p>Somente leitura. Para enviar materiais, use uma coleção privada.</p>}

      <form
        className="row search"
        onSubmit={event => {
          event.preventDefault();
          executeSearch(query);
        }}
      >
        <label>
          Buscar na coleção
          <input
            name="query"
            type="search"
            required
            maxLength={500}
            placeholder="Digite uma palavra ou expressão"
            value={query}
            onChange={event => {
              setQuery(event.target.value);
              clearResults();
            }}
            disabled={!!busy}
          />
        </label>
        <button disabled={!!busy}>Pesquisar</button>
      </form>

      <div role="status">{(busy || notice) && <p>{busy || notice}</p>}</div>
      {error && (
        <p role="alert">
          {error}{' '}
          <button type="button" className="plain" onClick={refresh} disabled={!!busy}>
            Atualizar lista
          </button>
        </p>
      )}

      {viewer && (
        viewer.item.mediaType === 'application/pdf' ? (
          <PdfViewer
            base={base}
            item={viewer.item}
            initialPage={viewer.initialPage}
            query={submittedQuery}
            highlightQuery={viewer.highlightQuery}
            highlightSnippet={viewer.highlightSnippet}
            onClose={() => setViewer(null)}
            onExpire={expire}
            onUnavailable={failed}
          />
        ) : (
          <MarkdownViewer
            base={base}
            item={viewer.item}
            query={submittedQuery}
            onClose={() => setViewer(null)}
            onExpire={expire}
            onUnavailable={failed}
          />
        )
      )}

      {hits && (
        <section>
          <h2>Resultados da pesquisa</h2>
          {!hits.length && (
            <p role="status">Nenhum resultado. Tente outros termos ou confira se o material está pronto.</p>
          )}
          {hits.map(hit => {
            const material = items.find(m => m.materialId === hit.source.materialId);
            const expanded = context?.target.source.chunkId === hit.source.chunkId;
            const isOpening = openingChunkId === hit.source.chunkId;
            const result = expanded ? context.target : hit;
            const excerptText = expanded
              ? result.text
              : centerExcerpt(result.text, submittedQuery);
            const materialName = material?.name ?? 'Material';
            const versionText = material
              ? (material.versionId === result.source.versionId
                ? `Versão ${material.versionNumber}`
                : 'Versão referenciada')
              : null;
            const headerLabel = [materialName, versionText, locationLabel(result.location)]
              .filter(Boolean)
              .join(' · ');

            return (
              <article key={hit.source.chunkId} className="panel result">
                <p className="reference result-head">{headerLabel}</p>

                {expanded ? (
                  <div className="chunk-context">
                    {context.before.map(neighbor => (
                      <div key={neighbor.source.chunkId} className="context-neighbor">
                        <small>{locationLabel(neighbor.location)}</small>
                        <p className="excerpt muted-context">{neighbor.text}</p>
                      </div>
                    ))}
                    <div className="context-target">
                      <p className="excerpt">
                        <HighlightedText text={context.target.text} query={submittedQuery} />
                      </p>
                    </div>
                    {context.after.map(neighbor => (
                      <div key={neighbor.source.chunkId} className="context-neighbor">
                        <small>{locationLabel(neighbor.location)}</small>
                        <p className="excerpt muted-context">{neighbor.text}</p>
                      </div>
                    ))}
                  </div>
                ) : (
                  <p className="excerpt">
                    <HighlightedText text={excerptText} query={submittedQuery} />
                  </p>
                )}

                <div className="row result-actions">
                  <button
                    type="button"
                    className="plain"
                    aria-expanded={expanded}
                    disabled={isOpening}
                    onClick={() => (expanded ? setContext(undefined) : openChunk(hit))}
                  >
                    {isOpening ? 'Abrindo trecho…' : expanded ? 'Fechar trecho' : 'Abrir trecho'}
                  </button>
                  {material && (
                    <button
                      type="button"
                      className="secondary"
                      onClick={() => void openViewerForHit(result)}
                    >
                      {'page' in result.location
                        ? `Abrir na página ${result.location.page}`
                        : 'Abrir no material'}
                    </button>
                  )}
                </div>
              </article>
            );
          })}
        </section>
      )}

      {writable && (
        <form
          className="panel"
          onSubmit={e => {
            e.preventDefault();
            send(e.currentTarget);
          }}
        >
          <div className="row">
            <label>
              Arquivo
              <input type="file" name="file" required disabled={!!busy} accept=".pdf,.md,.markdown" />
            </label>
            <button disabled={!!busy}>Enviar material</button>
          </div>
          <small>PDF textual de até 50 páginas ou Markdown. Até 5 MiB por arquivo. Envie um por vez.</small>
          <small>Um arquivo com o mesmo nome e conteúdo diferente cria uma nova versão. A busca usa a versão atual.</small>
        </form>
      )}

      <div className="between">
        <h2>Materiais</h2>
        <button type="button" className="plain" disabled={!!busy} onClick={refresh}>
          Atualizar
        </button>
      </div>

      {!busy && !error && !items.length && <p>Nenhum material nesta coleção.</p>}

      {items.map(item => (
        <article key={item.versionId} className="panel document">
          <div>
            <strong>{item.name}</strong>
            <small>{versionLabel(item.versionNumber, item.createdAt)}</small>
            {item.status === 'READY' && (
              <small>{formatStats(item.stats, item.mediaType)}</small>
            )}
            <Progress base={base} item={item} failed={failed} onReady={silentReloadLibrary} />
            {item.topTerms.length > 0 && (
              <div className="terms-block">
                <small>Termos frequentes</small>
                <div className="terms-list">
                  {item.topTerms.map(term => (
                    <button
                      key={term}
                      type="button"
                      className="term-chip"
                      disabled={!!busy}
                      onClick={() => {
                        setQuery(term);
                        executeSearch(term);
                      }}
                    >
                      {term}
                    </button>
                  ))}
                </div>
              </div>
            )}
          </div>

          <div className="document-actions">
            {item.status === 'READY' && (
              <>
                <button
                  type="button"
                  className="secondary"
                  disabled={!!busy}
                  onClick={() => setViewer({ item })}
                >
                  Abrir material
                </button>
                <button
                  type="button"
                  className="plain"
                  disabled={downloadingId === item.versionId}
                  onClick={() => void handleDownloadItem(item)}
                >
                  {downloadingId === item.versionId ? 'Baixando…' : 'Baixar original'}
                </button>
              </>
            )}
            {writable && (deleting === item.materialId ? (
              <div>
                <p>Excluir o arquivo e todas as versões? Esta ação é permanente.</p>
                <button type="button" className="danger" disabled={!!busy} onClick={() => remove(item.materialId)}>
                  Confirmar exclusão
                </button>
                <button type="button" className="plain" disabled={!!busy} onClick={() => setDeleting('')}>
                  Cancelar
                </button>
              </div>
            ) : (
              <button
                type="button"
                className="plain danger"
                disabled={!!busy}
                onClick={() => setDeleting(item.materialId)}
              >
                Excluir
              </button>
            ))}
          </div>
        </article>
      ))}
    </section>
  );
}
