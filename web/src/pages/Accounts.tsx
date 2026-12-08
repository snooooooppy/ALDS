import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Account, api } from "../api";

export default function Accounts() {
  const queryClient = useQueryClient();
  const accounts = useQuery({ queryKey: ["accounts"], queryFn: api.accounts });
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState("operator");
  const [error, setError] = useState("");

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

  async function resetPassword(account: Account) {
    const next = window.prompt(`为 ${account.username} 设置新口令（至少 8 位）`);
    if (!next) return;
    setError("");
    try {
      await api.updateAccount(account.id, { password: next });
      await refresh();
    } catch (exc) {
      setError((exc as Error).message);
    }
  }

  return (
    <>
      {error && <div className="banner error">{error}</div>}

      <section className="panel">
        <div className="panel-head">
          <h1>账号</h1>
          <span className="muted">停用账号或重置口令会立即撤销其全部会话</span>
        </div>
        <form className="inline-form" onSubmit={create}>
          <input
            placeholder="用户名"
            value={username}
            onChange={(event) => setUsername(event.target.value)}
            required
          />
          <input
            type="password"
            placeholder="初始口令（至少 8 位）"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            required
          />
          <select value={role} onChange={(event) => setRole(event.target.value)}>
            <option value="operator">业务员</option>
            <option value="admin">管理员</option>
          </select>
          <button className="primary" type="submit">
            创建账号
          </button>
        </form>

        <div className="table-wrap">
          <table className="data-table">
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
              {(accounts.data?.accounts ?? []).map((account) => (
                <tr key={account.id}>
                  <td>{account.id}</td>
                  <td>{account.username}</td>
                  <td>{account.role === "admin" ? "管理员" : "业务员"}</td>
                  <td>
                    <span className={`badge ${account.status === "disabled" ? "bad" : "ok"}`}>
                      {account.status === "disabled" ? "已停用" : "可用"}
                    </span>
                  </td>
                  <td className="actions">
                    <button className="link" onClick={() => toggle(account)}>
                      {account.status === "disabled" ? "启用" : "停用"}
                    </button>
                    <button className="link" onClick={() => resetPassword(account)}>
                      重置口令
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </>
  );
}
