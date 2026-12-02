import { useCallback, useEffect, useState } from "react";
import { api, asList, ApiError, Policy, Tool } from "../api";

type Row = Record<string, unknown>;
const s = (v: unknown) => (typeof v === "object" ? JSON.stringify(v) : String(v ?? ""));

function useLoad<T>(fn: () => Promise<T>) {
  const [data, setData] = useState<T | null>(null);
  const [err, setErr] = useState("");
  const load = useCallback(() => {
    fn().then((d) => { setData(d); setErr(""); })
      .catch((e) => setErr(e instanceof ApiError ? `${e.status}: ${e.message}` : String(e)));
  }, [fn]);
  useEffect(load, [load]);
  return { data, err, load };
}

function Table({ rows, cols }: { rows: Row[]; cols?: string[] }) {
  if (!rows.length) return <p>No data.</p>;
  const c = cols ?? Object.keys(rows[0]);
  return (
    <table><thead><tr>{c.map((k) => <th key={k}>{k}</th>)}</tr></thead><tbody>
      {rows.map((r, i) => <tr key={i}>{c.map((k) => (
        <td key={k}>{k === "status" || k === "decision" ? <span className={`badge ${s(r[k])}`}>{s(r[k])}</span> : s(r[k])}</td>
      ))}</tr>)}
    </tbody></table>
  );
}

const svc = () => api.services();
export function Services() {
  const { data, err } = useLoad(svc);
  return <div className="card"><h3>Connected services</h3>{err && <div className="err">{err}</div>}
    <Table rows={asList<Row>(data, "services")} /></div>;
}

const tl = () => api.tools();
export function Tools() {
  const { data, err } = useLoad(tl);
  const rows = asList<Tool>(data, "tools");
  return (
    <div className="card"><h3>MCP tools (visible to your role)</h3>{err && <div className="err">{err}</div>}
      <table><thead><tr><th>Name</th><th>Server</th><th>Description</th><th>Type</th></tr></thead><tbody>
        {rows.map((t) => <tr key={t.name}><td>{t.name}</td><td>{t.server}</td><td>{t.description}</td>
          <td><span className={`badge ${t.write ? "write" : ""}`}>{t.write ? "WRITE" : "read"}</span></td></tr>)}
      </tbody></table></div>
  );
}

const pl = () => api.policy();
export function PolicyView({ admin }: { admin: boolean }) {
  const { data, err, load } = useLoad(pl);
  const [text, setText] = useState("");
  const [msg, setMsg] = useState("");
  useEffect(() => {
    if (data) setText(JSON.stringify((data as { policy?: Policy }).policy ?? data, null, 2));
  }, [data]);
  const save = async () => {
    try { await api.putPolicy(JSON.parse(text)); setMsg("Saved."); load(); }
    catch (e) { setMsg(e instanceof ApiError ? `${e.status}: ${e.message}` : `Invalid JSON: ${e}`); }
  };
  return (
    <div className="card"><h3>Policy (role - tool - allow | approve | deny; default deny)</h3>
      {err && <div className="err">{err}</div>}
      <textarea style={{ width: "100%", height: 320, fontFamily: "monospace" }} value={text}
        readOnly={!admin} onChange={(e) => setText(e.target.value)} />
      {admin ? <p><button className="p" onClick={save}>Save policy</button> {msg}</p> : <p>Read-only: admin role required to edit.</p>}
    </div>
  );
}

const ap = () => api.approvals();
export function Approvals() {
  const { data, err, load } = useLoad(ap);
  const [msg, setMsg] = useState("");
  const decide = async (id: string | number, ok: boolean) => {
    try { await api.decide(id, ok); setMsg(`#${id} ${ok ? "approved" : "denied"}`); load(); }
    catch (e) { setMsg(e instanceof ApiError ? `${e.status}: ${e.message}` : String(e)); }
  };
  const rows = asList<Row>(data, "approvals");
  return (
    <div className="card"><h3>Approval requests</h3>{err && <div className="err">{err}</div>}{msg && <p>{msg}</p>}
      <table><thead><tr><th>ID</th><th>Tool</th><th>Args</th><th>Status</th><th></th></tr></thead><tbody>
        {rows.map((r) => (
          <tr key={s(r.id)}><td>{s(r.id)}</td><td>{s(r.tool)}</td><td><code>{s(r.args)}</code></td>
            <td><span className={`badge ${s(r.status)}`}>{s(r.status)}</span></td>
            <td>{(r.status === "pending" || r.status === undefined) && <>
              <button className="p" onClick={() => decide(r.id as string, true)}>Approve</button>
              <button className="d" onClick={() => decide(r.id as string, false)}>Deny</button></>}</td></tr>
        ))}
      </tbody></table>
      {!rows.length && <p>No approvals.</p>}<button onClick={load}>Refresh</button></div>
  );
}

const au = () => api.audit(50);
export function Audit() {
  const { data, err, load } = useLoad(au);
  return <div className="card"><h3>Tool execution history (audit)</h3>{err && <div className="err">{err}</div>}
    <Table rows={asList<Row>(data, "entries")} /><button onClick={load}>Refresh</button></div>;
}
