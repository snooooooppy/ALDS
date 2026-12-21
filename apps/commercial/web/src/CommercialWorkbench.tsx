import { lazy, Suspense, useState, useRef, type ReactNode } from 'react';
import {
  AppstoreOutlined,
  DatabaseOutlined,
  FileExcelOutlined,
  HistoryOutlined,
  InfoCircleOutlined,
  ProfileOutlined,
  RightOutlined,
  TruckOutlined,
  FileSearchOutlined,
  ArrowRightOutlined,
  EditOutlined,
  LockOutlined,
  PlusOutlined,
  ExperimentOutlined,
} from '@ant-design/icons';
import { WorkbenchFrame } from '@alds/workbench/layout';
import { DispatchScene } from '@alds/workbench/illustrations';
import { DownloadLink } from '@alds/workbench/download';
import { PackingLoader } from '@alds/workbench/loading';
import type { Version } from './Dispatch';
import example from './examples/cartons.xlsx?url';

const PalletPreview = lazy(() => import('./PalletPreview'));
const CartonPreview = lazy(() => import('./CartonPreview'));

const tabs = [
  { label: '发运批次', Icon: ProfileOutlined },
  { label: '主数据', Icon: DatabaseOutlined },
  { label: '历史版本', Icon: HistoryOutlined },
];

type FrameProps = {
  children: ReactNode;
  tab?: string;
  title?: string;
  subtitle?: string;
  active?: boolean;
  demo?: boolean;
  busy?: boolean;
  changed?: boolean;
  onTab?: (tab: string) => void;
  onNew?: () => void;
  onDemo?: () => void;
};

export function CommercialWorkbench({
  children,
  tab = '发运批次',
  title = '商业化物流智能助手',
  subtitle = '导入发运订单，核对完整外箱数，比较冷链车与温控箱运费。',
  active,
  demo,
  busy,
  changed,
  onTab,
  onNew,
  onDemo,
}: FrameProps) {
  return (
    <WorkbenchFrame
      title="ALDS 商业化物流智能助手"
      className="commercial"
      wide={active}
      brand={
        <div className="dispatch-brand">
          <strong>AL</strong>
          <div>
            <b>
              ALDS<span> Commercial Logistics</span>
            </b>
            <small>商业化物流工作台</small>
          </div>
        </div>
      }
      navigation={tabs.map(({ label, Icon }) => (
        <button
          key={label}
          disabled={!onTab || busy}
          aria-pressed={tab === label}
          onClick={() => onTab?.(label)}
        >
          <Icon aria-hidden />
          {label}
        </button>
      ))}
      indicator={demo && <span className="demo-flag">示例模式</span>}
      portalLabel={
        <>
          <AppstoreOutlined aria-hidden />
          <span>应用门户</span>
        </>
      }
      actions={
        <>
          {onDemo && (
            <button className="text-action nav-demo" disabled={busy} onClick={onDemo}>
              <ExperimentOutlined aria-hidden />
              载入示例
            </button>
          )}
          {onNew && (
            <button
              className="plain new-batch"
              aria-label="＋ 新建批次"
              disabled={changed || busy}
              onClick={onNew}
            >
              <PlusOutlined aria-hidden />
              新建批次
            </button>
          )}
        </>
      }
    >
      <div className="intro">
        <div>
          <h1>{title}</h1>
          <p>{subtitle}</p>
        </div>
        <DispatchScene />
      </div>
      {children}
    </WorkbenchFrame>
  );
}

export function Examples() {
  const [guide, showGuide] = useState(false);
  const [preview, setPreview] = useState<'carton' | 'pallet' | null>(null);
  const opener = useRef<HTMLButtonElement | null>(null);
  const close = () => {
    setPreview(null);
    opener.current?.focus({ preventScroll: true });
  };
  return (
    <section className="panel examples">
      <div className="bar-title">
        <h2>独立演示</h2>
        <button
          className="text-action"
          aria-expanded={guide}
          aria-controls="route-guide"
          onClick={() => showGuide(!guide)}
        >
          <InfoCircleOutlined aria-hidden />
          拼车规则
        </button>
      </div>
      <p>可单独体验，不会写入发运批次。</p>
      <figure className="route-guide" id="route-guide" hidden={!guide}>
        <figcaption>同省跨市拼车示意</figcaption>
        <ol>
          {['发货仓', '第一站', '第二站', '第三站'].map((stop) => (
            <li key={stop}>{stop}</li>
          ))}
        </ol>
        <p>每车最多停靠三个收货点，同一收货点的多张订单只计一站。</p>
      </figure>
      <div className="side-links">
        <button
          onClick={(e) => {
            opener.current = e.currentTarget;
            setPreview('carton');
          }}
        >
          <FileSearchOutlined aria-hidden />
          <b>预览外箱示例</b>
          <RightOutlined aria-hidden />
        </button>
        <button
          onClick={(e) => {
            opener.current = e.currentTarget;
            setPreview('pallet');
          }}
        >
          <TruckOutlined aria-hidden />
          <b>3D 装车示例</b>
          <RightOutlined aria-hidden />
        </button>
        <DownloadLink href={example} download="商业化物流-完整外箱示例.xlsx">
          <FileExcelOutlined aria-hidden />
          <b>下载示例 Excel</b>
          <ArrowRightOutlined aria-hidden />
        </DownloadLink>
      </div>
      {preview && (
        <Suspense fallback={<PackingLoader className="action-progress" label="正在打开示例…" />}>
          {preview === 'carton' ? (
            <CartonPreview onClose={close} />
          ) : (
            <PalletPreview onClose={close} />
          )}
        </Suspense>
      )}
    </section>
  );
}

export function Recent({
  history,
  onView,
  onOpen,
  changed,
}: {
  history: Version[];
  onView: () => void;
  onOpen: (v: Version, readonly: boolean) => void;
  changed: boolean;
}) {
  const recent: Version[] = [];
  for (const version of history) {
    if (!recent.some((v) => v.id === version.id)) recent.push(version);
    if (recent.length === 3) break;
  }
  return (
    <section className="panel recent">
      <div className="bar-title">
        <h2>
          <HistoryOutlined aria-hidden />
          近期发运批次
        </h2>
        <button className="text-action" onClick={onView}>
          查看全部 <ArrowRightOutlined aria-hidden />
        </button>
      </div>
      {recent.length ? (
        <div className="side-links">
          {recent.map((v) => (
            <button key={v.id} disabled={changed} onClick={() => onOpen(v, !!v.confirmed)}>
              {v.confirmed ? <LockOutlined aria-hidden /> : <EditOutlined aria-hidden />}
              <span>
                <b>{v.name}</b>
                <small>
                  {v.day} {v.period} · {v.confirmed ? '已确认' : '草稿'} V{v.revision}
                </small>
              </span>
              <RightOutlined aria-hidden />
            </button>
          ))}
        </div>
      ) : (
        <div className="empty-history">
          <ProfileOutlined aria-hidden />
          <b>暂无发运批次</b>
          <p>保存草稿后，可在这里继续核对。</p>
        </div>
      )}
    </section>
  );
}
