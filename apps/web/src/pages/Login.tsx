import { Button, FormField, FormFieldLabel, Input } from "@salt-ds/core";
import { useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { api, errorText } from "../lib/api";
import { useAuth, type User } from "../lib/store";

export default function Login() {
  const [email, setEmail] = useState("admin@winfin.demo");
  const [password, setPassword] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const setAuth = useAuth((s) => s.setAuth);
  const nav = useNavigate();
  const loc = useLocation() as { state?: { from?: string } };
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true); setErr(null);
    try {
      const r = await api<{ access_token: string; user: User }>("/api/auth/login", { method: "POST", json: { email, password } });
      setAuth(r.access_token, r.user);
      nav(loc.state?.from ?? "/studio", { replace: true });
    } catch (e2) {
      setErr(errorText(e2));
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="login">
      <div className="hero">
        <div>
          <div style={{ letterSpacing: ".24em", fontWeight: 700, color: "#fff" }}>WINFIN</div>
          <div style={{ fontSize: 34, lineHeight: 1.35, color: "#fff", fontWeight: 600 }}>Ojji</div>
          <div style={{ textTransform: "uppercase", letterSpacing: ".1em", fontSize: 12, color: "#8fa3c2" }}>AI Voice Intelligence</div>
        </div>
        <div style={{ maxWidth: 460, lineHeight: 1.6 }}>
          Multilingual AI voice assistant for loan conversations in Kannada, Gujarati, Hindi, Marathi and English —
          with consent checks, source-linked extraction, deterministic EMI tools and a hash-chained audit trail.
          <div style={{ marginTop: 14, fontSize: 12, color: "#8fa3c2" }}>
            Ojji always discloses that it is an AI. Demo products and lenders are fictional.
          </div>
        </div>
        <div style={{ fontSize: 11, color: "#6f86a8" }}>Winfin Technologies</div>
      </div>
      <form className="form" onSubmit={submit}>
        <h2 style={{ margin: 0, fontSize: 20 }}>Sign in</h2>
        <FormField>
          <FormFieldLabel>Email</FormFieldLabel>
          <Input value={email} inputProps={{ autoComplete: "username", "aria-label": "Email" }} onChange={(e) => setEmail((e.target as HTMLInputElement).value)} />
        </FormField>
        <FormField>
          <FormFieldLabel>Password</FormFieldLabel>
          <Input value={password} inputProps={{ type: "password", autoComplete: "current-password", "aria-label": "Password" }} onChange={(e) => setPassword((e.target as HTMLInputElement).value)} />
        </FormField>
        {err && <div className="notice err">{err}</div>}
        <Button sentiment="accented" type="submit" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</Button>
        <div className="muted" style={{ fontSize: 11.5 }}>
          Demo roles: admin, supervisor, operator, compliance, viewer @winfin.demo. The demo password is set by
          DEMO_PASSWORD (see README). Change it before any shared deployment.
        </div>
      </form>
    </div>
  );
}
