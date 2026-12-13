import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "../api";
import Icon from "../components/Icon";

export default function Batches() {
  const batches = useQuery({ queryKey: ["batches"], queryFn: api.batches });
  const list = batches.data?.batches ?? [];
  const open = list.filter((batch) => batch.status === "open").length;

  return (
    <>
      <header className="page-head">
        <div>
          <p className="eyebrow">ALDS · 批次</p>
          <h1>批次</h1>
          <p className="lede">打开批次可查看当前修订并继续处理，历史修订按原快照复核。</p>
        </div>
        <div className="page-head-meta">
          <span className="head-stat">
            <span className="head-stat-value">{list.length}</span>
            <span className="head-stat-label">总批次</span>
          </span>
          <span className="head-stat">
            <span className="head-stat-value">{open}</span>
            <span className="head-stat-label">进行中</span>
          </span>
          <Link className="btn btn--primary" to="/">
            新建批次
            <Icon name="arrow" size={15} />
          </Link>
        </div>
      </header>

      <section className="panel">
        {batches.isLoading && <p className="panel-note">读取批次…</p>}
        {batches.isError && (
          <p className="banner banner--error" role="alert">
            {(batches.error as Error).message}
          </p>
        )}
        {batches.data && (
          <div className="table-wrap">
            <table className="data-table">
              <caption className="sr-only">批次列表</caption>
              <thead>
                <tr>
                  <th>批次</th>
                  <th>创建人</th>
                  <th>创建时间</th>
                  <th>状态</th>
                  <th>引擎 / 规则</th>
                  <th aria-label="操作" />
                </tr>
              </thead>
              <tbody>
                {list.map((batch) => (
                  <tr key={batch.id}>
                    <td>
                      <span className="cell-strong mono">#{batch.id}</span>
                    </td>
                    <td>{batch.created_by_name}</td>
                    <td className="mono cell-muted">{batch.created_at.slice(0, 19)}</td>
                    <td>
                      <span className={`status ${batch.status === "open" ? "status--ok" : "status--idle"}`}>
                        {batch.status === "open" ? "进行中" : batch.status}
                      </span>
                    </td>
                    <td className="mono cell-muted">
                      {batch.engine_version} / {batch.rule_version}
                    </td>
                    <td className="cell-action">
                      <Link className="link-arrow" to={`/?batch=${batch.id}`}>
                        打开
                        <Icon name="arrow" size={14} />
                      </Link>
                    </td>
                  </tr>
                ))}
                {!list.length && (
                  <tr>
                    <td colSpan={6}>
                      <div className="empty">
                        <span className="empty-icon">
                          <Icon name="doc" size={20} />
                        </span>
                        <p className="empty-title">还没有批次</p>
                        <p className="empty-text">从工作台导入数据并运行第一次模拟。</p>
                        <Link className="btn btn--secondary btn--sm" to="/">
                          去工作台
                        </Link>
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
