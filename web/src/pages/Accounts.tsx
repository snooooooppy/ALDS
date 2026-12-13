import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { Account, api } from "../api";

export default function Accounts() {
  const queryClient = useQueryClient();
  const accounts = useQuery({ queryKey: ["accounts"], queryFn: api.accounts });
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState("operator");
  const [error, setError] = useState("");
  const [resetTarget, setResetTarget] = useState<Account | null>(null);
  const [newPassword, setNewPassword] = useState("");
  const [resetError, setResetError] = useState("");
  const [resetBusy, setResetBusy] = useState(false);
  const modalRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!resetTarget) return;
    const previouslyFocused = document.activeElement as HTMLElement | null;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setResetTarget(null);
        return;
      }
      if (event.key !== "Tab" || !modalRef.current) return;
      const focusables = Array.from(
        modalRef.current.querySelectorAll<HTMLElement>(
          'a[href], button:not(:disabled), input:not(:disabled), select:not(:disabled)',
        ),
      ).filter((element) => element.offsetParent !== null);
      if (!focusables.length) return;
      const first = focusables[0];
      const last = focusables[focusables.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    };
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = previousOverflow;
      previouslyFocused?.focus();
    };
  }, [resetTarget]);

  async function refresh() {
    await queryClient.invalidateQueries({ queryKey: ["accounts"] });
  }

  async function create(event: FormEvent) {
    event.preventDefault();
    setError("");
    try {
      await api.createAccount({ username: username.trim(), password, role });
      setUsername("");
      setPassword("");
      await refresh();
    } catch (exc) {
      setError((exc as Error).message);
    }
  }

  async function toggle(account: Account) {
    setError("");
    try {
      await api.updateAccount(account.id, {
        status: account.status === "disabled" ? "active" : "disabled",
      });
      await refresh();
    } catch (exc) {
      setError((exc as Error).message);
    }
  }

  function openReset(account: Account) {
    setResetError("");
    setNewPassword("");
    setResetTarget(account);
  }

  async function submitReset(event: FormEvent) {
    event.preventDefault();
    if (!resetTarget) return;
    setResetBusy(true);
    setResetError("");
    try {
      await api.updateAccount(resetTarget.id, { password: newPassword });
      await refresh();
      setResetTarget(null);
    } catch (exc) {
      setResetError((exc as Error).message);
    } finally {
      setResetBusy(false);
    }
  }

  const rows = accounts.data?.accounts ?? [];

  return (
    <>
      <header className="page-head">
        <div>
          <p className="eyebrow">ALDS · 账号</p>
          <h1>账号</h1>
          <p className="lede">停用账号或重置口令会立即撤销该账号的全部会话。</p>
        </div>
        <div className="page-head-meta">
          <span className="head-stat">
            <span className="head-stat-value">{rows.length}</span>
            <span className="head-stat-label">账号总数</span>
          </span>
        </div>
      </header>

      {error && (
        <p className="banner banner--error" role="alert">
          {error}
        </p>
      )}

      <section className="panel">
        <div className="panel-head">
          <div>
            <h2>创建账号</h2>
            <p className="panel-sub">初始口令至少 8 位，创建后由本人首次登录使用。</p>
          </div>
        </div>
        <form className="form-row" onSubmit={create}>
          <label className="field field--inline" htmlFor="new-username">
            <span className="field-label">用户名</span>
            <input
              id="new-username"
              value={username}
              onChange={(event) => setUsername(event.target.value)}
              autoComplete="off"
              required
            />
          </label>
          <label className="field field--inline" htmlFor="new-password">
            <span className="field-label">初始口令</span>
            <input
              id="new-password"
              type="password"
              placeholder="至少 8 位"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              autoComplete="new-password"
              required
            />
          </label>
          <label className="field field--inline" htmlFor="new-role">
            <span className="field-label">角色</span>
            <select
              id="new-role"
              value={role}
              onChange={(event) => setRole(event.target.value)}
            >
              <option value="operator">业务员</option>
              <option value="admin">管理员</option>
            </select>
          </label>
          <button className="btn btn--primary" type="submit">
            创建账号
          </button>
        </form>

        <div className="table-wrap table-wrap--spaced">
          <table className="data-table">
            <caption className="sr-only">账号列表</caption>
            <thead>
              <tr>
                <th>ID</th>
                <th>用户名</th>
                <th>角色</th>
                <th>状态</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((account) => (
                <tr key={account.id}>
                  <td className="mono cell-muted">{account.id}</td>
                  <td className="cell-strong">{account.username}</td>
                  <td>{account.role === "admin" ? "管理员" : "业务员"}</td>
                  <td>
                    <span className={`status ${account.status === "disabled" ? "status--bad" : "status--ok"}`}>
                      {account.status === "disabled" ? "已停用" : "可用"}
                    </span>
                  </td>
                  <td className="actions">
                    <button className="btn btn--link btn--sm" onClick={() => toggle(account)}>
                      {account.status === "disabled" ? "启用" : "停用"}
                    </button>
                    <button
                      className="btn btn--link btn--sm"
                      onClick={() => openReset(account)}
                    >
                      重置口令
                    </button>
                  </td>
                </tr>
              ))}
              {accounts.data && !rows.length && (
                <tr>
                  <td colSpan={5}>
                    <div className="empty empty--inline">
                      <p className="empty-title">还没有账号</p>
                      <p className="empty-text">使用上方表单创建第一个账号。</p>
                    </div>
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>

      {resetTarget && (
        <div className="modal-backdrop" onClick={() => setResetTarget(null)}>
          <div
            ref={modalRef}
            className="modal modal--narrow"
            role="dialog"
            aria-modal="true"
            aria-labelledby="reset-title"
            onClick={(event) => event.stopPropagation()}
          >
            <div className="modal-head">
              <div>
                <p className="eyebrow">ALDS · 账号</p>
                <h2 id="reset-title">重置口令</h2>
                <p className="panel-sub">{resetTarget.username}</p>
              </div>
              <button
                className="btn btn--ghost btn--sm"
                onClick={() => setResetTarget(null)}
              >
                关闭
              </button>
            </div>
            <form onSubmit={submitReset}>
              <label className="field">
                <span className="field-label">新口令</span>
                <input
                  type="password"
                  value={newPassword}
                  onChange={(event) => setNewPassword(event.target.value)}
                  autoComplete="new-password"
                  minLength={8}
                  required
                  autoFocus
                />
                <span className="field-help">
                  至少 8 位；保存后该账号的现有会话全部失效。
                </span>
              </label>
              {resetError && (
                <p className="banner banner--error" role="alert">
                  {resetError}
                </p>
              )}
              <div className="panel-actions">
                <button
                  type="button"
                  className="btn btn--ghost"
                  onClick={() => setResetTarget(null)}
                >
                  取消
                </button>
                <button
                  type="submit"
                  className="btn btn--primary"
                  disabled={resetBusy}
                >
                  {resetBusy ? "保存中…" : "保存新口令"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </>
  );
}
