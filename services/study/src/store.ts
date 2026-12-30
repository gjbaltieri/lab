import { randomUUID } from 'node:crypto';
import type { Pool } from 'pg';
import { AUTH_TTL_MS, DEMO_TTL_MS } from './auth.ts';

export type SessionMode = 'DEMO' | 'PRIVATE';
export type CollectionVisibility = 'PUBLIC' | 'PRIVATE';
export type CollectionAction = 'READ' | 'UPLOAD' | 'DELETE';
export type ActivityKind = 'USER' | 'BACKGROUND';

export interface UserRecord {
  id: string;
  email: string;
  passwordHash: string;
}

export interface SessionRecord {
  id: string;
  tokenHash: string;
  mode: SessionMode;
  userId: string | null;
  expiresAt: Date;
  revokedAt: Date | null;
}

export interface CollectionRecord {
  id: string;
  title: string;
  visibility: CollectionVisibility;
  ownerId: string;
}

export interface AuthorizationResult {
  allowed: boolean;
  reason?: 'EXPIRED' | 'UNAUTHENTICATED' | 'NOT_FOUND' | 'FORBIDDEN';
  ownerId?: string;
  expiresAt?: string;
}

export const PUBLIC_DEMO_COLLECTION_ID = '00000000-0000-4000-8000-000000000001';
export const PUBLIC_DEMO_OWNER_ID = '00000000-0000-4000-8000-000000000099';

export interface StudyStore {
  checkHealth(): Promise<boolean>;
  createUser(email: string, passwordHash: string): Promise<UserRecord>;
  findUserByEmail(email: string): Promise<UserRecord | null>;
  createSession(mode: SessionMode, tokenHash: string, userId: string | null): Promise<SessionRecord>;
  findActiveSession(tokenHash: string): Promise<{ session: SessionRecord | null; expired: boolean }>;
  renewDemoSession(sessionId: string): Promise<Date | null>;
  revokeSession(sessionId: string): Promise<void>;
  purgeExpiredDemoSessions(): Promise<number>;
  listCollections(session: SessionRecord): Promise<CollectionRecord[]>;
  createCollection(title: string, ownerId: string): Promise<CollectionRecord>;
  authorizeCollection(params: {
    tokenHash: string;
    collectionId: string;
    action: CollectionAction;
    activity: ActivityKind;
    interactionId: string;
  }): Promise<AuthorizationResult>;
}

export class InMemoryStudyStore implements StudyStore {
  private users = new Map<string, UserRecord>();
  private usersByEmail = new Map<string, UserRecord>();
  private sessions = new Map<string, SessionRecord>();
  private collections = new Map<string, CollectionRecord>();
  private demoInteractions = new Set<string>();
  private nowFn: () => number;

  constructor(nowFn: () => number = () => Date.now()) {
    this.nowFn = nowFn;
    this.collections.set(PUBLIC_DEMO_COLLECTION_ID, {
      id: PUBLIC_DEMO_COLLECTION_ID,
      title: 'Coleção Pública de Exemplo — Fundamentos',
      visibility: 'PUBLIC',
      ownerId: PUBLIC_DEMO_OWNER_ID,
    });
  }

  async checkHealth(): Promise<boolean> {
    return true;
  }

  async createUser(email: string, passwordHash: string): Promise<UserRecord> {
    const normalized = email.trim().toLowerCase();
    if (this.usersByEmail.has(normalized)) {
      throw new Error('EMAIL_EXISTS');
    }
    const user: UserRecord = { id: randomUUID(), email: normalized, passwordHash };
    this.users.set(user.id, user);
    this.usersByEmail.set(normalized, user);
    return user;
  }

  async findUserByEmail(email: string): Promise<UserRecord | null> {
    return this.usersByEmail.get(email.trim().toLowerCase()) ?? null;
  }

  async createSession(mode: SessionMode, tokenHash: string, userId: string | null): Promise<SessionRecord> {
    const ttl = mode === 'DEMO' ? DEMO_TTL_MS : AUTH_TTL_MS;
    const session: SessionRecord = {
      id: randomUUID(),
      tokenHash,
      mode,
      userId,
      expiresAt: new Date(this.nowFn() + ttl),
      revokedAt: null,
    };
    this.sessions.set(tokenHash, session);
    return session;
  }

  async findActiveSession(tokenHash: string): Promise<{ session: SessionRecord | null; expired: boolean }> {
    const session = this.sessions.get(tokenHash);
    if (!session) {
      return { session: null, expired: false };
    }
    if (session.revokedAt || session.expiresAt.getTime() <= this.nowFn()) {
      return { session: null, expired: true };
    }
    return { session, expired: false };
  }

  async renewDemoSession(sessionId: string): Promise<Date | null> {
    const now = this.nowFn();
    const nextExp = new Date(now + DEMO_TTL_MS);
    for (const s of this.sessions.values()) {
      if (s.id === sessionId && s.mode === 'DEMO' && !s.revokedAt && s.expiresAt.getTime() > now) {
        s.expiresAt = nextExp;
        return nextExp;
      }
    }
    return null;
  }

  async revokeSession(sessionId: string): Promise<void> {
    for (const s of this.sessions.values()) {
      if (s.id === sessionId) {
        s.revokedAt = new Date(this.nowFn());
      }
    }
  }

  async purgeExpiredDemoSessions(): Promise<number> {
    const now = this.nowFn();
    let count = 0;
    for (const [key, s] of this.sessions.entries()) {
      if (s.mode === 'DEMO' && (s.expiresAt.getTime() <= now || s.revokedAt !== null)) {
        this.sessions.delete(key);
        count++;
      }
    }
    return count;
  }

  async listCollections(session: SessionRecord): Promise<CollectionRecord[]> {
    const result: CollectionRecord[] = [];
    for (const col of this.collections.values()) {
      if (col.visibility === 'PUBLIC') {
        result.push(col);
      } else if (session.mode === 'PRIVATE' && session.userId === col.ownerId) {
        result.push(col);
      }
    }
    return result;
  }

  async createCollection(title: string, ownerId: string): Promise<CollectionRecord> {
    const col: CollectionRecord = {
      id: randomUUID(),
      title: title.trim(),
      visibility: 'PRIVATE',
      ownerId,
    };
    this.collections.set(col.id, col);
    return col;
  }

  async authorizeCollection(params: {
    tokenHash: string;
    collectionId: string;
    action: CollectionAction;
    activity: ActivityKind;
    interactionId: string;
  }): Promise<AuthorizationResult> {
    const { session, expired } = await this.findActiveSession(params.tokenHash);
    if (!session) {
      return { allowed: false, reason: expired ? 'EXPIRED' : 'UNAUTHENTICATED' };
    }
    const col = this.collections.get(params.collectionId);
    if (!col) {
      return { allowed: false, reason: 'NOT_FOUND' };
    }
    if (session.mode === 'DEMO') {
      if (col.visibility !== 'PUBLIC' || params.action !== 'READ') {
        return { allowed: false, reason: 'FORBIDDEN' };
      }
      if (params.activity === 'USER') {
        const key = `${session.id}:${params.interactionId}`;
        if (!this.demoInteractions.has(key)) {
          this.demoInteractions.add(key);
          session.expiresAt = new Date(this.nowFn() + DEMO_TTL_MS);
        }
      }
      return {
        allowed: true,
        ownerId: col.ownerId,
        expiresAt: session.expiresAt.toISOString(),
      };
    }
    // PRIVATE session
    const isOwner = session.userId === col.ownerId;
    if (col.visibility === 'PUBLIC') {
      if (params.action !== 'READ') {
        return { allowed: false, reason: 'FORBIDDEN' };
      }
    } else if (!isOwner) {
      return { allowed: false, reason: 'FORBIDDEN' };
    }
    return {
      allowed: true,
      ownerId: col.ownerId,
      expiresAt: session.expiresAt.toISOString(),
    };
  }
}

export class PgStudyStore implements StudyStore {
  private pool: Pool;

  constructor(pool: Pool) {
    this.pool = pool;
  }

  async checkHealth(): Promise<boolean> {
    await this.pool.query('SELECT 1');
    return true;
  }

  async createUser(email: string, passwordHash: string): Promise<UserRecord> {
    const id = randomUUID();
    const normalized = email.trim().toLowerCase();
    try {
      await this.pool.query(
        'INSERT INTO users (id, email, password_hash) VALUES ($1, $2, $3)',
        [id, normalized, passwordHash],
      );
      return { id, email: normalized, passwordHash };
    } catch (err: unknown) {
      if (typeof err === 'object' && err !== null && 'code' in err && (err as { code: string }).code === '23505') {
        throw new Error('EMAIL_EXISTS');
      }
      throw err;
    }
  }

  async findUserByEmail(email: string): Promise<UserRecord | null> {
    const res = await this.pool.query(
      'SELECT id, email, password_hash FROM users WHERE email = $1',
      [email.trim().toLowerCase()],
    );
    if (res.rowCount === 0) return null;
    const row = res.rows[0];
    return { id: row.id, email: row.email, passwordHash: row.password_hash };
  }

  async createSession(mode: SessionMode, tokenHash: string, userId: string | null): Promise<SessionRecord> {
    const id = randomUUID();
    const ttl = mode === 'DEMO' ? DEMO_TTL_MS : AUTH_TTL_MS;
    const expiresAt = new Date(Date.now() + ttl);
    await this.pool.query(
      'INSERT INTO sessions (id, token_hash, mode, user_id, expires_at) VALUES ($1, $2, $3, $4, $5)',
      [id, tokenHash, mode, userId, expiresAt],
    );
    return { id, tokenHash, mode, userId, expiresAt, revokedAt: null };
  }

  async findActiveSession(tokenHash: string): Promise<{ session: SessionRecord | null; expired: boolean }> {
    const res = await this.pool.query(
      'SELECT id, token_hash, mode, user_id, expires_at, revoked_at FROM sessions WHERE token_hash = $1',
      [tokenHash],
    );
    if (res.rowCount === 0) return { session: null, expired: false };
    const row = res.rows[0];
    if (row.revoked_at) return { session: null, expired: true };
    const expiresAt = new Date(row.expires_at);
    if (expiresAt.getTime() <= Date.now()) {
      return { session: null, expired: true };
    }
    return {
      session: {
        id: row.id,
        tokenHash: row.token_hash,
        mode: row.mode,
        userId: row.user_id,
        expiresAt,
        revokedAt: null,
      },
      expired: false,
    };
  }

  async renewDemoSession(sessionId: string): Promise<Date | null> {
    const nextExp = new Date(Date.now() + DEMO_TTL_MS);
    const res = await this.pool.query(
      "UPDATE sessions SET expires_at = $1, last_activity_at = NOW() WHERE id = $2 AND mode = 'DEMO' AND revoked_at IS NULL AND expires_at > NOW() RETURNING expires_at",
      [nextExp, sessionId],
    );
    if ((res.rowCount ?? 0) === 0) {
      return null;
    }
    return new Date(res.rows[0].expires_at);
  }

  async revokeSession(sessionId: string): Promise<void> {
    await this.pool.query('UPDATE sessions SET revoked_at = NOW() WHERE id = $1', [sessionId]);
  }

  async purgeExpiredDemoSessions(): Promise<number> {
    const res = await this.pool.query(
      "DELETE FROM sessions WHERE mode = 'DEMO' AND (expires_at <= NOW() OR revoked_at IS NOT NULL)",
    );
    return res.rowCount ?? 0;
  }

  async listCollections(session: SessionRecord): Promise<CollectionRecord[]> {
    const res =
      session.mode === 'PRIVATE' && session.userId
        ? await this.pool.query(
            "SELECT id, title, visibility, owner_id FROM collections WHERE visibility = 'PUBLIC' OR owner_id = $1 ORDER BY created_at ASC",
            [session.userId],
          )
        : await this.pool.query(
            "SELECT id, title, visibility, owner_id FROM collections WHERE visibility = 'PUBLIC' ORDER BY created_at ASC",
          );
    return res.rows.map((r) => ({
      id: r.id,
      title: r.title,
      visibility: r.visibility,
      ownerId: r.owner_id,
    }));
  }

  async createCollection(title: string, ownerId: string): Promise<CollectionRecord> {
    const id = randomUUID();
    await this.pool.query(
      "INSERT INTO collections (id, title, visibility, owner_id) VALUES ($1, $2, 'PRIVATE', $3)",
      [id, title.trim(), ownerId],
    );
    return { id, title: title.trim(), visibility: 'PRIVATE', ownerId };
  }

  async authorizeCollection(params: {
    tokenHash: string;
    collectionId: string;
    action: CollectionAction;
    activity: ActivityKind;
    interactionId: string;
  }): Promise<AuthorizationResult> {
    const { session, expired } = await this.findActiveSession(params.tokenHash);
    if (!session) {
      return { allowed: false, reason: expired ? 'EXPIRED' : 'UNAUTHENTICATED' };
    }
    const colRes = await this.pool.query(
      'SELECT id, visibility, owner_id FROM collections WHERE id = $1',
      [params.collectionId],
    );
    if (colRes.rowCount === 0) {
      return { allowed: false, reason: 'NOT_FOUND' };
    }
    const col = colRes.rows[0];
    if (session.mode === 'DEMO') {
      if (col.visibility !== 'PUBLIC' || params.action !== 'READ') {
        return { allowed: false, reason: 'FORBIDDEN' };
      }
      let expiresAt = session.expiresAt;
      if (params.activity === 'USER') {
        const client = await this.pool.connect();
        try {
          await client.query('BEGIN');
          const ins = await client.query(
            'INSERT INTO demo_interactions (session_id, interaction_id) VALUES ($1, $2) ON CONFLICT DO NOTHING',
            [session.id, params.interactionId],
          );
          if ((ins.rowCount ?? 0) > 0) {
            const nextExp = new Date(Date.now() + DEMO_TTL_MS);
            const upd = await client.query(
              "UPDATE sessions SET expires_at = $1, last_activity_at = NOW() WHERE id = $2 AND mode = 'DEMO' AND revoked_at IS NULL AND expires_at > NOW() RETURNING expires_at",
              [nextExp, session.id],
            );
            if ((upd.rowCount ?? 0) === 0) {
              await client.query('ROLLBACK');
              return { allowed: false, reason: 'EXPIRED' };
            }
            expiresAt = new Date(upd.rows[0].expires_at);
          }
          await client.query('COMMIT');
        } catch (err) {
          await client.query('ROLLBACK').catch(() => undefined);
          throw err;
        } finally {
          client.release();
        }
      }
      return {
        allowed: true,
        ownerId: col.owner_id,
        expiresAt: expiresAt.toISOString(),
      };
    }

    if (col.visibility === 'PUBLIC' && params.action !== 'READ') {
      return { allowed: false, reason: 'FORBIDDEN' };
    }
    if (col.visibility === 'PRIVATE' && session.userId !== col.owner_id) {
      return { allowed: false, reason: 'FORBIDDEN' };
    }
    return {
      allowed: true,
      ownerId: col.owner_id,
      expiresAt: session.expiresAt.toISOString(),
    };
  }
}
