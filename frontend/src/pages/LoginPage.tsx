import { Button } from "primereact/button";
import { InputText } from "primereact/inputtext";
import { Message } from "primereact/message";
import { Password } from "primereact/password";
import { useState } from "react";
import type { FormEvent } from "react";
import { Navigate, useLocation, useNavigate } from "react-router";

import { useAuth } from "../auth/AuthContext";
import { errorText } from "../components/ToastProvider";
import { BrandMark } from "../components/BrandMark";
import { t } from "../i18n";

export function LoginPage() {
  const { user, login, sessionExpired } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [submitted, setSubmitted] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  const from = (location.state as { from?: { pathname: string } } | null)?.from?.pathname;
  if (user) return <Navigate to={from ?? "/chat"} replace />;

  const usernameInvalid = submitted && !username.trim();
  const passwordInvalid = submitted && !password;

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setSubmitted(true);
    if (!username.trim() || !password) return;
    setBusy(true);
    setError(null);
    try {
      await login(username.trim(), password);
      navigate(from ?? "/chat", { replace: true });
    } catch (err) {
      setError(err);
      setPassword("");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="login-page">
      <div className="login-intro">
        <div className="brand">
          <BrandMark size={24} />
          <span className="brand-name">{t("app.name")}</span>
        </div>
        <div className="login-story">
          <div className="login-claim">
            <h1>{t("login.claim")}</h1>
            <p>{t("login.subtitle")}</p>
          </div>
          {/* Esempio statico di risposta con fonte, per mostrare come lavora l'assistente */}
          <div className="login-sample" aria-hidden="true">
            <div className="msg msg-assistant">
              <div className="avatar">
                <BrandMark size={20} />
              </div>
              <div className="msg-body">
                <div className="bubble">
                  {t("login.sampleAnswer")}
                  <span className="cite">1</span>.
                </div>
                <div className="evidence">
                  <div className="evidence-title">{t("chat.sources")}</div>
                  <div className="evidence-doc">
                    <span className="evidence-doc-name">{t("login.sampleDocument")}</span>
                    <span className="source-link">
                      <span className="n">1</span>
                      <span>{t("login.sampleLocation")}</span>
                    </span>
                  </div>
                </div>
              </div>
            </div>
        </div>
        </div>
      </div>
      <div className="login-form-side">
        <form onSubmit={onSubmit} noValidate className="form-grid login-form">
          <h2>{t("login.title")}</h2>
          {sessionExpired && !error && <Message severity="warn" text={t("login.sessionExpired")} />}
          {error !== null && <Message severity="error" text={errorText(error)} />}
          <div className="field">
            <label htmlFor="username">{t("login.username")}</label>
            <InputText
              id="username"
              value={username}
              autoComplete="username"
              autoFocus
              invalid={usernameInvalid}
              aria-describedby={usernameInvalid ? "username-error" : undefined}
              onChange={(e) => setUsername(e.target.value)}
            />
            {usernameInvalid && (
              <small id="username-error" className="field-error">
                {t("login.required")}
              </small>
            )}
          </div>
          <div className="field">
            <label htmlFor="password">{t("login.password")}</label>
            <Password
              inputId="password"
              value={password}
              feedback={false}
              toggleMask
              autoComplete="current-password"
              invalid={passwordInvalid}
              aria-describedby={passwordInvalid ? "password-error" : undefined}
              onChange={(e) => setPassword(e.target.value)}
            />
            {passwordInvalid && (
              <small id="password-error" className="field-error">
                {t("login.required")}
              </small>
            )}
          </div>
          <Button type="submit" label={t("login.submit")} icon="pi pi-sign-in" loading={busy} />
        </form>
      </div>
    </div>
  );
}
