import { memo, useEffect, useRef, type ReactNode } from 'react';
import {
  DeleteOutlined,
  FileTextOutlined,
  LeftOutlined,
  PlusOutlined,
  RightOutlined,
} from '@ant-design/icons';
import { DownloadLink } from '@alds/workbench/download';
import { unresolved, type OrderLine as Row } from './orders';

const LineButton = memo(function LineButton({
  number,
  row,
  active,
  select,
}: {
  number: number;
  row: Row;
  active: boolean;
  select: (index: number) => void;
}) {
  const pending = unresolved(row);
  const summary = [row.物料编码 || '未填物料', [row.数量, row.单位].join(''), row.客户]
    .filter(Boolean)
    .join(' · ');
  return (
    <button data-pending={pending} aria-pressed={active} onClick={() => select(number)}>
      <b>
        {number + 1}. {row.Site || '未填 Site'} / {row.原单号 || '未填单号'}
      </b>
      <em>{pending ? '待核对' : '已核对'}</em>
      <small title={summary}>{summary}</small>
    </button>
  );
});

type Props = {
  lines: Row[];
  fields: string[];
  tables: Record<string, Row[]>;
  count: number;
  locked: boolean;
  dirty: boolean;
  issueOnly: boolean;
  filter: (value: boolean) => void;
  index: number;
  select: (index: number) => void;
  changeLines: (next: Row[]) => void;
  updateLine: (fields: Row) => void;
  sourceUrl: (id: string) => string;
  tools: ReactNode;
};

export function OrderReview({
  lines,
  fields,
  tables,
  count,
  locked,
  dirty,
  issueOnly,
  filter,
  index,
  select,
  changeLines,
  updateLine,
  sourceUrl,
  tools,
}: Props) {
  const line = lines[index];
  const list = useRef<HTMLDivElement>(null);
  const numbers = lines
    .map((_, i) => i)
    .filter((i) => !issueOnly || unresolved(lines[i]) || i === index);

  const position = numbers.indexOf(index);
  useEffect(() => {
    // Only scroll the order list. The form should stay put when moving between lines.
    const container = list.current;
    const selected = container?.querySelector('[aria-pressed="true"]');
    if (!container || !selected) return;
    const bounds = container.getBoundingClientRect();
    const rect = selected.getBoundingClientRect();
    container.scrollBy({
      top: Math.min(0, rect.top - bounds.top) + Math.max(0, rect.bottom - bounds.bottom),
      left: Math.min(0, rect.left - bounds.left) + Math.max(0, rect.right - bounds.right),
    });
  }, [index, position]);
  return (
    <>
      <div className="summary">
        <h2>原单明细</h2>
        <span>
          {lines.length} 行明细 · {count} 行待核对
        </span>
        {!locked && <div className="tools">{tools}</div>}
        <label>
          <input
            type="checkbox"
            checked={issueOnly}
            onChange={(e) => {
              filter(e.target.checked);
              if (e.target.checked) select(Math.max(0, lines.findIndex(unresolved)));
            }}
          />{' '}
          仅看待核对
        </label>
      </div>
      <div className="review-area">
        <div className="line-list" ref={list}>
          {numbers.map((i) => (
            <LineButton key={i} number={i} row={lines[i]} active={i === index} select={select} />
          ))}
        </div>
        {line && (
          <div className="editor">
            <div className="editor-head">
              <button
                className="plain"
                aria-label="上一行"
                disabled={position <= 0}
                onClick={() => select(numbers[position - 1])}
              >
                <LeftOutlined aria-hidden />
              </button>
              <b>第 {index + 1} 行</b>
              <button
                className="plain"
                aria-label="下一行"
                disabled={position >= numbers.length - 1}
                onClick={() => select(numbers[position + 1])}
              >
                <RightOutlined aria-hidden />
              </button>
              <div className="source">
                <FileTextOutlined aria-hidden />
                {line.ref ? (
                  <DownloadLink href={sourceUrl(line.ref.split(':')[0])} download>
                    {line.文件}
                  </DownloadLink>
                ) : (
                  '手工录入'
                )}{' '}
                {line.位置}
              </div>
            </div>
            {line.提示 && <p className="problem">{line.提示}</p>}
            {line.原文 && (
              <details open className="original">
                <summary>原始内容</summary>
                <pre>{line.原文}</pre>
              </details>
            )}
            <div className="fields">
              {fields.map((k) => (
                <label key={k}>
                  {k}
                  <input
                    list={'choices-' + k}
                    disabled={locked}
                    value={line[k] ?? ''}
                    onChange={(e) => updateLine({ [k]: e.target.value })}
                  />
                </label>
              ))}
            </div>
            {['Site', '客户', '完整地址', '物料编码', '单位'].map((k) => (
              <datalist key={k} id={'choices-' + k}>
                {(k === '单位'
                  ? ['箱', '盒']
                  : tables[k === 'Site' ? '仓库' : k === '物料编码' ? '产品' : '收货点'].map(
                      (r) => r[k],
                    )
                ).map((s, i) => (
                  <option key={i} value={s} />
                ))}
              </datalist>
            ))}
            {line.问题 ? (
              <p className="problem">{line.问题}</p>
            ) : (
              line.收货点 &&
              !dirty && (
                <p>
                  {line.物理仓} · {line.省份} / {line.城市} · 收货点 {line.收货点} · {line.温区}
                </p>
              )
            )}
            {!locked && (
              <div className="tools">
                <label>
                  <input
                    type="checkbox"
                    checked={line.核对 === '是'}
                    onChange={(e) => updateLine({ 核对: e.target.checked ? '是' : '' })}
                  />{' '}
                  已核对原单与完整外箱数
                </label>
                <button
                  className="plain"
                  disabled={lines.length >= 1000}
                  onClick={() => {
                    select(lines.length);
                    changeLines([
                      ...lines,
                      { ...line, 物料编码: '', 数量: '', 单位: '', 核对: '', 问题: '' },
                    ]);
                  }}
                >
                  <PlusOutlined aria-hidden />
                  补录同单物料
                </button>
                {(!line.ref || lines.filter((r) => r.ref === line.ref).length > 1) && (
                  <button
                    className="plain"
                    onClick={() => {
                      select(0);
                      changeLines(lines.filter((_, i) => i !== index));
                    }}
                  >
                    <DeleteOutlined aria-hidden />
                    移除此行
                  </button>
                )}
              </div>
            )}
          </div>
        )}
      </div>
    </>
  );
}
