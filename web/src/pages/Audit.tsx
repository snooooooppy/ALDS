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

  return (
    <section className="panel">
      <div className="panel-head">
        <h1>审计</h1>
        <span className="muted">记录登录、导入、批次、改票、放行与导出</span>
      </div>
      <div className="filter-bar">
        <input
          placeholder="动作，如 order.update"
          value={action}
          onChange={(event) => setAction(event.target.value)}
        />
        <input
          placeholder="操作者 ID"
          value={actor}
          onChange={(event) => setActor(event.target.value)}
        />
        <input
          placeholder="对象类型，如 batch"
          value={objectType}
          onChange={(event) => setObjectType(event.target.value)}
        />
      </div>
      {events.isError && <div className="banner error">{(events.error as Error).message}</div>}
      <div className="table-wrap">
        <table className="data-table compact">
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
            {(events.data?.events ?? []).map((event) => (
              <tr key={event.id}>
                <td className="mono">{event.at.slice(0, 19)}</td>
                <td>{event.actor}</td>
                <td className="mono">{event.action}</td>
                <td className="mono">
                  {event.object_type}:{event.object_id}
                </td>
                <td>{event.reason ?? "—"}</td>
                <td className="mono small">
                  {JSON.stringify({ before: event.before, after: event.after })}
                </td>
              </tr>
            ))}
            {events.data && !events.data.events.length && (
              <tr>
                <td colSpan={6} className="muted">
                  没有匹配的审计记录。
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </section>
  );
}
