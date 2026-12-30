import { useState } from 'react';

interface SessionInfo {
  mode: 'DEMO' | 'PRIVATE';
  expiresAt: string;
}

export function App() {
  const [session, setSession] = useState<SessionInfo | null>(null);
  const [status, setStatus] = useState<string>('Pronto para verificar sessão.');

  async function startDemo() {
    setStatus('Iniciando sessão de demonstração...');
    const res = await fetch('/study/v1/demo-sessions', { method: 'POST' });
    if (!res.ok) {
      setStatus(`Erro ao iniciar demonstração (${res.status}).`);
      return;
    }
    const data = (await res.json()) as SessionInfo;
    setSession(data);
    setStatus('Sessão de demonstração ativa (expira após 24h de inatividade).');
  }

  async function endSession() {
    const res = await fetch('/study/v1/session', { method: 'DELETE' });
    if (res.status === 204) {
      setSession(null);
      setStatus('Sessão encerrada.');
      return;
    }
    setStatus(`Erro ao encerrar sessão (${res.status}).`);
  }

  return (
    <main style={{ fontFamily: 'system-ui, sans-serif', maxWidth: 720, margin: '2rem auto', padding: '0 1rem' }}>
      <h1>GapLab — Fundação Local</h1>
      <p>Aplicação de estudos com foco em materiais, prática e revisão (orçamento R$ 0).</p>
      <div style={{ display: 'flex', gap: '0.75rem', margin: '1rem 0' }}>
        <button type="button" onClick={startDemo}>
          Iniciar demonstração
        </button>
        <button type="button" onClick={endSession} disabled={!session}>
          Encerrar sessão
        </button>
      </div>
      <p role="status">{status}</p>
      {session && (
        <pre>{JSON.stringify(session, null, 2)}</pre>
      )}
    </main>
  );
}
