-- Study DB initial schema (T-006: identidade, sessões, coleções e controle de renovação demo)
CREATE TABLE IF NOT EXISTS users (
  id UUID PRIMARY KEY,
  email TEXT NOT NULL UNIQUE,
  password_hash TEXT NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS sessions (
  id UUID PRIMARY KEY,
  token_hash TEXT NOT NULL UNIQUE,
  mode TEXT NOT NULL CHECK (mode IN ('DEMO', 'PRIVATE')),
  user_id UUID REFERENCES users(id) ON DELETE CASCADE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  last_activity_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  expires_at TIMESTAMPTZ NOT NULL,
  revoked_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_sessions_expires_at ON sessions(expires_at);

CREATE TABLE IF NOT EXISTS collections (
  id UUID PRIMARY KEY,
  title TEXT NOT NULL,
  visibility TEXT NOT NULL CHECK (visibility IN ('PUBLIC', 'PRIVATE')),
  owner_id UUID NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS demo_interactions (
  session_id UUID NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
  interaction_id UUID NOT NULL,
  confirmed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  PRIMARY KEY (session_id, interaction_id)
);

-- Coleção pública de exemplo (sem upload privado)
INSERT INTO collections (id, title, visibility, owner_id)
VALUES (
  '00000000-0000-4000-8000-000000000001',
  'Coleção Pública de Exemplo — Fundamentos',
  'PUBLIC',
  '00000000-0000-4000-8000-000000000099'
)
ON CONFLICT (id) DO NOTHING;
