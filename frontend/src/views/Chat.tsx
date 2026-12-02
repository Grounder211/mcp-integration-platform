import { useState } from "react";
import { api, ApiError, ChatResp } from "../api";

interface Turn { q: string; r?: ChatResp; err?: string }

export function Chat() {
  const [turns, setTurns] = useState<Turn[]>([]);
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);

  const send = async () => {
    const q = msg.trim();
    if (!q) return;
    setMsg(""); setBusy(true);
    let t: Turn;
    try { t = { q, r: await api.chat(q) }; }
    catch (e) { t = { q, err: e instanceof ApiError ? `${e.message} (req ${e.requestId ?? "-"})` : String(e) }; }
    setTurns((x) => [...x, t]); setBusy(false);
  };

  return (
    <>
      {turns.map((t, i) => (
        <div key={i}>
          <div className="card me msg">{t.q}</div>
          {t.err && <div className="err">Error: {t.err}</div>}
          {t.r && (
            <div className="card">
              <div className="msg">{t.r.reply}</div>
              {t.r.steps.length > 0 && (
                <table><thead><tr><th>Tool</th><th>Args</th><th>Status</th><th>ms</th></tr></thead><tbody>
                  {t.r.steps.map((s, j) => (
                    <tr key={j}><td>{s.tool}</td><td><code>{JSON.stringify(s.args)}</code></td>
                      <td><span className={`badge ${s.status}`}>{s.status}</span></td><td>{s.latency_ms?.toFixed?.(0)}</td></tr>
                  ))}
                </tbody></table>
              )}
              {t.r.pending_approval_ids.length > 0 && <p>Awaiting approval: {t.r.pending_approval_ids.join(", ")} (see Approvals tab)</p>}
              <small>tokens in {t.r.tokens.in} / out {t.r.tokens.out} / ${t.r.tokens.cost_usd.toFixed(4)}</small>
            </div>
          )}
        </div>
      ))}
      <p>
        <input style={{ width: "70%" }} value={msg} onChange={(e) => setMsg(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && !busy && send()} placeholder="Ask something..." />{" "}
        <button className="p" disabled={busy} onClick={send}>{busy ? "Running..." : "Send"}</button>
      </p>
    </>
  );
}
