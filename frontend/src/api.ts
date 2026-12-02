// Thin typed client for the gateway contract. JWT kept in sessionStorage only.
const BASE = (import.meta.env.VITE_API_URL as string | undefined) || "/api";
const KEY = "mcp_jwt";

export const getToken = () => sessionStorage.getItem(KEY);
export const setToken = (t: string | null) =>
  t ? sessionStorage.setItem(KEY, t) : sessionStorage.removeItem(KEY);

export class ApiError extends Error {
  constructor(public status: number, msg: string, public requestId?: string) {
    super(msg);
  }
}

async function req<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  const t = getToken();
  if (t) headers.Authorization = `Bearer ${t}`;
  const r = await fetch(BASE + path, { ...init, headers });
  const body = await r.json().catch(() => ({}));
  if (!r.ok) {
    if (r.status === 401) setToken(null);
    throw new ApiError(r.status, body.error ?? body.detail ?? r.statusText, body.request_id);
  }
  return body as T;
}

export interface Step { tool: string; args: unknown; status: string; latency_ms: number }
export interface Tokens { in: number; out: number; cost_usd: number }
export interface ChatResp { reply: string; steps: Step[]; pending_approval_ids: (string | number)[]; tokens: Tokens }
export interface Tool { name: string; description?: string; server?: string; write: boolean }
export interface Me { username: string; role: string }
export type Policy = Record<string, Record<string, "allow" | "approve" | "deny">>;

export const api = {
  login: (username: string, password: string) =>
    req<{ access_token: string }>("/auth/login", { method: "POST", body: JSON.stringify({ username, password }) }),
  me: () => req<Me>("/me"),
  tools: () => req<Tool[] | { tools: Tool[] }>("/tools"),
  services: () => req<unknown>("/services"),
  chat: (message: string) => req<ChatResp>("/chat", { method: "POST", body: JSON.stringify({ message }) }),
  approvals: () => req<unknown>("/approvals"),
  decide: (id: string | number, approve: boolean) =>
    req<unknown>(`/approvals/${id}/decide`, { method: "POST", body: JSON.stringify({ approve }) }),
  audit: (limit = 50) => req<unknown>(`/audit?limit=${limit}`),
  policy: () => req<Policy | { policy: Policy }>("/policy"),
  putPolicy: (p: Policy) => req<unknown>("/policy", { method: "PUT", body: JSON.stringify(p) }),
};

/** Accept either a bare array or an object wrapping one (contract does not fix envelope). */
export function asList<T = Record<string, unknown>>(x: unknown, key?: string): T[] {
  if (Array.isArray(x)) return x as T[];
  if (x && typeof x === "object") {
    const o = x as Record<string, unknown>;
    if (key && Array.isArray(o[key])) return o[key] as T[];
    const first = Object.values(o).find(Array.isArray);
    if (first) return first as T[];
  }
  return [];
}
