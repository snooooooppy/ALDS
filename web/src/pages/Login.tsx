import { useState, type FormEvent } from "react";
import { api } from "../api";

const STEPS = ["数据准备", "参数设置", "模拟结果", "校验与导出"];

export default function Login({ onSuccess }: { onSuccess: () => void }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      await api.login(username.trim(), password);
      onSuccess();
    } catch (exc) {
      setError((exc as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="login">
      <section className="login-intro">
        <div className="login-intro-body">
          <div className="brand brand--inverse">
            <span className="brand-mark" aria-hidden="true">
              A
            </span>
            <span className="brand-word">ALDS</span>
            <span className="brand-sub">临床冷链发运</span>
          </div>
          <h1>临床冷链发运工作台</h1>
          <p className="login-lead">
            从订单与报价到逐票方案、放行与预约单。一次模拟绑定订单、报价、主数据、参数与规则版本。
          </p>
          <ol className="login-steps" aria-label="处理流程">
            {STEPS.map((label, index) => (
              <li key={label}>
                <span className="login-step-no">{String(index + 1).padStart(2, "0")}</span>
                <span>{label}</span>
              </li>
            ))}
          </ol>
          <p className="login-foot">
            批次冻结解析后的输入；每次人工修改生成不可变修订，页面、成本汇总与两类 Excel 读同一份快照。
          </p>
        </div>
        <svg
          className="login-trace"
          viewBox="0 0 720 180"
          preserveAspectRatio="none"
          aria-hidden="true"
          focusable="false"
        >
          <path
            d="M0 142C86 142 118 62 208 62s116 78 208 78 126-96 214-96 74 34 90 34"
            fill="none"
            stroke="currentColor"
            strokeWidth="1"
          />
          <circle cx="208" cy="62" r="3" fill="currentColor" />
          <circle cx="416" cy="140" r="3" fill="currentColor" />
          <circle cx="630" cy="44" r="3" fill="currentColor" />
        </svg>
      </section>

      <section className="login-form-wrap">
        <form className="login-card" onSubmit={submit}>
          <div className="login-form-head">
            <h2>登录</h2>
            <p>使用管理员分配的账号进入工作台。</p>
          </div>
          <label className="field">
            <span className="field-label">用户名</span>
            <input
              value={username}
              onChange={(event) => setUsername(event.target.value)}
              autoComplete="username"
              required
            />
          </label>
          <label className="field">
            <span className="field-label">口令</span>
            <input
              type="password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              autoComplete="current-password"
              required
            />
          </label>
          {error && (
            <p className="banner banner--error" role="alert">
              {error}
            </p>
          )}
          <button className="btn btn--primary btn--block" type="submit" disabled={busy}>
            {busy ? "登录中…" : "登录"}
          </button>
          <p className="login-note">内网系统 · 账号由管理员创建</p>
        </form>
      </section>
    </div>
  );
}
