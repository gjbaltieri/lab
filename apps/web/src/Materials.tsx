import { useCallback, useEffect, useRef, useState } from 'react';
import { EllipsisVertical } from 'lucide-react';
import {
  ApiError, centerExcerpt, defaultDuplicateName, downloadVersionFile, duplicateMaterial,
  errorText, findExactReadyVersion, followVersion, formatStats, getChunkContext,
  getCollectionLibrary, handleOrgActionError, isVersionReadyInLibrary, listCollectionMetadata,
  locationLabel, moveMaterial, post, renameMaterial, request, splitMaterialName, upload,
  versionLabel,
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

type OrgModalState =
  | { type: 'rename'; item: LibraryItem }
  | { type: 'move'; item: LibraryItem }
  | { type: 'duplicate'; item: LibraryItem }
  | null;

export function Materials({
  collection,
  collections,
  onCreateCollection,
  expire,
}: {
  collection: Collection;
  collections: Collection[];
  onCreateCollection: (name: string) => Promise<Collection>;
  expire: () => void;
}) {
  const base = '/knowledge/v1/collections/' + collection.collectionId;
  const writable = collection.visibility === 'PRIVATE';
  const [items, setItems] = useState<LibraryItem[]>([]);
  const [metadataMap, setMetadataMap] = useState<Record<string, string>>({});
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
  const [openMenuId, setOpenMenuId] = useState('');
  const [orgModal, setOrgModal] = useState<OrgModalState>(null);
  const [modalNameInput, setModalNameInput] = useState('');
  const [modalExt, setModalExt] = useState('');
  const [targetCollectionId, setTargetCollectionId] = useState('');
  const [creatingCollection, setCreatingCollection] = useState(false);
  const [newCollectionName, setNewCollectionName] = useState('');
  const [modalBusy, setModalBusy] = useState(false);
  const [modalError, setModalError] = useState('');
  const active = useRef<AbortController | null>(null);
  const chunkAbort = useRef<AbortController | null>(null);
  const modalAbort = useRef<AbortController | null>(null);
  const menuWrapRef = useRef<HTMLDivElement | null>(null);
  const modalRef = useRef<HTMLDivElement | null>(null);
  const modalOpenerRef = useRef<HTMLElement | null>(null);
  const statusRef = useRef<HTMLDivElement | null>(null);
  const idempotencyKeyRef = useRef<{ signature: string; key: string } | null>(null);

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
      setMetadataMap({});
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

  const loadLibraryAndMetadata = useCallback(async (signal?: AbortSignal) => {
    const [library, metadata] = await Promise.all([
      getCollectionLibrary(base, signal),
      listCollectionMetadata(base, signal),
    ]);
    if (signal?.aborted) return null;
    setMetadataMap(Object.fromEntries(metadata.items.map(entry => [entry.materialId, entry.originalName])));
    return library.items;
  }, [base]);

  const refresh = useCallback(() => run('Atualizando materiais…', async signal => {
    clearResults();
    setDeleting('');
    const nextItems = await loadLibraryAndMetadata(signal);
    if (nextItems && !signal.aborted) applyLibraryItems(nextItems);
  }), [run, clearResults, loadLibraryAndMetadata, applyLibraryItems]);

  const silentReloadLibrary = useCallback(async () => {
    try {
      const nextItems = await loadLibraryAndMetadata();
      if (nextItems) applyLibraryItems(nextItems, true);
    } catch (err) {
      failed(err);
    }
  }, [loadLibraryAndMetadata, failed, applyLibraryItems]);

  useEffect(() => {
    void refresh();
    return () => {
      active.current?.abort();
      chunkAbort.current?.abort();
      modalAbort.current?.abort();
    };
  }, [refresh]);

  useEffect(() => {
    if (!openMenuId) return;
    const wrap = menuWrapRef.current;
    const items = Array.from(wrap?.querySelectorAll<HTMLButtonElement>('[role="menuitem"]:not(:disabled)') ?? []);
    items[0]?.focus();
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === 'Escape') {
        event.preventDefault();
        setOpenMenuId('');
        wrap?.querySelector<HTMLButtonElement>('.menu-trigger')?.focus();
        return;
      }
      if (event.key === 'Tab') {
        setOpenMenuId('');
        return;
      }
      if (items.length === 0) return;
      const currentIdx = items.indexOf(document.activeElement as HTMLButtonElement);
      if (event.key === 'ArrowDown') {
        event.preventDefault();
        items[(currentIdx + 1) % items.length]?.focus();
      } else if (event.key === 'ArrowUp') {
        event.preventDefault();
        items[(currentIdx - 1 + items.length) % items.length]?.focus();
      } else if (event.key === 'Home') {
        event.preventDefault();
        items[0]?.focus();
      } else if (event.key === 'End') {
        event.preventDefault();
        items[items.length - 1]?.focus();
      }
    }
    function onPointerDown(event: PointerEvent) {
      if (wrap && !wrap.contains(event.target as Node)) {
        setOpenMenuId('');
      }
    }
    document.addEventListener('keydown', onKeyDown);
    document.addEventListener('pointerdown', onPointerDown);
    return () => {
      document.removeEventListener('keydown', onKeyDown);
      document.removeEventListener('pointerdown', onPointerDown);
    };
  }, [openMenuId]);

  const closeOrgModal = useCallback(() => {
    modalAbort.current?.abort();
    idempotencyKeyRef.current = null;
    setOrgModal(null);
    setModalBusy(false);
    setModalError('');
    const opener = modalOpenerRef.current;
    modalOpenerRef.current = null;
    queueMicrotask(() => {
      if (opener && opener.isConnected) {
        opener.focus();
      } else {
        statusRef.current?.focus();
      }
    });
  }, []);

  useEffect(() => {
    if (!orgModal) return;
    const dialog = modalRef.current;
    if (dialog && !dialog.contains(document.activeElement)) {
      const firstFocusable = dialog.querySelector<HTMLElement>(
        'input:not(:disabled), select:not(:disabled), button:not(:disabled)'
      );
      firstFocusable?.focus();
    }
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === 'Escape' && !modalBusy) {
        closeOrgModal();
        return;
      }
      if (event.key === 'Tab' && dialog) {
        const focusables = Array.from(
          dialog.querySelectorAll<HTMLElement>(
            'input:not(:disabled), select:not(:disabled), button:not(:disabled), [tabindex]:not([tabindex="-1"])'
          )
        );
        if (focusables.length === 0) return;
        const first = focusables[0];
        const last = focusables[focusables.length - 1];
        if (event.shiftKey && document.activeElement === first) {
          event.preventDefault();
          last.focus();
        } else if (!event.shiftKey && document.activeElement === last) {
          event.preventDefault();
          first.focus();
        }
      }
    }
    document.addEventListener('keydown', onKeyDown);
    return () => document.removeEventListener('keydown', onKeyDown);
  }, [orgModal, modalBusy, closeOrgModal]);

  function send(form: HTMLFormElement) {
    void run('Enviando material…', async signal => {
      const file = new FormData(form).get('file') as File;
      const item = await request<Material>(base + '/materials', { ...upload(file), signal });
      if (signal.aborted) return;
      form.reset();
      clearResults();
      setDeleting('');
      // O mesmo conteúdo pode apontar para uma versão anterior.
      const nextItems = await loadLibraryAndMetadata(signal);
      if (!nextItems || signal.aborted) return;
      applyLibraryItems(nextItems);
      if (!nextItems.some(current => current.versionId === item.versionId)) {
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

  const targetCollections = collections.filter(
    c => c.visibility === 'PRIVATE' && c.collectionId !== collection.collectionId,
  );

  function getStableIdempotencyKey(signature: string): string {
    if (idempotencyKeyRef.current?.signature === signature) {
      return idempotencyKeyRef.current.key;
    }
    const key = typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
      ? crypto.randomUUID()
      : `${Date.now()}-${Math.random().toString(36).slice(2)}`;
    idempotencyKeyRef.current = { signature, key };
    return key;
  }

  const invalidateOrgPrivacy = useCallback((message: string) => {
    modalAbort.current?.abort();
    idempotencyKeyRef.current = null;
    setOrgModal(null);
    setModalBusy(false);
    setModalError('');
    setViewer(null);
    clearResults();
    setItems([]);
    setMetadataMap({});
    setError(message);
  }, [clearResults]);

  const revalidateSourceCollection = useCallback(async () => {
    const nextItems = await loadLibraryAndMetadata();
    if (nextItems) {
      setItems(nextItems);
    }
  }, [loadLibraryAndMetadata]);

  function openOrgModal(type: 'rename' | 'move' | 'duplicate', item: LibraryItem) {
    modalOpenerRef.current =
      menuWrapRef.current?.querySelector<HTMLElement>('.menu-trigger') ??
      (document.activeElement as HTMLElement | null);
    idempotencyKeyRef.current = null;
    setOpenMenuId('');
    setDeleting('');
    setModalError('');
    setCreatingCollection(false);
    setNewCollectionName('');
    if (type === 'rename') {
      const { baseName, extension } = splitMaterialName(item.name, item.mediaType);
      setModalNameInput(baseName);
      setModalExt(extension);
    } else if (type === 'move') {
      setModalExt('');
      setTargetCollectionId('');
      if (targetCollections.length === 0) setCreatingCollection(true);
    } else {
      const dupFull = defaultDuplicateName(item.name, item.mediaType);
      const { baseName, extension } = splitMaterialName(dupFull, item.mediaType);
      setModalNameInput(baseName);
      setModalExt(extension);
      setTargetCollectionId('');
      if (targetCollections.length === 0) setCreatingCollection(true);
    }
    setOrgModal({ type, item });
  }

  async function createInlineCollection(): Promise<Collection | null> {
    const trimmed = newCollectionName.trim();
    if (!trimmed) {
      setModalError('Informe o nome da nova coleção.');
      return null;
    }
    const created = await onCreateCollection(trimmed);
    setTargetCollectionId(created.collectionId);
    setCreatingCollection(false);
    setNewCollectionName('');
    return created;
  }

  async function handleCreateCollectionClick() {
    setModalError('');
    setModalBusy(true);
    try {
      await createInlineCollection();
    } catch (err) {
      await handleOrgActionError(err, {
        isTargetOperation: true,
        revalidateSource: revalidateSourceCollection,
        onExpire: () => {
          closeOrgModal();
          expire();
        },
        onInvalidateAll: invalidateOrgPrivacy,
        onModalRecoverableError: msg => setModalError(msg),
      });
    } finally {
      setModalBusy(false);
    }
  }

  async function handleOrgSubmit(event: React.FormEvent) {
    event.preventDefault();
    if (!orgModal) return;
    setModalError('');
    setNotice('');
    modalAbort.current?.abort();
    const controller = new AbortController();
    modalAbort.current = controller;
    setModalBusy(true);

    try {
      if (orgModal.type === 'rename') {
        const trimmedBase = modalNameInput.trim();
        if (!trimmedBase) {
          setModalError('Informe o novo nome do material.');
          return;
        }
        const fullName = trimmedBase + modalExt;
        const idempotencyKey = getStableIdempotencyKey(
          JSON.stringify({
            type: 'rename',
            materialId: orgModal.item.materialId,
            expectedVersionId: orgModal.item.versionId,
            expectedName: orgModal.item.name,
            name: fullName,
          }),
        );
        const updated = await renameMaterial(base, orgModal.item.materialId, fullName, {
          idempotencyKey,
          expectedVersionId: orgModal.item.versionId,
          expectedName: orgModal.item.name,
          signal: controller.signal,
        });
        if (controller.signal.aborted) return;
        setItems(prev => prev.map(m => (m.materialId === updated.materialId ? updated : m)));
        setViewer(curr => (curr && curr.item.materialId === updated.materialId ? { ...curr, item: updated } : curr));
        closeOrgModal();
        setNotice(`Material renomeado para "${updated.name}".`);
        return;
      }

      let resolvedTargetId = targetCollectionId;
      let resolvedTargetName = collections.find(c => c.collectionId === resolvedTargetId)?.name ?? '';

      if (creatingCollection) {
        if (!newCollectionName.trim()) {
          setModalError('Informe o nome da nova coleção ou cancele a criação.');
          return;
        }
        const created = await createInlineCollection();
        if (!created || controller.signal.aborted) return;
        resolvedTargetId = created.collectionId;
        resolvedTargetName = created.name;
      }

      if (!resolvedTargetId) {
        setModalError('Selecione ou crie uma coleção privada de destino.');
        return;
      }

      if (orgModal.type === 'move') {
        const idempotencyKey = getStableIdempotencyKey(
          JSON.stringify({
            type: 'move',
            materialId: orgModal.item.materialId,
            expectedVersionId: orgModal.item.versionId,
            expectedName: orgModal.item.name,
            targetCollectionId: resolvedTargetId,
          }),
        );
        await moveMaterial(base, orgModal.item.materialId, resolvedTargetId, {
          idempotencyKey,
          expectedVersionId: orgModal.item.versionId,
          expectedName: orgModal.item.name,
          signal: controller.signal,
        });
        if (controller.signal.aborted) return;
        setItems(prev => prev.filter(m => m.materialId !== orgModal.item.materialId));
        if (viewer?.item.materialId === orgModal.item.materialId) setViewer(null);
        clearResults();
        closeOrgModal();
        setNotice(`Material movido para "${resolvedTargetName || 'outra coleção'}".`);
        return;
      }

      const trimmedBase = modalNameInput.trim();
      const copyName = trimmedBase ? trimmedBase + modalExt : undefined;
      const idempotencyKey = getStableIdempotencyKey(
        JSON.stringify({
          type: 'duplicate',
          materialId: orgModal.item.materialId,
          expectedVersionId: orgModal.item.versionId,
          expectedName: orgModal.item.name,
          targetCollectionId: resolvedTargetId,
          name: copyName ?? '',
        }),
      );
      await duplicateMaterial(
        base,
        orgModal.item.materialId,
        resolvedTargetId,
        copyName,
        {
          idempotencyKey,
          expectedVersionId: orgModal.item.versionId,
          expectedName: orgModal.item.name,
          signal: controller.signal,
        },
      );
      if (controller.signal.aborted) return;
      closeOrgModal();
      setNotice(`Material duplicado para "${resolvedTargetName || 'coleção selecionada'}".`);
    } catch (err) {
      if (controller.signal.aborted) return;
      await handleOrgActionError(err, {
        isTargetOperation: orgModal.type === 'move' || orgModal.type === 'duplicate',
        revalidateSource: revalidateSourceCollection,
        onExpire: () => {
          closeOrgModal();
          expire();
        },
        onInvalidateAll: invalidateOrgPrivacy,
        onModalRecoverableError: msg => setModalError(msg),
      });
    } finally {
      if (!controller.signal.aborted) setModalBusy(false);
    }
  }

  async function openViewerForHit(hit: Hit) {
    setError('');
    let exact = findExactReadyVersion(items, hit.source);
    if (!exact) {
      try {
        const nextItems = await loadLibraryAndMetadata();
        if (nextItems) {
          applyLibraryItems(nextItems);
          exact = findExactReadyVersion(nextItems, hit.source);
        }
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

      <div role="status" ref={statusRef} tabIndex={-1}>{(busy || notice) && <p>{busy || notice}</p>}</div>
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

      {items.map(item => {
        const hasMenuActions = writable || item.status === 'READY';
        const menuOpen = openMenuId === item.materialId;
        const originalName = metadataMap[item.materialId];
        const isDeleting = writable && deleting === item.materialId;
        return (
          <article key={item.versionId} className={isDeleting ? 'panel document is-deleting' : 'panel document'}>
            <div>
              <strong>{item.name}</strong>
              {originalName && originalName !== item.name && (
                <small className="original-name">Arquivo original: {originalName}</small>
              )}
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
              {writable && deleting === item.materialId ? (
                <div className="delete-confirm">
                  <p>Excluir o arquivo e todas as versões? Esta ação é permanente.</p>
                  <div className="row">
                    <button type="button" className="danger" disabled={!!busy} onClick={() => remove(item.materialId)}>
                      Confirmar exclusão
                    </button>
                    <button type="button" className="plain" disabled={!!busy} onClick={() => setDeleting('')}>
                      Cancelar
                    </button>
                  </div>
                </div>
              ) : (
                hasMenuActions && (
                  <div className="menu-wrap" ref={menuOpen ? menuWrapRef : undefined}>
                    <button
                      type="button"
                      className="secondary menu-trigger"
                      aria-label={`Ações para ${item.name}`}
                      aria-haspopup="menu"
                      aria-expanded={menuOpen}
                      disabled={!!busy}
                      onClick={() => setOpenMenuId(curr => (curr === item.materialId ? '' : item.materialId))}
                    >
                      <EllipsisVertical size={18} aria-hidden="true" />
                    </button>
                    {menuOpen && (
                      <div className="menu-dropdown" role="menu" aria-label={`Ações para ${item.name}`}>
                        {writable && (
                          <>
                            <button
                              type="button"
                              role="menuitem"
                              className="menu-item"
                              onClick={() => openOrgModal('rename', item)}
                            >
                              Renomear
                            </button>
                            <button
                              type="button"
                              role="menuitem"
                              className="menu-item"
                              onClick={() => openOrgModal('move', item)}
                            >
                              Mover
                            </button>
                            {item.status === 'READY' && (
                              <button
                                type="button"
                                role="menuitem"
                                className="menu-item"
                                onClick={() => openOrgModal('duplicate', item)}
                              >
                                Duplicar
                              </button>
                            )}
                          </>
                        )}
                        {item.status === 'READY' && (
                          <>
                            <button
                              type="button"
                              role="menuitem"
                              className="menu-item"
                              onClick={() => {
                                setOpenMenuId('');
                                setViewer({ item });
                              }}
                            >
                              Abrir
                            </button>
                            <button
                              type="button"
                              role="menuitem"
                              className="menu-item"
                              disabled={downloadingId === item.versionId}
                              onClick={() => {
                                setOpenMenuId('');
                                void handleDownloadItem(item);
                              }}
                            >
                              {downloadingId === item.versionId ? 'Baixando…' : 'Baixar'}
                            </button>
                          </>
                        )}
                        {writable && (
                          <button
                            type="button"
                            role="menuitem"
                            className="menu-item danger-item"
                            onClick={() => {
                              setOpenMenuId('');
                              setDeleting(item.materialId);
                            }}
                          >
                            Excluir
                          </button>
                        )}
                      </div>
                    )}
                  </div>
                )
              )}
            </div>
          </article>
        );
      })}

      {orgModal && (
        <div
          className="modal-backdrop"
          onClick={event => {
            if (event.target === event.currentTarget && !modalBusy) closeOrgModal();
          }}
        >
          <div
            ref={modalRef}
            className="panel modal-dialog"
            role="dialog"
            aria-modal="true"
            aria-labelledby="org-modal-title"
          >
            <div className="between modal-head">
              <h2 id="org-modal-title">
                {orgModal.type === 'rename'
                  ? 'Renomear material'
                  : orgModal.type === 'move'
                    ? 'Mover material'
                    : 'Duplicar material'}
              </h2>
              <button
                type="button"
                className="plain"
                disabled={modalBusy}
                onClick={closeOrgModal}
              >
                Fechar
              </button>
            </div>

            <p className="modal-subtitle">{orgModal.item.name}</p>

            <form onSubmit={event => void handleOrgSubmit(event)}>
              {orgModal.type === 'rename' && (
                <label>
                  Novo nome
                  <div className="name-with-ext">
                    <input
                      type="text"
                      required
                      maxLength={Math.max(1, 255 - modalExt.length)}
                      autoFocus
                      disabled={modalBusy}
                      value={modalNameInput}
                      onChange={event => setModalNameInput(event.target.value)}
                    />
                    {modalExt && (
                      <span className="name-ext" aria-label="Extensão fixa">
                        {modalExt}
                      </span>
                    )}
                  </div>
                </label>
              )}

              {(orgModal.type === 'move' || orgModal.type === 'duplicate') && (
                <>
                  <p className="modal-note">
                    {orgModal.type === 'move'
                      ? 'Todas as versões deste material serão movidas para a coleção escolhida, sem consumo adicional de cota.'
                      : 'Apenas a versão atual pronta será copiada como Versão 1 independente em outra coleção, consumindo +1 material ativo e +1 versão na sua conta (o conteúdo processado é compartilhado).'}
                  </p>

                  {targetCollections.length > 0 ? (
                    <label>
                      Coleção de destino
                      <select
                        disabled={modalBusy}
                        autoFocus={orgModal.type === 'move'}
                        value={targetCollectionId}
                        onChange={event => setTargetCollectionId(event.target.value)}
                      >
                        <option value="">Selecione uma coleção...</option>
                        {targetCollections.map(c => (
                          <option key={c.collectionId} value={c.collectionId}>
                            {c.name}
                          </option>
                        ))}
                      </select>
                    </label>
                  ) : (
                    <p className="muted-context">
                      Nenhuma outra coleção privada disponível. Crie uma nova coleção abaixo.
                    </p>
                  )}

                  <div className="inline-create-wrap">
                    <button
                      type="button"
                      className="plain"
                      disabled={modalBusy}
                      onClick={() => {
                        setCreatingCollection(curr => {
                          if (curr) setNewCollectionName('');
                          return !curr;
                        });
                        setModalError('');
                      }}
                    >
                      {creatingCollection ? 'Cancelar nova coleção' : '+ Criar nova coleção'}
                    </button>

                    {creatingCollection && (
                      <div className="inline-create-box">
                        <label>
                          Nome da nova coleção
                          <input
                            type="text"
                            maxLength={120}
                            placeholder="Ex.: Revisão ENEM"
                            disabled={modalBusy}
                            value={newCollectionName}
                            onChange={event => setNewCollectionName(event.target.value)}
                          />
                        </label>
                        <button
                          type="button"
                          className="secondary"
                          disabled={modalBusy || !newCollectionName.trim()}
                          onClick={() => void handleCreateCollectionClick()}
                        >
                          Criar e selecionar
                        </button>
                      </div>
                    )}
                  </div>

                  {orgModal.type === 'duplicate' && (
                    <label>
                      Nome da cópia
                      <div className="name-with-ext">
                        <input
                          type="text"
                          maxLength={Math.max(1, 255 - modalExt.length)}
                          autoFocus
                          disabled={modalBusy}
                          value={modalNameInput}
                          onChange={event => setModalNameInput(event.target.value)}
                        />
                        {modalExt && (
                          <span className="name-ext" aria-label="Extensão fixa">
                            {modalExt}
                          </span>
                        )}
                      </div>
                    </label>
                  )}
                </>
              )}

              {modalError && <p role="alert">{modalError}</p>}

              <div className="row modal-actions">
                <button type="button" className="plain" disabled={modalBusy} onClick={closeOrgModal}>
                  Cancelar
                </button>
                <button
                  type="submit"
                  disabled={
                    modalBusy ||
                    (orgModal.type === 'rename' && !modalNameInput.trim()) ||
                    ((orgModal.type === 'move' || orgModal.type === 'duplicate') &&
                      !targetCollectionId &&
                      (!creatingCollection || !newCollectionName.trim()))
                  }
                >
                  {modalBusy
                    ? 'Salvando…'
                    : orgModal.type === 'rename'
                      ? 'Salvar nome'
                      : orgModal.type === 'move'
                        ? 'Mover'
                        : 'Duplicar'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </section>
  );
}
