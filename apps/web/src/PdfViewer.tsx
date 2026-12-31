import { useCallback, useEffect, useRef, useState } from 'react';
import type { PDFDocumentLoadingTask, PDFDocumentProxy, RenderTask, TextLayer } from 'pdfjs-dist';
import {
  ApiError, computeNextZoomScale, computeSpanHighlightSegments, downloadVersionFile,
  errorText, fetchVersionFileBlob, formatStats, handleViewerDownloadError, versionLabel,
  type LibraryItem,
} from './api.ts';
import { ExtractedChunksView } from './ExtractedChunksView.tsx';

type ViewerMode = 'original' | 'text';

function applyTextLayerHighlights(container: HTMLElement, query: string, snippet?: string) {
  if (!query.trim()) return;
  const spans = Array.from(container.querySelectorAll('span'));
  if (!spans.length) return;
  const segsPerSpan = computeSpanHighlightSegments(
    spans.map(s => s.textContent ?? ''),
    query,
    snippet,
  );
  for (let i = 0; i < spans.length; i++) {
    const segs = segsPerSpan[i];
    if (!segs || !segs.some(s => s.match)) continue;
    const span = spans[i];
    span.textContent = '';
    for (const seg of segs) {
      if (seg.match) {
        const mark = document.createElement('mark');
        mark.className = 'pdf-match';
        if (seg.isTarget) mark.dataset.targetMatch = 'true';
        mark.textContent = seg.text;
        span.appendChild(mark);
      } else {
        span.appendChild(document.createTextNode(seg.text));
      }
    }
  }
}

export function PdfViewer({
  base,
  item,
  initialPage,
  query,
  highlightQuery,
  highlightSnippet,
  onClose,
  onExpire,
  onUnavailable,
}: {
  base: string;
  item: LibraryItem;
  initialPage?: number;
  query: string;
  highlightQuery?: string;
  highlightSnippet?: string;
  onClose: () => void;
  onExpire: () => void;
  onUnavailable: (err: ApiError) => void;
}) {
  const [mode, setMode] = useState<ViewerMode>('original');
  const [pdfDoc, setPdfDoc] = useState<PDFDocumentProxy | null>(null);
  const [numPages, setNumPages] = useState(0);
  const [currentPage, setCurrentPage] = useState(initialPage ?? 1);
  const [pageInput, setPageInput] = useState(String(initialPage ?? 1));
  const [zoom, setZoom] = useState(1);
  const [fitWidth, setFitWidth] = useState(true);
  const [effectiveScale, setEffectiveScale] = useState(1);
  const [containerWidth, setContainerWidth] = useState(0);
  const [loading, setLoading] = useState(true);
  const [downloading, setDownloading] = useState(false);
  const [error, setError] = useState('');
  const [isFullscreen, setIsFullscreen] = useState(false);

  const rootRef = useRef<HTMLElement | null>(null);
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const pageRefs = useRef<Map<number, HTMLDivElement>>(new Map());
  const canvasRefs = useRef<Map<number, HTMLCanvasElement>>(new Map());
  const textLayerRefs = useRef<Map<number, HTMLDivElement>>(new Map());
  const renderTasks = useRef<Map<number, RenderTask>>(new Map());
  const textLayerTasks = useRef<Map<number, TextLayer>>(new Map());
  const pdfjsRef = useRef<typeof import('pdfjs-dist') | null>(null);
  const jumpedInitialRef = useRef(false);
  const pendingScrollRestoreRef = useRef<{ page: number; ratio: number } | null>(null);

  useEffect(() => {
    const handleFullscreenChange = () => {
      setIsFullscreen(document.fullscreenElement === rootRef.current);
    };
    document.addEventListener('fullscreenchange', handleFullscreenChange);
    return () => document.removeEventListener('fullscreenchange', handleFullscreenChange);
  }, []);

  useEffect(() => {
    const el = scrollRef.current;
    if (!el) return;
    const updateWidth = () => setContainerWidth(el.clientWidth);
    updateWidth();
    if (typeof ResizeObserver === 'undefined') return;
    const observer = new ResizeObserver(updateWidth);
    observer.observe(el);
    return () => observer.disconnect();
  }, [mode, pdfDoc]);

  useEffect(() => {
    if (mode !== 'original') return;
    let active = true;
    let loadingTask: PDFDocumentLoadingTask | null = null;
    const controller = new AbortController();

    setLoading(true);
    setError('');
    setPdfDoc(null);
    setNumPages(0);
    jumpedInitialRef.current = false;

    async function loadPdf() {
      try {
        const [pdfjs, workerMod, blob] = await Promise.all([
          import('pdfjs-dist'),
          import('pdfjs-dist/build/pdf.worker.min.mjs?url'),
          fetchVersionFileBlob(base, item, 'inline', controller.signal),
        ]);
        if (!active || controller.signal.aborted) return;

        pdfjsRef.current = pdfjs;
        pdfjs.GlobalWorkerOptions.workerSrc = workerMod.default;
        const buffer = await blob.arrayBuffer();
        if (!active || controller.signal.aborted) return;

        loadingTask = pdfjs.getDocument({ data: buffer });
        const doc = await loadingTask.promise;
        if (!active || controller.signal.aborted) {
          await loadingTask.destroy();
          return;
        }
        setPdfDoc(doc);
        setNumPages(doc.numPages);
        const startPage = initialPage && initialPage >= 1 && initialPage <= doc.numPages ? initialPage : 1;
        setCurrentPage(startPage);
        setPageInput(String(startPage));
      } catch (err) {
        if (!active || controller.signal.aborted) return;
        setPdfDoc(null);
        setNumPages(0);
        if (err instanceof ApiError && err.status === 401) {
          onExpire();
          return;
        }
        setError(errorText(err));
      } finally {
        if (active && !controller.signal.aborted) setLoading(false);
      }
    }

    void loadPdf();

    return () => {
      active = false;
      controller.abort();
      for (const task of renderTasks.current.values()) {
        task.cancel();
      }
      renderTasks.current.clear();
      for (const tl of textLayerTasks.current.values()) {
        tl.cancel();
      }
      textLayerTasks.current.clear();
      if (loadingTask) {
        void loadingTask.destroy();
      }
    };
  }, [base, item.materialId, item.versionId, mode, onExpire]);

  const scrollToPage = useCallback((pageNum: number, behavior: ScrollBehavior = 'smooth') => {
    const clamped = Math.max(1, Math.min(numPages || 1, pageNum));
    setCurrentPage(clamped);
    setPageInput(String(clamped));
    const target = pageRefs.current.get(clamped);
    if (target) {
      target.scrollIntoView({ behavior, block: 'start' });
    }
  }, [numPages]);

  const scrollToOccurrenceOrPage = useCallback((pageNum: number, behavior: ScrollBehavior = 'smooth') => {
    const clamped = Math.max(1, Math.min(numPages || 1, pageNum));
    setCurrentPage(clamped);
    setPageInput(String(clamped));
    const pageEl = pageRefs.current.get(clamped);
    const hasSnippet = Boolean(highlightSnippet?.trim());
    const targetMatch = hasSnippet
      ? pageEl?.querySelector('mark[data-target-match="true"]')
      : (pageEl?.querySelector('mark[data-target-match="true"]') ?? pageEl?.querySelector('mark.pdf-match'));
    if (targetMatch) {
      targetMatch.scrollIntoView({ block: 'center', behavior });
    } else if (pageEl) {
      pageEl.scrollIntoView({ block: 'start', behavior });
    }
  }, [numPages, highlightSnippet]);

  const captureScrollAnchor = useCallback(() => {
    const scrollEl = scrollRef.current;
    const pageEl = pageRefs.current.get(currentPage);
    if (!scrollEl || !pageEl || pageEl.offsetHeight <= 0) return;
    const pageTopInScroll = pageEl.getBoundingClientRect().top - scrollEl.getBoundingClientRect().top + scrollEl.scrollTop;
    const viewCenter = scrollEl.scrollTop + scrollEl.clientHeight / 2;
    const ratio = (viewCenter - pageTopInScroll) / pageEl.offsetHeight;
    pendingScrollRestoreRef.current = { page: currentPage, ratio };
  }, [currentPage]);

  useEffect(() => {
    if (!pdfDoc || mode !== 'original') return;
    let cancelled = false;
    const activeHighlight = highlightQuery ?? '';
    const activeSnippet = highlightSnippet;

    async function renderAllPages() {
      const pdfjs = pdfjsRef.current ?? await import('pdfjs-dist');
      pdfjsRef.current = pdfjs;
      const dpr = window.devicePixelRatio || 1;
      let latestEffectiveScale = zoom;
      for (let pageNum = 1; pageNum <= pdfDoc!.numPages; pageNum++) {
        if (cancelled) return;
        const canvas = canvasRefs.current.get(pageNum);
        const textLayerDiv = textLayerRefs.current.get(pageNum);
        if (!canvas) continue;

        const existingTask = renderTasks.current.get(pageNum);
        if (existingTask) {
          existingTask.cancel();
          renderTasks.current.delete(pageNum);
        }
        const existingTextLayer = textLayerTasks.current.get(pageNum);
        if (existingTextLayer) {
          existingTextLayer.cancel();
          textLayerTasks.current.delete(pageNum);
        }

        const page = await pdfDoc!.getPage(pageNum);
        if (cancelled) return;

        const baseViewport = page.getViewport({ scale: 1 });
        const availableWidth = Math.max(240, (containerWidth || 720) - 32);
        const scale = fitWidth ? availableWidth / baseViewport.width : zoom;
        if (pageNum === currentPage || pageNum === 1) {
          latestEffectiveScale = scale;
        }
        const viewport = page.getViewport({ scale });

        canvas.width = Math.max(1, Math.floor(viewport.width * dpr));
        canvas.height = Math.max(1, Math.floor(viewport.height * dpr));
        canvas.style.width = `${viewport.width}px`;
        canvas.style.height = `${viewport.height}px`;

        const ctx = canvas.getContext('2d');
        if (!ctx) continue;
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

        const task = page.render({ canvasContext: ctx, viewport, canvas });
        renderTasks.current.set(pageNum, task);
        try {
          await task.promise;
        } catch (err) {
          const isCancelled = err instanceof Error && err.name === 'RenderingCancelledException';
          if (!isCancelled && !cancelled) throw err;
        } finally {
          if (renderTasks.current.get(pageNum) === task) {
            renderTasks.current.delete(pageNum);
          }
        }

        if (cancelled || !textLayerDiv) continue;
        textLayerDiv.innerHTML = '';
        textLayerDiv.style.width = `${viewport.width}px`;
        textLayerDiv.style.height = `${viewport.height}px`;
        textLayerDiv.style.setProperty('--scale-factor', String(viewport.scale));
        textLayerDiv.style.setProperty('--total-scale-factor', String(viewport.scale));

        const textLayer = new pdfjs.TextLayer({
          textContentSource: page.streamTextContent(),
          container: textLayerDiv,
          viewport,
        });
        textLayerTasks.current.set(pageNum, textLayer);
        try {
          await textLayer.render();
          if (!cancelled && activeHighlight) {
            applyTextLayerHighlights(textLayerDiv, activeHighlight, activeSnippet);
          }
        } catch (err) {
          const isCancelled = err instanceof Error && err.name === 'AbortException';
          if (!isCancelled && !cancelled) {
            // Ignora falha pontual na camada de texto para não bloquear a visualização do canvas.
          }
        } finally {
          if (textLayerTasks.current.get(pageNum) === textLayer) {
            textLayerTasks.current.delete(pageNum);
          }
        }
      }
      if (!cancelled) {
        setEffectiveScale(Number(latestEffectiveScale.toFixed(2)));
      }
    }

    void renderAllPages().then(() => {
      if (cancelled) return;
      const restore = pendingScrollRestoreRef.current;
      if (restore) {
        pendingScrollRestoreRef.current = null;
        const scrollEl = scrollRef.current;
        const pageEl = pageRefs.current.get(restore.page);
        if (scrollEl && pageEl) {
          const pageTopInScroll = pageEl.getBoundingClientRect().top - scrollEl.getBoundingClientRect().top + scrollEl.scrollTop;
          const targetCenter = pageTopInScroll + restore.ratio * pageEl.offsetHeight;
          scrollEl.scrollTop = Math.max(0, targetCenter - scrollEl.clientHeight / 2);
          setCurrentPage(restore.page);
          setPageInput(String(restore.page));
        }
      } else if (!jumpedInitialRef.current && initialPage && initialPage >= 1 && initialPage <= pdfDoc.numPages) {
        jumpedInitialRef.current = true;
        scrollToOccurrenceOrPage(initialPage, 'smooth');
      }
    }).catch(err => {
      if (!cancelled) setError(errorText(err));
    });

    return () => {
      cancelled = true;
      for (const task of renderTasks.current.values()) {
        task.cancel();
      }
      renderTasks.current.clear();
      for (const tl of textLayerTasks.current.values()) {
        tl.cancel();
      }
      textLayerTasks.current.clear();
    };
  }, [pdfDoc, mode, zoom, fitWidth, containerWidth, initialPage, highlightQuery, highlightSnippet, scrollToOccurrenceOrPage]);

  useEffect(() => {
    if (!pdfDoc || !initialPage || mode !== 'original') return;
    if (jumpedInitialRef.current && initialPage >= 1 && initialPage <= pdfDoc.numPages) {
      scrollToOccurrenceOrPage(initialPage, 'smooth');
    }
  }, [initialPage, highlightQuery, highlightSnippet, pdfDoc, mode, scrollToOccurrenceOrPage]);

  useEffect(() => {
    const root = scrollRef.current;
    if (!root || !pdfDoc || mode !== 'original' || typeof IntersectionObserver === 'undefined') return;

    const ratios = new Map<number, number>();
    const observer = new IntersectionObserver(
      entries => {
        for (const entry of entries) {
          const pageAttr = (entry.target as HTMLElement).dataset.page;
          if (!pageAttr) continue;
          ratios.set(Number(pageAttr), entry.intersectionRatio);
        }
        let bestPage = 0;
        let bestRatio = 0;
        for (const [pageNum, ratio] of ratios.entries()) {
          if (ratio > bestRatio) {
            bestRatio = ratio;
            bestPage = pageNum;
          }
        }
        if (bestPage > 0) {
          setCurrentPage(bestPage);
          setPageInput(String(bestPage));
        }
      },
      { root, threshold: [0.15, 0.4, 0.7] },
    );

    for (const el of pageRefs.current.values()) {
      observer.observe(el);
    }
    return () => observer.disconnect();
  }, [pdfDoc, mode]);

  async function handleDownload() {
    setDownloading(true);
    setError('');
    try {
      await downloadVersionFile(base, item, item.name);
    } catch (err) {
      handleViewerDownloadError(err, {
        onExpire,
        onUnavailable,
        clearLocal: () => {
          setPdfDoc(null);
          setNumPages(0);
        },
        setError,
      });
    } finally {
      setDownloading(false);
    }
  }

  async function toggleFullscreen() {
    const el = rootRef.current;
    if (!el) return;
    try {
      if (document.fullscreenElement === el) {
        await document.exitFullscreen();
      } else {
        await el.requestFullscreen();
      }
    } catch {
      // Ignora rejeição caso o navegador bloqueie tela cheia.
    }
  }

  function applyPageInput(value: string) {
    setPageInput(value);
    const parsed = Number.parseInt(value, 10);
    if (!Number.isNaN(parsed) && parsed >= 1 && parsed <= numPages) {
      scrollToPage(parsed, 'smooth');
    }
  }

  return (
    <section ref={rootRef} className="panel viewer-panel" aria-label={`Leitor de PDF: ${item.name}`}>
      <div className="between viewer-header">
        <div>
          <p className="eyebrow">Documento PDF</p>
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

      {mode === 'original' && (
        <div className="viewer-toolbar" role="toolbar" aria-label="Controles do leitor de PDF">
          <div className="row">
            <button
              type="button"
              className="secondary"
              disabled={!numPages || currentPage <= 1}
              onClick={() => scrollToPage(currentPage - 1)}
            >
              Anterior
            </button>
            <label className="page-jump">
              Página
              <input
                type="number"
                min={1}
                max={Math.max(1, numPages)}
                value={pageInput}
                disabled={!numPages}
                onChange={e => applyPageInput(e.target.value)}
                aria-label="Número da página"
              />
              <span>de {numPages || '—'}</span>
            </label>
            <button
              type="button"
              className="secondary"
              disabled={!numPages || currentPage >= numPages}
              onClick={() => scrollToPage(currentPage + 1)}
            >
              Próxima
            </button>
          </div>
          <div className="row">
            <button
              type="button"
              className="secondary"
              aria-label="Diminuir zoom"
              disabled={!numPages}
              onClick={() => {
                captureScrollAnchor();
                const next = computeNextZoomScale(fitWidth ? effectiveScale : zoom, 'out');
                setFitWidth(false);
                setZoom(next);
              }}
            >
              -
            </button>
            <button
              type="button"
              className="secondary"
              disabled={!numPages}
              onClick={() => {
                captureScrollAnchor();
                setFitWidth(false);
                setZoom(1);
              }}
            >
              100%
            </button>
            <button
              type="button"
              className="secondary"
              aria-label="Aumentar zoom"
              disabled={!numPages}
              onClick={() => {
                captureScrollAnchor();
                const next = computeNextZoomScale(fitWidth ? effectiveScale : zoom, 'in');
                setFitWidth(false);
                setZoom(next);
              }}
            >
              +
            </button>
            <button
              type="button"
              className={fitWidth ? '' : 'secondary'}
              aria-pressed={fitWidth}
              disabled={!numPages}
              onClick={() => {
                captureScrollAnchor();
                setFitWidth(true);
              }}
            >
              Ajustar à largura
            </button>
            <button type="button" className="secondary" onClick={() => void toggleFullscreen()}>
              {isFullscreen ? 'Sair da tela cheia' : 'Tela cheia'}
            </button>
          </div>
        </div>
      )}

      {error && <p role="alert">{error}</p>}
      {mode === 'original' ? (
        <div ref={scrollRef} className="pdf-pages" aria-label="Páginas do PDF">
          {loading && <p role="status">Carregando PDF original…</p>}
          {pdfDoc && Array.from({ length: numPages }, (_, index) => {
            const pageNum = index + 1;
            return (
              <div
                key={pageNum}
                data-page={pageNum}
                ref={el => {
                  if (el) pageRefs.current.set(pageNum, el);
                  else pageRefs.current.delete(pageNum);
                }}
                className="pdf-page-frame"
              >
                <span className="pdf-page-label">Página {pageNum}</span>
                <div className="pdf-canvas-wrap">
                  <canvas
                    ref={el => {
                      if (el) canvasRefs.current.set(pageNum, el);
                      else canvasRefs.current.delete(pageNum);
                    }}
                  />
                  <div
                    className="pdf-text-layer"
                    ref={el => {
                      if (el) textLayerRefs.current.set(pageNum, el);
                      else textLayerRefs.current.delete(pageNum);
                    }}
                  />
                </div>
              </div>
            );
          })}
        </div>
      ) : (
        <ExtractedChunksView base={base} item={item} query={query} onExpire={onExpire} />
      )}
    </section>
  );
}
