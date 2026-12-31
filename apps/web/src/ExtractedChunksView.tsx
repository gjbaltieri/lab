import { useEffect, useState } from 'react';
import {
  ApiError, errorText, listVersionChunks, locationLabel,
  type LibraryItem, type VersionChunkPage,
} from './api.ts';
import { HighlightedText } from './HighlightedText.tsx';

const PAGE_SIZE = 20;

export function ExtractedChunksView({
  base,
  item,
  query,
  onExpire,
}: {
  base: string;
  item: LibraryItem;
  query: string;
  onExpire: () => void;
}) {
  const [offset, setOffset] = useState(0);
  const [page, setPage] = useState<VersionChunkPage | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    setOffset(0);
  }, [item.materialId, item.versionId]);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError('');
    listVersionChunks(base, item, offset, PAGE_SIZE, controller.signal)
      .then(data => {
        if (!controller.signal.aborted) setPage(data);
      })
      .catch(err => {
        if (controller.signal.aborted) return;
        setPage(null);
        if (err instanceof ApiError && err.status === 401) {
          onExpire();
          return;
        }
        setError(errorText(err));
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [base, item, offset, onExpire]);

  if (loading && !page) return <p role="status">Carregando texto extraído…</p>;
  if (error) return <p role="alert">{error}</p>;
  if (!page || !page.items.length) return <p>Nenhum trecho extraído disponível para esta versão.</p>;

  const start = page.offset + 1;
  const end = page.offset + page.items.length;

  return (
    <div className="extracted-chunks">
      <div className="between viewer-pagination">
        <small>Mostrando {start}–{end} de {page.total} trechos</small>
        <div className="row">
          <button
            type="button"
            className="secondary"
            disabled={loading || offset === 0}
            onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
          >
            Anterior
          </button>
          <button
            type="button"
            className="secondary"
            disabled={loading || !page.hasMore}
            onClick={() => setOffset(offset + PAGE_SIZE)}
          >
            Próxima
          </button>
        </div>
      </div>
      {page.items.map(chunk => (
        <article key={chunk.source.chunkId} className="chunk-card">
          <p className="reference">{locationLabel(chunk.location)}</p>
          <p className="excerpt"><HighlightedText text={chunk.text} query={query} /></p>
        </article>
      ))}
    </div>
  );
}
