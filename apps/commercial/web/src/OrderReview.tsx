import { memo, useEffect, useRef, type ReactNode } from 'react';
import {
  DeleteOutlined,
  FileTextOutlined,
  LeftOutlined,
  PlusOutlined,
  RightOutlined,
} from '@ant-design/icons';
import { DownloadLink } from '@alds/workbench/download';
import { OcrReview, type ReviewAccess } from './OcrReview';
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
  sourceCount: number;
  maxSources: number;
  pendingSources: string[];
  removeSource: (id: string) => void;
  tools: ReactNode;
  ocr?: ReviewAccess;
};

function SourceChanges({
  line,
  fields,
  locked,
  updateLine,
}: Pick<Props, 'fields' | 'locked' | 'updateLine'> & { line: Row }) {
  if (!line.ref) return null;
  if (locked)
    return line.修订差异 ? (
      <div className="source-changes">
        <strong>原单修订记录</strong>
        <span>{line.修订差异}</span>
        <span>原因 {line.修订原因}</span>
        {line.修订时间 && <span>确认时间 {new Date(line.修订时间).toLocaleString()}</span>}
      </div>
    ) : null;
  const manual = line.需物料清单 === '是';
  const changes = fields.flatMap((key) => {
    if (line.提示 && ['物料编码', '数量', '单位'].includes(key)) return [];
    const before = line['原始' + key];
    const after = line[key]?.trim();
    if (before === undefined || before === after) return [];
    const cartons = ['箱', '外箱', '完整外箱'];
    if (key === '单位' && cartons.includes(before) && cartons.includes(after)) return [];
    return [key + ' ' + (before || '空') + ' → ' + (after || '空')];
  });
  if (!manual && !changes.length && !line.需核定箱数 && line.原始Site !== undefined) return null;
  return (
    <div className="source-changes">
      <strong>请对照原件复核差异</strong>
      {changes.length > 0 && <span>{changes.join('，')}</span>}
      {line.需核定箱数 && <span>原单无可靠的合计箱数，请逐项核实完整外箱数。</span>}
      {manual && (
        <label>
          人工物料清单（同一来源共用，编码用逗号分隔）
          <input
            value={line.人工物料清单 ?? ''}
            onChange={(e) => updateLine({ 人工物料清单: e.target.value })}
          />
        </label>
      )}
      <label>
        修订原因
        <input
          value={line.修订原因 ?? ''}
          onChange={(e) => updateLine({ 修订原因: e.target.value })}
        />
      </label>
      <label>
        <input
          type="checkbox"
          checked={line.修订确认 === '是'}
          onChange={(e) => updateLine({ 修订确认: e.target.checked ? '是' : '' })}
        />{' '}
        已核实并确认原单差异
      </label>
    </div>
  );
}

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
  sourceCount,
  maxSources,
  pendingSources,
  removeSource,
  tools,
  ocr,
}: Props) {
  const line = issueOnly && !count ? undefined : lines[index];
  const sourceId = line?.ref?.split(':')[0];
  const preview = line?.OCR证据 && ocr;
  const list = useRef<HTMLDivElement>(null);
  const numbers = lines.map((_, i) => i).filter((i) => !issueOnly || unresolved(lines[i]));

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
          {lines.length} 行明细 · {count} 行待核对 · 来源文件 {sourceCount} / {maxSources}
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
      {issueOnly && !count ? (
        <div className="review-empty" role="status">
          没有待核对的明细
          <button className="plain" onClick={() => filter(false)}>
            查看全部明细
          </button>
        </div>
      ) : (
        <div className="review-area">
          <div className="line-list" ref={list}>
            {numbers.map((i) => (
              <LineButton key={i} number={i} row={lines[i]} active={i === index} select={select} />
            ))}
          </div>
          {line && (
            <div className={preview ? 'editor ocr-edit' : 'editor'}>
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
                  {sourceId?.startsWith('ocr-') ? (
                    line.文件
                  ) : sourceId ? (
                    <DownloadLink href={sourceUrl(sourceId)} download>
                      {line.文件}
                    </DownloadLink>
                  ) : (
                    '手工录入'
                  )}{' '}
                  {line.位置}
                  {!locked && sourceId && pendingSources.includes(sourceId) && (
                    <button className="plain" onClick={() => removeSource(sourceId)}>
                      <DeleteOutlined aria-hidden />
                      移除本文件
                    </button>
                  )}
                </div>
              </div>
              {line.提示 && <p className="problem">{line.提示}</p>}
              {preview && <OcrReview key={line.ref} access={preview} line={line} locked={locked} />}
              {!preview && line.原文 && (
                <details open className="original">
                  <summary>原始内容</summary>
                  <pre>{line.原文}</pre>
                </details>
              )}
              <div className="fields">
                {fields.map((k) => (
                  <label key={k} data-changed={preview ? line[k] !== line['原始' + k] : undefined}>
                    {k}
                    <input
                      aria-label={preview ? k : undefined}
                      list={'choices-' + k}
                      disabled={locked}
                      value={line[k] ?? ''}
                      onChange={(e) => updateLine({ [k]: e.target.value })}
                    />
                    {preview && <small>原值 {line['原始' + k] || '未识别'}</small>}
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
              <SourceChanges line={line} fields={fields} locked={locked} updateLine={updateLine} />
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
              {!locked && !preview && (
                <div className="tools">
                  <label>
                    <input
                      type="checkbox"
                      checked={line.核对 === '是'}
                      onChange={(e) => updateLine({ 核对: e.target.checked ? '是' : '' })}
                    />{' '}
                    已核对原单与完整外箱数
                  </label>
                  {(!line.ref || line.提示) && (
                    <button
                      className="plain"
                      disabled={lines.length >= 1000}
                      onClick={() => {
                        select(lines.length);
                        changeLines([
                          ...lines,
                          {
                            ...line,
                            物料编码: '',
                            数量: '',
                            单位: '',
                            核对: '',
                            核对版本: '',
                            修订原因: '',
                            修订确认: '',
                            修订差异: '',
                            修订时间: '',
                            问题: '',
                          },
                        ]);
                      }}
                    >
                      <PlusOutlined aria-hidden />
                      补录同单物料
                    </button>
                  )}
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
      )}
    </>
  );
}
