import { useCallback, useEffect, useState } from "react";
import { api, asList, ApiError, getToken, setToken, Me } from "./api";
import { Chat } from "./views/Chat";
import { Services, Tools, PolicyView, Audit, Approvals } from "./views/Panels";

const TABS = ["Chat", "Services", "Tools", "Policy", "Approvals", "History"] as const;
type Tab = (typeof TABS)[number];

function Login({ onDone }: { onDone: () => void }) {
  const [u, setU] = useState("viewer");
  const [p, setP] = useState("");
  const [err, setErr] = useState("");
  const go = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      setToken((await api.login(u, p)).access_token);
      onDone();
    } catch (x) {
      setErr(x instanceof ApiError ? `${x.message} (req ${x.requestId ?? "-"})` : String(x));
    }
  };
  return (
    <main>
      <form className="card" onSubmit={go} style={{ maxWidth: 320, margin: "60px auto" }}>
        <h2>Sign in</h2>
        <p><select value={u} onChange={(e) => setU(e.target.value)}>
          <option>viewer</option><option>analyst</option><option>admin</option>
        </select></p>
        <p><input type="password" placeholder="password" value={p} onChange={(e) => setP(e.target.value)} /></p>
        {err && <div className="err">{err}</div>}
        <button className="p">Login</button>
      </form>
    </main>
  );
}

export default function App() {
  const [authed, setAuthed] = useState(!!getToken());
  const [me, setMe] = useState<Me | null>(null);
  const [tab, setTab] = useState<Tab>("Chat");

  const logout = useCallback(() => { setToken(null); setAuthed(false); setMe(null); }, []);
  useEffect(() => {
    if (!authed) return;
    api.me().then(setMe).catch(() => logout());
  }, [authed, logout]);

  if (!authed) return <Login onDone={() => setAuthed(true)} />;
  const admin = me?.role === "admin";
  return (
    <>
      <header>
        <h1>MCP Gateway</h1>
        <span>{me ? `${me.username} (${me.role})` : "..."}</span>
        <button onClick={logout}>Logout</button>
      </header>
      <nav>{TABS.map((t) => <button key={t} className={t === tab ? "on" : ""} onClick={() => setTab(t)}>{t}</button>)}</nav>
      <main>
        {tab === "Chat" && <Chat />}
        {tab === "Services" && <Services />}
        {tab === "Tools" && <Tools />}
        {tab === "Policy" && <PolicyView admin={admin} />}
        {tab === "Approvals" && <Approvals />}
        {tab === "History" && <Audit />}
      </main>
    </>
  );
}
export { asList };
