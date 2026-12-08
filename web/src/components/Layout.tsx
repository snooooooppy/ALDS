import { useQueryClient } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { NavLink, useNavigate } from "react-router-dom";
import { Account, api } from "../api";

export default function Layout({
  account,
  children,
}: {
  account: Account;
  children: ReactNode;
}) {
  const queryClient = useQueryClient();
  const navigate = useNavigate();

  async function logout() {
    await api.logout();
    queryClient.clear();
    navigate("/");
  }

  return (
    <div className="shell">
      <header className="topbar">
        <div className="brand">
          <span className="brand-mark">ALDS</span>
          <span className="brand-sub">冷链发运工作台</span>
        </div>
        <nav className="nav">
          <NavLink to="/" end>
            工作台
          </NavLink>
          <NavLink to="/batches">批次</NavLink>
          {account.role === "admin" && <NavLink to="/audit">审计</NavLink>}
          {account.role === "admin" && <NavLink to="/accounts">账号</NavLink>}
        </nav>
        <div className="account">
          <span className="account-name">{account.username}</span>
          <span className="badge">{account.role === "admin" ? "管理员" : "业务员"}</span>
          <button className="ghost" onClick={logout}>
            退出
          </button>
        </div>
      </header>
      <main className="main">{children}</main>
    </div>
  );
}
