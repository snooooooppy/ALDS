import { Modal } from 'antd';
import { reasonCounts, ticketChanges, type Ticket, type Review } from './reviewIssues';
export function confirmReview(before: Ticket[], after: Review) {
  const changes = ticketChanges(before, after.eligible);
  const changed = changes.added.length + changes.removed.length > 0;
  if (!after.deferred.length && !changed) return Promise.resolve(true);
  return new Promise<boolean>((resolve) => {
    Modal.confirm({
      title:
        '共 ' +
        after.total +
        ' 票，' +
        after.eligible.length +
        ' 票可测算，' +
        after.deferred.length +
        ' 票暂缓',
      content: (
        <div className="review-decision">
          {changed && (
            <div>
              <b>可测算清单已变化，请重新核对</b>
              {!!changes.removed.length && <p>本次移除 {changes.removed.join('、')}</p>}
              {!!changes.added.length && <p>本次新增 {changes.added.join('、')}</p>}
            </div>
          )}
          {after.deferred.length > 0 && (
            <>
              <p>暂缓整票，本次不计费、不进入预约单。</p>
              <ul>
                {reasonCounts(after.deferred).map(([reason, n]) => (
                  <li key={reason}>
                    {reason} · {n} 票
                  </li>
                ))}
              </ul>
            </>
          )}
          <p>首次测算成功后，订单和发运配置将锁定。</p>
        </div>
      ),
      width: 495,
      centered: true,
      okText: '继续测算 ' + after.eligible.length + ' 票',
      cancelText: '返回处理',
      focusable: { autoFocusButton: 'cancel' },
      onOk: () => resolve(true),
      onCancel: () => resolve(false),
    });
  });
}
