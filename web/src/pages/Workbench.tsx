import { useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { useSearchParams } from "react-router-dom";
import {
  ApiError,
  api,
  downloadBlob,
  yuan,
  type BatchPayload,
  type DatasetVersion,
  type OrderComparison,
  type Proposal,
} from "../api";

interface KindSpec {
  key: string;
  label: string;
  hint: string;
  multi?: boolean;
  reference?: boolean;
}

const KINDS: KindSpec[] = [
  { key: "orders", label: "待分析订单信息", hint: "35 列订单模板" },
  { key: "quotes", label: "供应商报价", hint: "可多选多家供应商", multi: true },
  { key: "geo", label: "箱型规格", hint: "8 列模板" },
  { key: "pv", label: "产品体积主数据", hint: "10 列模板" },
  { key: "cap", label: "产品&箱型适配矩阵", hint: "5 列，兼容旧 4 列" },
  { key: "region", label: "区域字典", hint: "参考数据", reference: true },
  { key: "zones", label: "业务温区字典", hint: "参考数据", reference: true },
  { key: "allowed_boxes", label: "温区允许箱型", hint: "参考数据", reference: true },
  { key: "volume_map", label: "体积档映射", hint: "参考数据", reference: true },
];

const STEPS = ["数据准备", "参数设置", "模拟结果", "校验与导出"];

export default function Workbench() {
  const [search] = useSearchParams();
  const [step, setStep] = useState(1);
  const [batch, setBatch] = useState<BatchPayload | null>(null);
  const [quoteSelection, setQuoteSelection] = useState<number[] | null>(null);
  const [alpha, setAlpha] = useState("0.80");
  const [origin, setOrigin] = useState("苏州");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const queryClient = useQueryClient();

  const datasetQueries = useQueries({
    queries: KINDS.map((kind) => ({
      queryKey: ["datasets", kind.key],
      queryFn: () => api.datasets(kind.key),
    })),
  });

  const versions = useMemo(() => {
    const map: Record<string, DatasetVersion[]> = {};
    KINDS.forEach((kind, index) => {
      map[kind.key] = datasetQueries[index].data?.versions ?? [];
    });
    return map;
  }, [datasetQueries]);

  const selectedIds = (kind: KindSpec): number[] => {
    const list = versions[kind.key] ?? [];
    if (!list.length) return [];
    if (kind.multi && quoteSelection) return quoteSelection;
    return [list[0].id];
  };

  const ready = KINDS.every((kind) => selectedIds(kind).length > 0);

  useEffect(() => {
    const id = search.get("batch");
    if (!id) return;
    setBusy(true);
    api
      .getBatch(Number(id))
      .then((payload) => {
        setBatch(payload);
        setStep(3);
      })
      .catch((exc) => setError((exc as Error).message))
      .finally(() => setBusy(false));
  }, [search]);

  async function upload(kind: KindSpec, file: File) {
    setError("");
    try {
      const result = await api.upload(kind.key, file);
      await queryClient.invalidateQueries({ queryKey: ["datasets", kind.key] });
      if (kind.multi) {
        const current = quoteSelection ?? (versions[kind.key]?.[0] ? [versions[kind.key][0].id] : []);
        setQuoteSelection([...new Set([...current, result.id])]);
      }
    } catch (exc) {
      setError((exc as Error).message);
    }
  }

  function toggleQuote(id: number) {
    const current = quoteSelection ?? (versions.quotes?.[0] ? [versions.quotes[0].id] : []);
    setQuoteSelection(
      current.includes(id) ? current.filter((item) => item !== id) : [...current, id],
    );
  }

  async function runBatch() {
    setError("");
    const ids: Record<string, number | number[]> = {};
    for (const kind of KINDS) {
      const selected = selectedIds(kind);
      if (!selected.length) {
        setError(`请先导入：${kind.label}`);
        return;
      }
      ids[kind.key] = kind.multi ? selected : selected[0];
    }
    setBusy(true);
    try {
      const payload = await api.createBatch({
        dataset_version_ids: ids,
        alpha,
        origin_city: origin.trim(),
      });
      setBatch(payload);
      setStep(3);
    } catch (exc) {
      setError((exc as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="workbench">
      <div className="page-head">
        <div>
          <h1>发运工作台</h1>
          <p className="muted">
            {batch
              ? `批次 #${batch.batch_id} · 当前修订 R${batch.revision_no}（${batch.revision_kind === "released" ? "已放行" : "草稿"}）`
              : "数据准备 → 参数设置 → 模拟结果 → 校验与导出"}
          </p>
        </div>
      </div>

      <ol className="stepper">
        {STEPS.map((label, index) => {
          const number = index + 1;
          const disabled = number >= 3 && !batch;
          return (
            <li key={label} className={step === number ? "active" : step > number ? "done" : ""}>
              <button disabled={disabled} onClick={() => setStep(number)}>
                <span className="step-no">{number}</span>
                {label}
              </button>
            </li>
          );
        })}
      </ol>

      {error && <div className="banner error">{error}</div>}

      {step === 1 && (
        <section className="panel">
          <div className="panel-head">
            <h2>数据准备</h2>
            <span className="muted">上传后会生成不可变数据版本；参考数据只需首次导入</span>
          </div>
          <div className="dataset-grid">
            {KINDS.map((kind) => (
              <DatasetCard
                key={kind.key}
                kind={kind}
                versions={versions[kind.key] ?? []}
                loading={datasetQueries[KINDS.indexOf(kind)].isLoading}
                selected={selectedIds(kind)}
                onUpload={(file) => upload(kind, file)}
                onToggle={kind.multi ? toggleQuote : undefined}
              />
            ))}
          </div>
          <div className="panel-actions">
            <button className="primary" disabled={!ready} onClick={() => setStep(2)}>
              下一步：参数设置
            </button>
            {!ready && <span className="muted">请为每类数据至少导入一个版本</span>}
          </div>
        </section>
      )}

      {step === 2 && (
        <section className="panel narrow">
          <div className="panel-head">
            <h2>参数设置</h2>
            <span className="muted">参数只影响新批次，不会改动历史批次</span>
          </div>
          <label className="field">
            容积折减系数 α
            <input value={alpha} onChange={(event) => setAlpha(event.target.value)} />
            <span className="muted">0 &lt; α ≤ 1，默认 0.80</span>
          </label>
          <label className="field">
            默认起点城市
            <input value={origin} onChange={(event) => setOrigin(event.target.value)} />
          </label>
          <div className="panel-actions">
            <button className="ghost" onClick={() => setStep(1)}>
              上一步
            </button>
            <button className="primary" disabled={busy} onClick={runBatch}>
              {busy ? "模拟中…" : "运行模拟"}
            </button>
          </div>
        </section>
      )}

      {step === 3 && batch && (
        <ResultView payload={batch} onChange={setBatch} onNext={() => setStep(4)} />
      )}

      {step === 4 && batch && (
        <ExportView payload={batch} onChange={setBatch} onBack={() => setStep(3)} />
      )}
    </div>
  );
}

function DatasetCard({
  kind,
  versions,
  loading,
  selected,
  onUpload,
  onToggle,
}: {
  kind: KindSpec;
  versions: DatasetVersion[];
  loading: boolean;
  selected: number[];
  onUpload: (file: File) => void;
  onToggle?: (id: number) => void;
}) {
  const latest = versions[0];
  return (
    <article className={`dataset-card ${kind.reference ? "reference" : ""}`}>
      <header>
        <h3>{kind.label}</h3>
        <span className="tag">{kind.reference ? "参考" : "业务"}</span>
      </header>
      <p className="muted">{kind.hint}</p>
      {loading ? (
        <p className="muted">读取中…</p>
      ) : latest ? (
        <p className="version-line">
          最新 v{latest.id} · {latest.rows} 行
        </p>
      ) : (
        <p className="version-line missing">尚未导入</p>
      )}
      {kind.multi && versions.length > 0 && (
        <div className="version-list">
          {versions.slice(0, 6).map((version) => (
            <label key={version.id}>
              <input
                type="checkbox"
                checked={selected.includes(version.id)}
                onChange={() => onToggle?.(version.id)}
              />
              v{version.id} · {version.rows} 行 · {version.sha256.slice(0, 8)}
            </label>
          ))}
        </div>
      )}
      <label className="upload">
        <input
          type="file"
          accept=".csv,.xlsx"
          onChange={(event) => {
            const file = event.target.files?.[0];
            if (file) onUpload(file);
            event.target.value = "";
          }}
        />
        上传文件
      </label>
    </article>
  );
}

function ResultView({
  payload,
  onChange,
  onNext,
}: {
  payload: BatchPayload;
  onChange: (payload: BatchPayload) => void;
  onNext: () => void;
}) {
  const [openId, setOpenId] = useState<string | null>(null);
  const result = payload.result;
  const summary = result.cost_summary;
  const comparison = openId
    ? result.comparisons.find((item) => item.order_id === openId) ?? null
    : null;

  return (
    <>
      <section className="tiles">
        <Tile label="最优选择成本" value={yuan(summary.best_cents)} />
        <Tile label="当前方案成本" value={yuan(summary.current_cents)} />
        <Tile label="最差选择成本" value={yuan(summary.worst_cents)} />
        <Tile label="当前与最优差额" value={yuan(summary.gap_cents)} />
        <Tile label="覆盖票数" value={`${summary.covered}/${summary.total}`} />
        <Tile label="无可用方案" value={String(summary.no_plan)} />
      </section>

      <section className="panel">
        <div className="panel-head">
          <h2>逐票处理</h2>
          <span className="muted">
            供应商 {result.supplier_ids.join("、") || "—"} · 引擎 {result.engine_version}
          </span>
        </div>
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>订单号</th>
                <th>选中供应商</th>
                <th className="num">整票金额（元）</th>
                <th>状态</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              {result.comparisons.map((item) => {
                const selected = item.proposals.find(
                  (proposal) => proposal.supplier_id === item.selected_supplier_id,
                );
                return (
                  <tr key={item.order_id}>
                    <td className="mono">{item.order_id}</td>
                    <td>{item.selected_supplier_id ?? "—"}</td>
                    <td className="num">{yuan(selected?.total_cents)}</td>
                    <td>
                      <StatusBadge comparison={item} proposal={selected} />
                    </td>
                    <td>
                      <button className="link" onClick={() => setOpenId(item.order_id)}>
                        处理
                      </button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <div className="panel-actions">
          <button className="primary" onClick={onNext}>
            下一步：校验与导出
          </button>
        </div>
      </section>

      {comparison && (
        <OrderPanel
          payload={payload}
          comparison={comparison}
          onChange={onChange}
          onClose={() => setOpenId(null)}
        />
      )}
    </>
  );
}

function StatusBadge({
  comparison,
  proposal,
}: {
  comparison: OrderComparison;
  proposal?: Proposal;
}) {
  if (comparison.blocked) return <span className="badge bad">红级阻断</span>;
  if (proposal?.manual_quote?.released) {
    return <span className="badge info">人工指定·已计入</span>;
  }
  if (!proposal) return <span className="badge warn">无可用方案</span>;
  if (proposal.complete) return <span className="badge ok">完整</span>;
  return <span className="badge warn">异常·未计入成本</span>;
}

function Tile({ label, value }: { label: string; value: string }) {
  return (
    <div className="tile">
      <span className="tile-label">{label}</span>
      <span className="tile-value">{value}</span>
    </div>
  );
}

function OrderPanel({
  payload,
  comparison,
  onChange,
  onClose,
}: {
  payload: BatchPayload;
  comparison: OrderComparison;
  onChange: (payload: BatchPayload) => void;
  onClose: () => void;
}) {
  const selected = comparison.proposals.find(
    (proposal) => proposal.supplier_id === comparison.selected_supplier_id,
  );
  const [boxes, setBoxes] = useState<Record<string, { box: string; n: string }>>({});
  const [manual, setManual] = useState<
    Record<string, { box: string; n: string; price: string }>
  >({});
  const [reason, setReason] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    const next: Record<string, { box: string; n: string }> = {};
    selected?.segments.forEach((item) => {
      const part = item.parts[0];
      next[item.segment.unit_id] = {
        box: part?.box_id ?? "",
        n: String(part?.n_boxes ?? 1),
      };
    });
    setBoxes(next);
  }, [selected?.segments]);

  useEffect(() => {
    const next: Record<string, { box: string; n: string; price: string }> = {};
    comparison.segments.forEach((segment) => {
      const priced = selected?.segments.find(
        (item) => item.segment.unit_id === segment.unit_id,
      );
      const part = priced?.parts[0];
      next[segment.unit_id] = {
        box: part?.box_id ?? "",
        n: String(part?.n_boxes ?? 1),
        price: "",
      };
    });
    setManual(next);
  }, [comparison.segments, selected?.segments]);

  async function commit(changes: unknown, commitReason?: string) {
    setBusy(true);
    setError("");
    try {
      const version = payload.order_versions[comparison.order_id] ?? 1;
      const next = await api.save(payload.batch_id, comparison.order_id, {
        changes,
        expected_order_version: version,
        mutation_id: crypto.randomUUID(),
        reason: commitReason,
      });
      onChange(next);
    } catch (exc) {
      if (exc instanceof ApiError && exc.status === 409) {
        setError("该订单已被他人修改，请刷新批次后重试。");
      } else {
        setError((exc as Error).message);
      }
    } finally {
      setBusy(false);
    }
  }

  async function saveBoxes() {
    const segments = Object.entries(boxes).map(([unit_id, value]) => ({
      unit_id,
      box_id: value.box,
      n_boxes: Number(value.n),
    }));
    await commit({ segments }, reason || undefined);
  }

  async function saveManual() {
    if (!reason.trim()) {
      setError("人工补价或放行必须填写原因。");
      return;
    }
    const segments = comparison.segments.map((segment) => {
      const value = manual[segment.unit_id];
      const row: Record<string, unknown> = {
        unit_id: segment.unit_id,
        box_id: value?.box ?? "",
        n_boxes: Number(value?.n ?? 1),
      };
      if (value?.price) row.unit_price = value.price;
      return row;
    });
    await commit({ manual: { segments, supplier_id: comparison.selected_supplier_id } }, reason);
  }

  return (
    <div className="drawer-backdrop" onClick={onClose}>
      <aside className="drawer" onClick={(event) => event.stopPropagation()}>
        <header className="drawer-head">
          <div>
            <h2>订单处理</h2>
            <p className="mono">{comparison.order_id}</p>
          </div>
          <button className="ghost" onClick={onClose}>
            关闭
          </button>
        </header>

        {error && <div className="banner error">{error}</div>}

        <section>
          <h3>供应商方案</h3>
          <table className="data-table compact">
            <thead>
              <tr>
                <th>供应商</th>
                <th className="num">金额（元）</th>
                <th>状态</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {comparison.proposals.map((proposal) => (
                <tr key={proposal.supplier_id}>
                  <td>
                    {proposal.supplier_id}
                    {proposal.is_recommended && <span className="tag">推荐</span>}
                  </td>
                  <td className="num">{yuan(proposal.total_cents)}</td>
                  <td>{proposal.complete ? "完整" : "不完整"}</td>
                  <td>
                    <button
                      className="link"
                      disabled={busy || proposal.is_selected}
                      onClick={() => commit({ selected_supplier: proposal.supplier_id })}
                    >
                      {proposal.is_selected ? "当前" : "选用"}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>

        <section>
          <h3>逐段改箱</h3>
          <div className="form-grid">
            {selected?.segments.map((item) => (
              <div className="row-edit" key={item.segment.unit_id}>
                <span className="mono">{item.segment.zone_label}</span>
                <input
                  placeholder="箱型编码"
                  value={boxes[item.segment.unit_id]?.box ?? ""}
                  onChange={(event) =>
                    setBoxes({
                      ...boxes,
                      [item.segment.unit_id]: {
                        box: event.target.value,
                        n: boxes[item.segment.unit_id]?.n ?? "1",
                      },
                    })
                  }
                />
                <input
                  type="number"
                  min={1}
                  value={boxes[item.segment.unit_id]?.n ?? "1"}
                  onChange={(event) =>
                    setBoxes({
                      ...boxes,
                      [item.segment.unit_id]: {
                        box: boxes[item.segment.unit_id]?.box ?? "",
                        n: event.target.value,
                      },
                    })
                  }
                />
              </div>
            ))}
            {!selected?.segments.length && <p className="muted">当前方案没有可调整的温区段</p>}
          </div>
          <button className="secondary" disabled={busy} onClick={saveBoxes}>
            保存改箱
          </button>
        </section>

        <section>
          <h3>人工指定 / 人工填写单价</h3>
          <div className="form-grid">
            {comparison.segments.map((segment) => (
              <div className="row-edit" key={segment.unit_id}>
                <span className="mono">{segment.zone_label}</span>
                <input
                  placeholder="箱型编码"
                  value={manual[segment.unit_id]?.box ?? ""}
                  onChange={(event) =>
                    setManual({
                      ...manual,
                      [segment.unit_id]: {
                        box: event.target.value,
                        n: manual[segment.unit_id]?.n ?? "1",
                        price: manual[segment.unit_id]?.price ?? "",
                      },
                    })
                  }
                />
                <input
                  type="number"
                  min={1}
                  value={manual[segment.unit_id]?.n ?? "1"}
                  onChange={(event) =>
                    setManual({
                      ...manual,
                      [segment.unit_id]: {
                        box: manual[segment.unit_id]?.box ?? "",
                        n: event.target.value,
                        price: manual[segment.unit_id]?.price ?? "",
                      },
                    })
                  }
                />
                <input
                  placeholder="单价（可空）"
                  value={manual[segment.unit_id]?.price ?? ""}
                  onChange={(event) =>
                    setManual({
                      ...manual,
                      [segment.unit_id]: {
                        box: manual[segment.unit_id]?.box ?? "",
                        n: manual[segment.unit_id]?.n ?? "1",
                        price: event.target.value,
                      },
                    })
                  }
                />
              </div>
            ))}
          </div>
          <label className="field">
            原因（必填）
            <input value={reason} onChange={(event) => setReason(event.target.value)} />
          </label>
          <button className="primary" disabled={busy} onClick={saveManual}>
            保存并放行
          </button>
        </section>
      </aside>
    </div>
  );
}

function ExportView({
  payload,
  onChange,
  onBack,
}: {
  payload: BatchPayload;
  onChange: (payload: BatchPayload) => void;
  onBack: () => void;
}) {
  const [reason, setReason] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const revisions = useQuery({
    queryKey: ["revisions", payload.batch_id],
    queryFn: () => api.revisions(payload.batch_id),
  });

  async function refresh() {
    const fresh = await api.getBatch(payload.batch_id);
    onChange(fresh);
  }

  async function release() {
    if (!reason.trim()) {
      setError("放行必须填写原因。");
      return;
    }
    setBusy(true);
    setError("");
    try {
      await api.release(payload.batch_id, reason.trim());
      await refresh();
      setReason("");
    } catch (exc) {
      setError((exc as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function exportWorkbook(kind: "result" | "appointment") {
    setBusy(true);
    setError("");
    try {
      const blob = await api.exportBatch(payload.batch_id, kind);
      const label = kind === "result" ? "模拟结果" : "预约单";
      downloadBlob(blob, `${label}-${payload.batch_id}-R${payload.revision_no}.xlsx`);
    } catch (exc) {
      setError((exc as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const released = payload.revision_kind === "released";

  return (
    <>
      {error && <div className="banner error">{error}</div>}

      <section className="panel">
        <div className="panel-head">
          <h2>异常内容</h2>
          <span className="muted">共 {payload.result.anomalies.length} 条</span>
        </div>
        {payload.result.anomalies.length === 0 ? (
          <p className="muted">没有异常。</p>
        ) : (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>订单号</th>
                  <th>供应商</th>
                  <th>级别</th>
                  <th>说明</th>
                  <th>建议</th>
                </tr>
              </thead>
              <tbody>
                {payload.result.anomalies.map((anomaly, index) => (
                  <tr key={`${anomaly.order_id}-${index}`}>
                    <td className="mono">{anomaly.order_id}</td>
                    <td>{anomaly.supplier_id}</td>
                    <td>{anomaly.level === "fatal" ? "红级阻断" : "警告"}</td>
                    <td>{anomaly.message}</td>
                    <td>{anomaly.suggestion}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="panel">
        <div className="panel-head">
          <h2>放行与导出</h2>
          <span className="muted">预约单只能从已放行修订导出</span>
        </div>
        <div className="inline-form">
          <input
            placeholder="放行原因"
            value={reason}
            onChange={(event) => setReason(event.target.value)}
          />
          <button className="secondary" disabled={busy} onClick={release}>
            放行当前修订
          </button>
        </div>
        <div className="panel-actions">
          <button className="secondary" disabled={busy} onClick={() => exportWorkbook("result")}>
            导出模拟结果
          </button>
          <button
            className="primary"
            disabled={busy || !released}
            onClick={() => exportWorkbook("appointment")}
          >
            导出预约单
          </button>
          {!released && <span className="muted">先放行当前修订才能导出预约单</span>}
        </div>
      </section>

      <section className="panel">
        <div className="panel-head">
          <h2>修订历史</h2>
        </div>
        <div className="table-wrap">
          <table className="data-table compact">
            <thead>
              <tr>
                <th>修订</th>
                <th>类型</th>
                <th>父修订</th>
                <th>原因</th>
                <th>时间</th>
              </tr>
            </thead>
            <tbody>
              {(revisions.data?.revisions ?? []).map((revision) => (
                <tr key={revision.revision_no}>
                  <td>R{revision.revision_no}</td>
                  <td>{revision.kind === "released" ? "已放行" : "草稿"}</td>
                  <td>{revision.parent_revision_no ?? "—"}</td>
                  <td>{revision.reason ?? "—"}</td>
                  <td className="mono">{revision.created_at.slice(0, 19)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="panel-actions">
          <button className="ghost" onClick={onBack}>
            返回逐票处理
          </button>
        </div>
      </section>
    </>
  );
}

export function Panel({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="panel">
      <div className="panel-head">
        <h2>{title}</h2>
      </div>
      {children}
    </section>
  );
}
