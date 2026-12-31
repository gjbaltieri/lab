import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError, errorText, post, request, type Session, type Collection } from './api.ts';
import { Materials } from './Materials';
import './style.css';

const sessionUrl = '/study/v1/session';
const collectionsUrl = '/study/v1/collections';

function Access({ enter, notice }: { enter: (s: Session) => void; notice: string }) {
  const [register, setRegister] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(notice);

  async function signIn(form?: HTMLFormElement) {
    setBusy(true);
    setError('');
    try {
      if (form) {
        const path = register ? 'register' : 'login';
        enter(await request<Session>('/study/v1/auth/' + path, post(Object.fromEntries(new FormData(form)))));
      } else {
        enter(await request<Session>('/study/v1/demo-sessions', { method: 'POST' }));
      }
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return <main className="access">
    <section>
      <p className="eyebrow">Biblioteca de estudos</p>
      <h1>De volta à <em>fonte.</em></h1>
      <p className="intro">Organize seus materiais em coleções e encontre o trecho certo, com a página do PDF ou a seção do Markdown.</p>
      <svg className="books" aria-hidden="true" viewBox="0 0 430 160" fill="none" stroke="#173e36" strokeWidth="3" strokeLinejoin="round">
        <path d="M36 148H409" />
        <rect x="58" y="39" width="37" height="108" rx="5" fill="#ffc569"/>
        <path d="M60 49H94M60 56H94M77 123V89"/>
        <rect x="95" y="16" width="48" height="131" rx="5" fill="#307060"/>
        <circle cx="119" cy="45" r="11" stroke="#fffbee"/><path d="M106 129H132M106 122H132" stroke="#fffbee"/>
        <g transform="rotate(-18 184 148)">
          <rect x="184" y="37" width="29" height="111" rx="4" fill="#fa9279"/>
          <path d="M184 48H213M184 137H213M198 62V98"/>
        </g>
        <path d="M352 116H241a15 15 0 000 31h111Z" fill="#fffcf4"/>
        <path d="M353 113H241a18 18 0 000 35h112" strokeWidth="6"/>
        <path d="M243 127H341M249 136H338" stroke="#98ab96"/>
        <circle cx="286" cy="72" r="40" fill="#fefcf2" strokeWidth="8"/>
        <path d="M317 46L361 11" strokeLinecap="round" strokeWidth="12"/>
        <path d="M263 73h46" stroke="#ffc569" strokeWidth="12"/>
        <path d="M263 59h38M263 72h44M263 85h30"/>
      </svg>
    </section>
    <section className="panel login">
      <h2>{register ? 'Crie sua conta' : 'Acesse sua biblioteca'}</h2>
      <form onSubmit={event => { event.preventDefault(); void signIn(event.currentTarget); }}>
        <label>E-mail<input required name="email" type="email" autoComplete="email" /></label>
        <label>Senha<input required name="password" type="password" minLength={8}
          autoComplete={register ? 'new-password' : 'current-password'} placeholder="Pelo menos 8 caracteres" /></label>
        <button disabled={busy}>{register ? 'Cadastrar' : 'Entrar'}</button>
      </form>
      {error && <p role="alert">{error}</p>}
      <button disabled={busy} className="plain" onClick={() => { setRegister(!register); setError(''); }}>
        {register ? 'Voltar para entrar' : 'Criar conta'}
      </button>
      <hr/>
      <button className="secondary" disabled={busy} onClick={() => void signIn()}>Iniciar demonstração</button>
      <small>Explore a coleção pública sem se cadastrar.</small>
    </section>
  </main>;
}

function Library({ demo, expire }: { demo: boolean; expire: () => void }) {
  const [collections, setCollections] = useState<Collection[]>([]);
  const [selected, setSelected] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  const active = collections.find(c => c.collectionId === selected);

  const change = useCallback(async (form?: HTMLFormElement, signal?: AbortSignal) => {
    setLoading(true);
    setError('');
    try {
      if (form) {
        const name = String(new FormData(form).get('name')).trim();
        if (!name) throw new ApiError(400, 'Informe o nome da coleção.');
        const item = await request<Collection>(collectionsUrl, post({ name }));
        setCollections(previous => [item, ...previous]);
        setSelected(item.collectionId);
        form.reset();
      } else {
        const items = await request<Collection[]>(collectionsUrl, { signal });
        if (signal?.aborted) return;
        setCollections(items);
        setSelected((items.find(c => c.visibility === 'PRIVATE') ?? items[0])?.collectionId ?? '');
      }
    } catch (err) {
      if (signal?.aborted) return;
      if (err instanceof ApiError && err.status === 401) expire();
      else setError(errorText(err));
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, [expire]);

  useEffect(() => {
    const controller = new AbortController();
    void change(undefined, controller.signal);
    return () => controller.abort();
  }, [change]);

  const createCollection = useCallback(async (name: string): Promise<Collection> => {
    const trimmed = name.trim();
    if (!trimmed) throw new ApiError(400, 'Informe o nome da coleção.');
    const item = await request<Collection>(collectionsUrl, post({ name: trimmed }));
    setCollections(previous => [item, ...previous]);
    return item;
  }, []);

  return <main className="library">
    <aside>
      <p className="eyebrow">Biblioteca</p>
      <h2>Coleções</h2>
      {error && <p role="alert">{error}</p>}
      {loading && <p role="status">Carregando…</p>}
      {error && <button className="plain" onClick={() => void change()}>Recarregar coleções</button>}
      <nav aria-label="Coleções">
        {collections.map(c => <button key={c.collectionId} aria-current={c === active ? 'true' : undefined}
          onClick={() => setSelected(c.collectionId)}>
          {c.name}<small>{c.visibility === 'PUBLIC' ? 'Pública' : 'Privada'}</small>
        </button>)}
      </nav>
      {demo ? <p>A demonstração expira após 24 horas de inatividade. Para enviar arquivos, encerre a sessão e crie uma conta.</p> :
        <form onSubmit={e => { e.preventDefault(); void change(e.currentTarget); }}>
          <label>Nome da coleção<input required name="name" maxLength={120} placeholder="Ex.: Biologia" /></label>
          <button disabled={loading}>Criar coleção</button>
        </form>}
    </aside>
    {active ? (
      <Materials
        key={active.collectionId}
        collection={active}
        collections={collections}
        onCreateCollection={createCollection}
        expire={expire}
      />
    ) : (
      <p>{!loading && 'Nenhuma coleção disponível.'}</p>
    )}
  </main>;
}

export function App() {
  const [session, setSession] = useState<Session | null>();
  const [notice, setNotice] = useState('');
  const [exitError, setExitError] = useState('');
  const [leaving, setLeaving] = useState(false);
  const channel = useRef<BroadcastChannel | null>(null);
  const expire = useCallback(() => {
    setSession(null);
    setNotice('A sessão terminou. Entre novamente.');
    setExitError('');
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    // Uma consulta na abertura da página, nunca para sondagem de processamento.
    request<Session>(sessionUrl, { signal: controller.signal }).then(s => {
      if (!controller.signal.aborted) setSession(s);
    }).catch(err => {
      if (controller.signal.aborted) return;
      setSession(null);
      if (!(err instanceof ApiError && err.status === 401)) setNotice(errorText(err));
    });
    const tabs = new BroadcastChannel('gaplab-session');
    channel.current = tabs;
    tabs.onmessage = () => { controller.abort(); expire(); };
    return () => { controller.abort(); tabs.close(); };
  }, [expire]);

  async function end() {
    setLeaving(true);
    try {
      await request<void>(sessionUrl, { method: 'DELETE' });
    } catch (err) {
      if (!(err instanceof ApiError && err.status === 401)) {
        setExitError(errorText(err));
        return;
      }
    } finally {
      setLeaving(false);
    }
    channel.current?.postMessage('changed');
    setSession(null);
    setExitError('');
    setNotice('');
  }

  return <>
    <header><div className="brand"><span aria-hidden="true">G</span>GapLab</div>
      {session && <button className="secondary" disabled={leaving} onClick={end}>Encerrar sessão</button>}
    </header>
    {exitError && <p role="alert">{exitError}</p>}
    {session === undefined ? <main role="status">Verificando sessão…</main> :
      session ? <Library demo={session.mode === 'DEMO'} expire={expire} /> :
      <Access notice={notice} enter={s => { setSession(s); channel.current?.postMessage('changed'); }} />}
  </>;
}
