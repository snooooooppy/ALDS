import { useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { api } from "../api";

export default function Audit() {
  const [action, setAction] = useState("");
  const [actor, setActor] = useState("");
  const [objectType, setObjectType] = useState("");

  const params = useMemo(() => {
    const result: Record<string, string> = { limit: "200" };
    if (action.trim()) result.action = action.trim();
    if (actor.trim()) result.actor = actor.trim();
    if (objectType.trim()) result.object_type = objectType.trim();
    return result;
  }, [action, actor, objectType]);

  const events = useQuery({
    queryKey: ["audit", params],
    queryFn: () => api.audit(params),
  });
  const rows = events.data?.events ?? [];

  return (
    <>
      <header className="page-head">
        <div>
          <p className="eyebrow">ALDS · 审计</p>
          <h1>审计</h1>
          <p className="lede">记录登录、导入、批次、改票、放行与导出，追加写入，不随页面修改。</p>
        </div>
        <div className="page-head-meta">
          <span className="head-stat">
            <span className="head-stat-value">{rows.length}</span>
            <span className="head-stat-label">当前结果</span>
          </span>
        </div>
      </header>

      <section className="panel">
        <div className="filter-bar">
          <label className="field field--inline">
            <span className="field-label">动作</span>
            <input
              placeholder="如 order.update"
              value={action}
              onChange={(event) => setAction(event.target.value)}
            />
          </label>
          <label className="field field--inline">
            <span className="field-label">操作者 ID</span>
            <input
              placeholder="如 3"
              inputMode="numeric"
              value={actor}
              onChange={(event) => setActor(event.target.value)}
            />
          </label>
          <label className="field field--inline">
            <span className="field-label">对象类型</span>
            <input
              placeholder="如 batch"
              value={objectType}
              onChange={(event) => setObjectType(event.target.value)}
            />
          </label>
        </div>

        {events.isError && (
          <p className="banner banner--error" role="alert">
            {(events.error as Error).message}
          </p>
        )}
        {events.isLoading && <p className="panel-note">读取审计记录…</p>}

        {events.data && (
          <div className="table-wrap">
            <table className="data-table data-table--compact">
              <caption className="sr-only">审计事件</caption>
              <thead>
                <tr>
                  <th>时间</th>
                  <th>操作者</th>
                  <th>动作</th>
                  <th>对象</th>
                  <th>原因</th>
                  <th>前后值</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((event) => {
                  const diff = JSON.stringify({ before: event.before, after: event.after });
                  return (
                    <tr key={event.id}>
                      <td className="mono cell-muted">{event.at.slice(0, 19)}</td>
                      <td className="mono">{event.actor}</td>
                      <td>
                        <code className="code">{event.action}</code>
                      </td>
                      <td>
                        <code className="code">
                          {event.object_type}:{event.object_id}
                        </code>
                      </td>
                      <td>{event.reason ?? "—"}</td>
                      <td>
                        <code className="code code--diff" title={diff}>
                          {diff}
                        </code>
                      </td>
                    </tr>
                  );
                })}
                {!rows.length && (
                  <tr>
                    <td colSpan={6}>
                      <div className="empty empty--inline">
                        <p className="empty-title">没有匹配的审计记录</p>
                        <p className="empty-text">调整上方筛选条件后再试。</p>
                      </div>
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  );
}
