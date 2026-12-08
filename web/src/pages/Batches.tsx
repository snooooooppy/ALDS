import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "../api";

export default function Batches() {
  const batches = useQuery({ queryKey: ["batches"], queryFn: api.batches });

  return (
    <section className="panel">
      <div className="panel-head">
        <h1>批次</h1>
        <span className="muted">点击打开可查看当前修订并继续处理</span>
      </div>
      {batches.isLoading && <p className="muted">读取中…</p>}
      {batches.isError && <div className="banner error">{(batches.error as Error).message}</div>}
      {batches.data && (
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>批次</th>
                <th>创建人</th>
                <th>创建时间</th>
                <th>状态</th>
                <th>引擎 / 规则</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {batches.data.batches.map((batch) => (
                <tr key={batch.id}>
                  <td>#{batch.id}</td>
                  <td>{batch.created_by_name}</td>
                  <td className="mono">{batch.created_at.slice(0, 19)}</td>
                  <td>{batch.status === "open" ? "进行中" : batch.status}</td>
                  <td className="mono">
                    {batch.engine_version} / {batch.rule_version}
                  </td>
                  <td>
                    <Link className="link" to={`/?batch=${batch.id}`}>
                      打开
                    </Link>
                  </td>
                </tr>
              ))}
              {!batches.data.batches.length && (
                <tr>
                  <td colSpan={6} className="muted">
                    还没有批次。
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
