import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Navigate, Route, Routes } from "react-router-dom";
import { ApiError, api } from "./api";
import Layout from "./components/Layout";
import Accounts from "./pages/Accounts";
import Audit from "./pages/Audit";
import Batches from "./pages/Batches";
import Login from "./pages/Login";
import Workbench from "./pages/Workbench";

export default function App() {
  const queryClient = useQueryClient();
  const me = useQuery({ queryKey: ["me"], queryFn: api.me });

  if (me.isLoading) return <div className="boot">加载中…</div>;
  if (me.isError) {
    if (me.error instanceof ApiError && me.error.status === 401) {
      return <Login onSuccess={() => queryClient.invalidateQueries({ queryKey: ["me"] })} />;
    }
    return <div className="boot error">{(me.error as Error).message}</div>;
  }

  if (!me.data) return <div className="boot">加载中…</div>;
  const account = me.data.account;
  const admin = account.role === "admin";
  return (
    <Layout account={account}>
      <Routes>
        <Route path="/" element={<Workbench />} />
        <Route path="/batches" element={<Batches />} />
        <Route path="/audit" element={admin ? <Audit /> : <Navigate to="/" replace />} />
        <Route path="/accounts" element={admin ? <Accounts /> : <Navigate to="/" replace />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Layout>
  );
}
