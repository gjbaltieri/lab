import { randomUUID } from 'node:crypto';
import type { IncomingMessage, ServerResponse } from 'node:http';
import {
  AUTH_TTL_MS,
  DEMO_TTL_MS,
  SESSION_COOKIE_NAME,
  buildClearSessionCookie,
  buildSessionCookie,
  generateOpaqueToken,
  hashPassword,
  hashSessionToken,
  isValidOrigin,
  parseCookies,
  safeTokenEquals,
  verifyPassword,
} from './auth.ts';
import type { ActivityKind, CollectionAction, StudyStore } from './store.ts';

export interface StudyAppConfig {
  store: StudyStore;
  publicOrigin: string;
  internalServiceToken: string;
  cookieSecure: boolean;
  checkBrokerHealth?: () => Promise<boolean>;
}

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

function sendJson(
  res: ServerResponse,
  status: number,
  body: unknown,
  extraHeaders: Record<string, string | string[]> = {},
): void {
  const payload = JSON.stringify(body);
  res.writeHead(status, {
    'Content-Type': 'application/json; charset=utf-8',
    'Cache-Control': 'no-store',
    ...extraHeaders,
  });
  res.end(payload);
}

function sendError(
  res: ServerResponse,
  status: number,
  code: string,
  message: string,
  correlationId: string,
  retryable = false,
  extraHeaders: Record<string, string | string[]> = {},
): void {
  sendJson(res, status, { code, message, correlationId, retryable }, extraHeaders);
}

async function readJsonBody(req: IncomingMessage): Promise<Record<string, unknown>> {
  const chunks: Buffer[] = [];
  let total = 0;
  for await (const chunk of req) {
    const buf = Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk);
    total += buf.length;
    if (total > 64 * 1024) {
      throw new Error('PAYLOAD_TOO_LARGE');
    }
    chunks.push(buf);
  }
  const raw = Buffer.concat(chunks).toString('utf8').trim();
  if (!raw) return {};
  let parsed: unknown;
  try {
    parsed = JSON.parse(raw);
  } catch {
    throw new Error('INVALID_JSON');
  }
  if (typeof parsed !== 'object' || parsed === null || Array.isArray(parsed)) {
    throw new Error('INVALID_JSON');
  }
  return parsed as Record<string, unknown>;
}

export function createStudyHandler(config: StudyAppConfig) {
  return async (req: IncomingMessage, res: ServerResponse): Promise<void> => {
    const correlationId =
      (typeof req.headers['x-correlation-id'] === 'string' && req.headers['x-correlation-id']) ||
      randomUUID();
    const method = req.method ?? 'GET';
    const url = new URL(req.url ?? '/', 'http://localhost');
    const path = url.pathname;

    try {
      // Healthcheck (sem autenticação)
      if (method === 'GET' && path === '/study/v1/health') {
        const dbOk = await config.store.checkHealth().catch(() => false);
        const brokerOk = config.checkBrokerHealth
          ? await config.checkBrokerHealth().catch(() => false)
          : true;
        if (!dbOk || !brokerOk) {
          sendError(res, 503, 'UNAVAILABLE', 'Dependência indisponível', correlationId, true);
          return;
        }
        sendJson(res, 200, { status: 'ok', service: 'study' });
        return;
      }

      // CSRF check para todas as mutações públicas (POST/DELETE fora de /internal/)
      const isPublicMutation =
        (method === 'POST' || method === 'DELETE') && !path.startsWith('/study/v1/internal/');
      if (isPublicMutation) {
        const origin = typeof req.headers.origin === 'string' ? req.headers.origin : undefined;
        if (!isValidOrigin(origin, config.publicOrigin)) {
          sendError(res, 403, 'FORBIDDEN', 'Origem inválida ou ausente', correlationId, false);
          return;
        }
      }

      // POST /study/v1/demo-sessions (startDemo)
      if (method === 'POST' && path === '/study/v1/demo-sessions') {
        const token = generateOpaqueToken();
        const session = await config.store.createSession('DEMO', hashSessionToken(token), null);
        sendJson(
          res,
          201,
          { mode: session.mode, expiresAt: session.expiresAt.toISOString() },
          { 'Set-Cookie': buildSessionCookie(token, Math.floor(DEMO_TTL_MS / 1000), config.cookieSecure) },
        );
        return;
      }

      // POST /study/v1/auth/register (autenticação simples Fase 1)
      if (method === 'POST' && path === '/study/v1/auth/register') {
        const body = await readJsonBody(req);
        const email = typeof body.email === 'string' ? body.email.trim() : '';
        const password = typeof body.password === 'string' ? body.password : '';
        if (!email.includes('@') || password.length < 8) {
          sendError(res, 400, 'INVALID_REQUEST', 'E-mail inválido ou senha menor que 8 caracteres', correlationId);
          return;
        }
        try {
          const user = await config.store.createUser(email, hashPassword(password));
          const token = generateOpaqueToken();
          const session = await config.store.createSession('PRIVATE', hashSessionToken(token), user.id);
          sendJson(
            res,
            201,
            { mode: session.mode, expiresAt: session.expiresAt.toISOString() },
            { 'Set-Cookie': buildSessionCookie(token, Math.floor(AUTH_TTL_MS / 1000), config.cookieSecure) },
          );
          return;
        } catch (err: unknown) {
          if (err instanceof Error && err.message === 'EMAIL_EXISTS') {
            sendError(res, 409, 'IDEMPOTENCY_CONFLICT', 'E-mail já cadastrado', correlationId);
            return;
          }
          throw err;
        }
      }

      // POST /study/v1/auth/login
      if (method === 'POST' && path === '/study/v1/auth/login') {
        const body = await readJsonBody(req);
        const email = typeof body.email === 'string' ? body.email.trim() : '';
        const password = typeof body.password === 'string' ? body.password : '';
        const user = email ? await config.store.findUserByEmail(email) : null;
        if (!user || !verifyPassword(password, user.passwordHash)) {
          sendError(res, 401, 'UNAUTHENTICATED', 'Credenciais inválidas', correlationId);
          return;
        }
        const token = generateOpaqueToken();
        const session = await config.store.createSession('PRIVATE', hashSessionToken(token), user.id);
        sendJson(
          res,
          200,
          { mode: session.mode, expiresAt: session.expiresAt.toISOString() },
          { 'Set-Cookie': buildSessionCookie(token, Math.floor(AUTH_TTL_MS / 1000), config.cookieSecure) },
        );
        return;
      }

      // Rota interna: POST /study/v1/internal/collections/{collectionId}/authorization
      const authMatch = path.match(/^\/study\/v1\/internal\/collections\/([^/]+)\/authorization$/);
      if (method === 'POST' && authMatch) {
        const authHeader =
          typeof req.headers.authorization === 'string' ? req.headers.authorization : '';
        const bearer = authHeader.startsWith('Bearer ') ? authHeader.slice(7) : '';
        if (!safeTokenEquals(bearer, config.internalServiceToken)) {
          sendError(res, 401, 'UNAUTHENTICATED', 'Credencial de serviço inválida', correlationId);
          return;
        }
        const delegated =
          typeof req.headers['x-delegated-session'] === 'string'
            ? req.headers['x-delegated-session']
            : '';
        if (!delegated) {
          sendError(res, 401, 'UNAUTHENTICATED', 'Sessão delegada ausente', correlationId);
          return;
        }
        const collectionId = authMatch[1];
        if (!UUID_RE.test(collectionId)) {
          sendError(res, 400, 'INVALID_REQUEST', 'collectionId inválido', correlationId);
          return;
        }
        const body = await readJsonBody(req);
        const action = body.action as CollectionAction;
        const activity = body.activity as ActivityKind;
        const interactionId = typeof body.interactionId === 'string' ? body.interactionId : '';
        if (
          !['READ', 'UPLOAD', 'DELETE'].includes(action) ||
          !['USER', 'BACKGROUND'].includes(activity) ||
          !UUID_RE.test(interactionId)
        ) {
          sendError(res, 400, 'INVALID_REQUEST', 'Parâmetros de autorização inválidos', correlationId);
          return;
        }

        const result = await config.store.authorizeCollection({
          tokenHash: hashSessionToken(delegated),
          collectionId,
          action,
          activity,
          interactionId,
        });
        if (!result.allowed) {
          if (result.reason === 'EXPIRED') {
            sendError(res, 401, 'SESSION_EXPIRED', 'Sessão expirada', correlationId);
          } else if (result.reason === 'UNAUTHENTICATED') {
            sendError(res, 401, 'UNAUTHENTICATED', 'Sessão inválida', correlationId);
          } else if (result.reason === 'NOT_FOUND') {
            sendError(res, 404, 'NOT_FOUND', 'Coleção não encontrada', correlationId);
          } else {
            sendError(res, 403, 'FORBIDDEN', 'Acesso negado à coleção', correlationId);
          }
          return;
        }
        sendJson(res, 200, { ownerId: result.ownerId, expiresAt: result.expiresAt });
        return;
      }

      // Rotas públicas autenticadas por cookie gaplab_session
      const cookies = parseCookies(req.headers.cookie);
      const sessionToken = cookies[SESSION_COOKIE_NAME];
      if (!sessionToken) {
        sendError(res, 401, 'UNAUTHENTICATED', 'Sessão ausente', correlationId);
        return;
      }
      const { session, expired } = await config.store.findActiveSession(hashSessionToken(sessionToken));
      if (!session) {
        if (expired) {
          sendError(res, 401, 'SESSION_EXPIRED', 'Sessão expirada', correlationId, false, {
            'Set-Cookie': buildClearSessionCookie(config.cookieSecure),
          });
        } else {
          sendError(res, 401, 'UNAUTHENTICATED', 'Sessão inválida', correlationId);
        }
        return;
      }

      // GET /study/v1/session (getSession — renova DEMO por 24h e atualiza Set-Cookie)
      if (method === 'GET' && path === '/study/v1/session') {
        if (session.mode === 'DEMO') {
          const renewedExpiresAt = await config.store.renewDemoSession(session.id);
          if (!renewedExpiresAt) {
            sendError(res, 401, 'SESSION_EXPIRED', 'Sessão expirada', correlationId, false, {
              'Set-Cookie': buildClearSessionCookie(config.cookieSecure),
            });
            return;
          }
          sendJson(
            res,
            200,
            { mode: session.mode, expiresAt: renewedExpiresAt.toISOString() },
            { 'Set-Cookie': buildSessionCookie(sessionToken, Math.floor(DEMO_TTL_MS / 1000), config.cookieSecure) },
          );
          return;
        }
        sendJson(res, 200, { mode: session.mode, expiresAt: session.expiresAt.toISOString() });
        return;
      }

      // DELETE /study/v1/session (endSession — T005-S4)
      if (method === 'DELETE' && path === '/study/v1/session') {
        await config.store.revokeSession(session.id);
        res.writeHead(204, {
          'Cache-Control': 'no-store',
          'Set-Cookie': buildClearSessionCookie(config.cookieSecure),
        });
        res.end();
        return;
      }

      // GET /study/v1/collections
      if (method === 'GET' && path === '/study/v1/collections') {
        const extraHeaders: Record<string, string | string[]> = {};
        if (session.mode === 'DEMO') {
          const renewedExpiresAt = await config.store.renewDemoSession(session.id);
          if (!renewedExpiresAt) {
            sendError(res, 401, 'SESSION_EXPIRED', 'Sessão expirada', correlationId, false, {
              'Set-Cookie': buildClearSessionCookie(config.cookieSecure),
            });
            return;
          }
          extraHeaders['Set-Cookie'] = buildSessionCookie(
            sessionToken,
            Math.floor(DEMO_TTL_MS / 1000),
            config.cookieSecure,
          );
        }
        const items = await config.store.listCollections(session);
        sendJson(
          res,
          200,
          items.map((c) => ({ collectionId: c.id, name: c.title, visibility: c.visibility })),
          extraHeaders,
        );
        return;
      }

      // POST /study/v1/collections
      if (method === 'POST' && path === '/study/v1/collections') {
        if (session.mode !== 'PRIVATE' || !session.userId) {
          sendError(res, 403, 'FORBIDDEN', 'Apenas usuários autenticados podem criar coleções', correlationId);
          return;
        }
        const body = await readJsonBody(req);
        const name = typeof body.name === 'string' ? body.name.trim() : '';
        if (name.length < 1 || name.length > 120) {
          sendError(res, 400, 'INVALID_REQUEST', 'Nome deve ter entre 1 e 120 caracteres', correlationId);
          return;
        }
        const created = await config.store.createCollection(name, session.userId);
        sendJson(res, 201, {
          collectionId: created.id,
          name: created.title,
          visibility: created.visibility,
        });
        return;
      }

      sendError(res, 404, 'NOT_FOUND', 'Rota não encontrada', correlationId);
    } catch (err: unknown) {
      if (err instanceof Error && err.message === 'INVALID_JSON') {
        sendError(res, 400, 'INVALID_REQUEST', 'JSON inválido', correlationId);
        return;
      }
      if (err instanceof Error && err.message === 'PAYLOAD_TOO_LARGE') {
        sendError(res, 413, 'TOO_LARGE', 'Corpo excede o limite', correlationId);
        return;
      }
      sendError(res, 500, 'INTERNAL_ERROR', 'Erro interno', correlationId, false);
    }
  };
}
