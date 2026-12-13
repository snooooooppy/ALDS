import { useCallback, useEffect, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { DatasetCard } from '@/modules/datasets/DatasetCard';
import { getDatasets, updateTemperatures, type DatasetStatusResponse } from '@/services/api';
import { ErrorState, LoadingState } from '@/shared/components/AsyncState';
import { useToast } from '@/shared/hooks/useToast';

function TemperatureEditor({
  workspace,
  zones,
  setZones,
}: {
  workspace: string;
  zones: string[];
  setZones: (values: string[]) => void;
}) {
  const { showToast } = useToast();
  const [editing, setEditing] = useState<string | null>(null);
  const [value, setValue] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  function edit(zone: string | null) {
    setEditing(zone);
    setValue(zone ?? '');
    setError('');
  }
  async function save(next: string[]) {
    setBusy(true);
    setError('');
    try {
      setZones(await updateTemperatures(zones, next, workspace));
      edit(null);
      showToast('温区已保存，请重新下载模板并运行模拟', 'success');
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="card">
      <h2>
        适用温区 <span className="pill">{zones.length} 个</span>
      </h2>
      <p className="hint">
        供应商报价、箱型规格和订单共用此字典。选择温区可修改范围，已被使用的温区需先解除引用。
      </p>
      <div className="row">
        {zones.map((zone) => (
          <button
            type="button"
            className={editing === zone ? 'btn primary sm' : 'btn sm'}
            aria-pressed={editing === zone}
            disabled={busy}
            key={zone}
            onClick={() => edit(zone)}
          >
            {zone}
          </button>
        ))}
      </div>
      <form
        className="form-row"
        style={{ marginTop: 16 }}
        onSubmit={(event) => {
          event.preventDefault();
          if (!busy && value.trim())
            void save(editing ? zones.map((t) => (t === editing ? value : t)) : [...zones, value]);
        }}
      >
        <label className="field">
          <span className="field__label">{editing ? '修改温区' : '新增温区'}</span>
          <input
            className="input"
            required
            placeholder="例如 5-15℃ 或 -30至-20℃"
            disabled={busy}
            value={value}
            onChange={(e) => setValue(e.target.value)}
          />
        </label>
        <button className="btn primary" disabled={busy || !value.trim() || value === editing}>
          {editing ? '保存修改' : '添加温区'}
        </button>
        {editing && (
          <>
            <button type="button" className="btn" disabled={busy} onClick={() => edit(null)}>
              取消
            </button>
            <button
              type="button"
              className="btn"
              disabled={busy || zones.length === 1}
              onClick={() => {
                if (window.confirm('确认删除温区 ' + editing + '？'))
                  void save(zones.filter((t) => t !== editing));
              }}
            >
              删除温区
            </button>
          </>
        )}
      </form>
      {error && (
        <div role="alert" className="notice notice--warn">
          {error}
        </div>
      )}
    </section>
  );
}

export function MasterDataPage() {
  const { showToast } = useToast();
  const [data, setData] = useState<DatasetStatusResponse | null>(null);
  const [zones, setZones] = useState<string[]>([]);
  const [error, setError] = useState('');
  const refresh = useCallback(async () => {
    try {
      const status = await getDatasets();
      setZones(status.temperatures);
      setData(status);
      setError('');
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }, []);
  useEffect(() => {
    void refresh();
  }, [refresh]);
  const { hash } = useLocation();
  useEffect(() => {
    if (data && hash) document.getElementById(hash.slice(1))?.scrollIntoView({ block: 'center' });
  }, [data, hash]);
  if (error) return <ErrorState message={error} onRetry={() => void refresh()} />;
  if (!data) return <LoadingState />;
  return (
    <section>
      <header className="top">
        <div>
          <h1>主数据维护</h1>
          <p>管理温区、供应商报价、箱型规格、产品尺寸和装箱数量限制。保存后需重新模拟。</p>
        </div>
        <Link className="btn" to="/data-preparation">
          返回数据准备
        </Link>
      </header>
      <div className={data.sample_mode ? 'notice notice--warn' : 'notice'}>
        {data.sample_mode
          ? '示例模式 · 本页修改仅在当前示例中生效。维护正式数据前，请先返回数据准备并退出示例。'
          : '正式数据 · 保存到本机。导入文件会替换该类全部记录，单条维护请使用新增或在线查看。'}
      </div>
      <TemperatureEditor
        key={data.workspace_id}
        workspace={data.workspace_id}
        zones={zones}
        setZones={setZones}
      />
      <section className="card">
        <h2>业务数据</h2>
        <div className="grid2">
          {data.datasets.map((status) => (
            <DatasetCard
              key={data.workspace_id + status.kind}
              workspace={data.workspace_id}
              status={status}
              sampleMode={data.sample_mode}
              notify={showToast}
              onChanged={() => void refresh()}
            />
          ))}
        </div>
      </section>
    </section>
  );
}
