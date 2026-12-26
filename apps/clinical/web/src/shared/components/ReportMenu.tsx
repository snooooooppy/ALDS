import { DownOutlined } from '@ant-design/icons';
import { Dropdown } from 'antd';
import { reportUrl } from '@/services/api';
import { useDownload } from '@/shared/hooks/useDownload';

const choices = [
  ['zip', '全部下载 ZIP'],
  ['simulation', '模拟与比价结果'],
  ['appointment', '供应商发运预约单'],
  ['remaining', '剩余订单'],
] as const;

export function ReportMenu({ id, files }: { id: string; files?: string[] }) {
  const { busy, save } = useDownload();
  if (files?.length === 0) return null;
  const available = files ?? ['simulation', 'appointment'];
  return (
    <Dropdown
      autoFocus
      disabled={busy}
      trigger={['click']}
      menu={{
        items: choices
          .filter(([key]) => key === 'zip' || available.includes(key))
          .map(([key, label]) => ({
            key,
            label,
            onClick: () => void save(reportUrl(id, key)),
          })),
      }}
    >
      <button
        type="button"
        className="plain report-menu"
        aria-haspopup="menu"
        aria-busy={busy}
        disabled={busy}
      >
        {busy ? '正在下载' : '下载文件'} <DownOutlined aria-hidden />
      </button>
    </Dropdown>
  );
}
