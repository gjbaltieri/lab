import { useCallback, useEffect, useRef, useState } from 'react';
import {
  ApiError, errorText, followVersion, locationLabel, post, request, upload, versionPath,
  type Collection, type Hit, type Material,
} from './api.ts';

const states = { PENDING: 'Na fila', PROCESSING: 'Processando', FAILED: 'Falha', READY: 'Pronto' };
const reasons = {
  INVALID_DOCUMENT: 'Arquivo inválido. Confira o formato e envie um arquivo corrigido.',
  NO_EXTRACTABLE_TEXT: 'Nenhum texto extraível. Envie um documento com texto selecionável.',
  PAGE_LIMIT_EXCEEDED: 'O PDF ultrapassa o limite de 50 páginas.',
  PROCESSING_FAILED: 'Não foi possível processar este arquivo. Verifique o documento.',
};

function Progress({ base, item, failed }: { base: string; item: Material; failed: (err: unknown) => void }) {
  const [current, setCurrent] = useState(item);
  useEffect(() => {
    setCurrent(item);
    const controller = new AbortController();
    void followVersion(base, item, controller.signal, setCurrent).catch(err => {
      if (!controller.signal.aborted) failed(err);
    });
    return () => controller.abort();
  }, [base, item, failed]);
  return <div role="status">
    <span className={'badge ' + current.status}>{states[current.status]}</span>
    {current.errorCode && <p>{reasons[current.errorCode]}</p>}
    {current.coverage === 'PARTIAL' &&
      <p>Cobertura parcial. Páginas sem texto extraível: {current.pagesWithoutText.join(', ')}.</p>}
  </div>;
}

export function Materials({ collection, expire }: { collection: Collection; expire: () => void }) {
  const base = '/knowledge/v1/collections/' + collection.collectionId;
  const writable = collection.visibility === 'PRIVATE';
  const [items, setItems] = useState<Material[]>([]);
  const [hits, setHits] = useState<Hit[]>();
  const [source, setSource] = useState<Hit>();
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [deleting, setDeleting] = useState('');
  const active = useRef<AbortController | null>(null);

  const clearResults = () => { setHits(undefined); setSource(undefined); };
  const failed = useCallback((err: unknown) => {
    if (err instanceof ApiError && err.status === 401) return expire();
    if (err instanceof ApiError && [403, 404, 503].includes(err.status)) {
      setItems([]);
      clearResults();
    }
    setError(errorText(err));
  }, [expire]);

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

  const refresh = useCallback(() => run('Atualizando materiais…', async signal => {
    clearResults();
    setDeleting('');
    const list = await request<Material[]>(base + '/materials', { signal });
    if (!signal.aborted) setItems(list);
  }), [run, base]);

  useEffect(() => {
    void refresh();
    return () => active.current?.abort();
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
      const list = await request<Material[]>(base + '/materials', { signal });
      if (signal.aborted) return;
      setItems(list);
      if (!list.some(current => current.versionId === item.versionId)) {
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
      await request(base + '/materials/' + id, { method: 'DELETE', signal });
      if (signal.aborted) return;
      setDeleting('');
      setItems(previous => previous.filter(m => m.materialId !== id));
      setNotice('Acesso bloqueado. A exclusão de todas as versões foi solicitada.');
    });
  }

  function search(form: HTMLFormElement) {
    void run('Pesquisando…', async signal => {
      clearResults();
      const query = String(new FormData(form).get('query')).trim();
      if (!query) throw new ApiError(400, 'Digite um termo para pesquisar.');
      const response = await request<{ results: Hit[] }>(base + '/search',
        { ...post({ query, mode: 'LEXICAL' }), signal });
      if (!signal.aborted) setHits(response.results);
    });
  }

  function open(hit: Hit) {
    void run('Abrindo trecho…', async signal => {
      setSource(undefined);
      const path = versionPath(hit.source) + '/chunks/' + hit.source.chunkId;
      const full = await request<Hit>(base + path, { signal });
      if (!signal.aborted) setSource(full);
    });
  }

  return <section className="workspace">
    <p className="eyebrow">{writable ? 'Coleção privada' : 'Coleção pública'}</p>
    <h1>{collection.name}</h1>
    {!writable && <p>Somente leitura. Para enviar materiais, use uma coleção privada.</p>}
    <form className="row search" onSubmit={event => { event.preventDefault(); search(event.currentTarget); }}>
      <label>Buscar na coleção
        <input name="query" type="search" required maxLength={500} placeholder="Digite uma palavra ou expressão"
          onChange={clearResults} disabled={!!busy} />
      </label>
      <button disabled={!!busy}>Pesquisar</button>
    </form>
    <div role="status">{(busy || notice) && <p>{busy || notice}</p>}</div>
    {error && <p role="alert">{error} <button className="plain" onClick={refresh} disabled={!!busy}>Atualizar lista</button></p>}
    {hits && <section>
      <h2>Resultados da pesquisa</h2>
      {!hits.length && <p role="status">Nenhum resultado. Tente outros termos ou confira se o material está pronto.</p>}
      {hits.map(hit => {
        const expanded = source?.source.chunkId === hit.source.chunkId;
        const result = expanded ? source : hit;
        return <article key={hit.source.chunkId} className="panel result">
          <strong>{items.find(m => m.materialId === hit.source.materialId)?.name ?? 'Material'}</strong>
          <p className="reference">{locationLabel(result.location)}</p>
          <p className="excerpt">{!expanded && result.text.length > 320 ? result.text.slice(0, 320) + '…' : result.text}</p>
          {expanded && <small>Versão {source.source.versionId}</small>}
          <button className="plain" aria-expanded={expanded} disabled={!!busy}
            onClick={() => expanded ? setSource(undefined) : open(hit)}>{expanded ? 'Fechar trecho' : 'Abrir trecho'}</button>
        </article>;
      })}
    </section>}
    {writable && <form className="panel" onSubmit={e => { e.preventDefault(); send(e.currentTarget); }}>
      <div className="row">
        <label>Arquivo<input type="file" name="file" required disabled={!!busy} accept=".pdf,.md,.markdown" /></label>
        <button disabled={!!busy}>Enviar material</button>
      </div>
      <small>PDF textual de até 50 páginas ou Markdown. Até 5 MiB por arquivo. Envie um por vez.</small>
      <small>Um arquivo com o mesmo nome e conteúdo diferente cria uma nova versão. A busca usa a versão atual.</small>
    </form>}
    <div className="between">
      <h2>Materiais</h2>
      <button className="plain" disabled={!!busy} onClick={refresh}>Atualizar</button>
    </div>
    {!busy && !error && !items.length && <p>Nenhum material nesta coleção.</p>}
    {items.map(item => <article key={item.versionId} className="panel document">
      <div>
        <strong>{item.name}</strong>
        <Progress base={base} item={item} failed={failed}/>
        <details><summary>Identificadores</summary>
          <small>Material: {item.materialId}</small>
          <small>Versão: {item.versionId}</small>
        </details>
      </div>
      {writable && (deleting === item.materialId ?
        <div>
          <p>Excluir o arquivo e todas as versões? Esta ação é permanente.</p>
          <button className="danger" disabled={!!busy} onClick={() => remove(item.materialId)}>Confirmar exclusão</button>
          <button className="plain" disabled={!!busy} onClick={() => setDeleting('')}>Cancelar</button>
        </div> :
        <button className="plain danger" disabled={!!busy} onClick={() => setDeleting(item.materialId)}>Excluir</button>)}
    </article>)}
  </section>;
}
