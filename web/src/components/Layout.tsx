import { useQueryClient } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { NavLink, useNavigate } from "react-router-dom";
import { Account, api } from "../api";
import Icon from "./Icon";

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
      <a className="skip-link" href="#main">
        跳到主要内容
      </a>
      <header className="topbar">
        <div className="topbar-inner">
          <NavLink className="brand" to="/" end aria-label="ALDS 发运工作台首页">
            <span className="brand-mark" aria-hidden="true">
              A
            </span>
            <span className="brand-word">ALDS</span>
            <span className="brand-sub">临床冷链发运</span>
          </NavLink>
          <nav className="nav" aria-label="主导航">
            <NavLink to="/" end>
              工作台
            </NavLink>
            <NavLink to="/batches">批次</NavLink>
            {account.role === "admin" && <NavLink to="/audit">审计</NavLink>}
            {account.role === "admin" && <NavLink to="/accounts">账号</NavLink>}
          </nav>
          <div className="account">
            <span className="account-name">{account.username}</span>
            <span className={`role role--${account.role}`}>
              {account.role === "admin" ? "管理员" : "业务员"}
            </span>
            <button className="btn btn--ghost btn--sm" onClick={logout}>
              <Icon name="logout" size={15} />
              退出
            </button>
          </div>
        </div>
      </header>
      <main className="main" id="main" tabIndex={-1}>
        {children}
      </main>
    </div>
  );
}
