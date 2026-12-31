import { useEffect, useState } from 'react';
import ReactMarkdown from 'react-markdown';
import {
  ApiError, downloadVersionFile, errorText, fetchVersionFileBlob, formatStats,
  handleViewerDownloadError, safeMarkdownUrl, versionLabel,
  type LibraryItem,
} from './api.ts';
import { ExtractedChunksView } from './ExtractedChunksView.tsx';

type ViewerMode = 'original' | 'text';

export function MarkdownViewer({
  base,
  item,
  query,
  onClose,
  onExpire,
  onUnavailable,
}: {
  base: string;
  item: LibraryItem;
  query: string;
  onClose: () => void;
  onExpire: () => void;
  onUnavailable: (err: ApiError) => void;
}) {
  const [mode, setMode] = useState<ViewerMode>('original');
  const [content, setContent] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [downloading, setDownloading] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    if (mode !== 'original') return;
    const controller = new AbortController();
    setLoading(true);
    setError('');
    setContent(null);

    fetchVersionFileBlob(base, item, 'inline', controller.signal)
      .then(blob => blob.text())
      .then(text => {
        if (!controller.signal.aborted) setContent(text);
      })
      .catch(err => {
        if (controller.signal.aborted) return;
        setContent(null);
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
  }, [base, item.materialId, item.versionId, mode, onExpire]);

  async function handleDownload() {
    setDownloading(true);
    setError('');
    try {
      await downloadVersionFile(base, item, item.name);
    } catch (err) {
      handleViewerDownloadError(err, {
        onExpire,
        onUnavailable,
        clearLocal: () => setContent(null),
        setError,
      });
    } finally {
      setDownloading(false);
    }
  }

  return (
    <section className="panel viewer-panel" aria-label={`Leitor de Markdown: ${item.name}`}>
      <div className="between viewer-header">
        <div>
          <p className="eyebrow">Documento Markdown</p>
          <h2>{item.name}</h2>
          <small>{versionLabel(item.versionNumber, item.createdAt)} · {formatStats(item.stats, item.mediaType)}</small>
        </div>
        <div className="row viewer-actions">
          <button
            type="button"
            className={mode === 'original' ? '' : 'secondary'}
            aria-pressed={mode === 'original'}
            onClick={() => setMode('original')}
          >
            Original
          </button>
          <button
            type="button"
            className={mode === 'text' ? '' : 'secondary'}
            aria-pressed={mode === 'text'}
            onClick={() => setMode('text')}
          >
            Texto extraído
          </button>
          <button
            type="button"
            className="secondary"
            disabled={downloading}
            onClick={() => void handleDownload()}
          >
            {downloading ? 'Baixando…' : 'Baixar original'}
          </button>
          <button type="button" className="plain" onClick={onClose}>Fechar leitor</button>
        </div>
      </div>

      {error && <p role="alert">{error}</p>}
      {mode === 'original' ? (
        loading ? <p role="status">Carregando Markdown…</p> : content !== null ? (
          <div className="markdown-body">
            <ReactMarkdown
              urlTransform={url => safeMarkdownUrl(url)}
              components={{
                img: ({ alt }) => (
                  <span className="md-img-placeholder">
                    [Imagem não carregada automaticamente: {alt || 'sem descrição'}]
                  </span>
                ),
                a: ({ href, children, ...props }) => {
                  const safe = href ? safeMarkdownUrl(href) : '';
                  if (!safe) return <span>{children}</span>;
                  return (
                    <a {...props} href={safe} target="_blank" rel="noopener noreferrer">
                      {children}
                    </a>
                  );
                },
              }}
            >
              {content}
            </ReactMarkdown>
          </div>
        ) : null
      ) : (
        <ExtractedChunksView base={base} item={item} query={query} onExpire={onExpire} />
      )}
    </section>
  );
}
