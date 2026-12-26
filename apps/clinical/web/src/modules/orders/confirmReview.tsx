import { Modal } from 'antd';
import { LockOutlined, WarningOutlined } from '@ant-design/icons';
import { reasonCounts, ticketChanges, type Ticket, type Review } from './reviewIssues';
export function confirmReview(before: Ticket[], after: Review) {
  const changes = ticketChanges(before, after.eligible);
  const changed = changes.added.length + changes.removed.length > 0;
  if (!after.deferred.length && !changed) return Promise.resolve(true);
  const reasons = reasonCounts(after.deferred, 'deferred');
  return new Promise<boolean>((resolve) => {
    Modal.confirm({
      className: 'partial-calculation',
      icon: null,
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
              <p>暂缓的整票本次不计费，也不进入预约单。</p>
              <section>
                <strong>
                  <WarningOutlined aria-hidden /> 暂缓原因
                </strong>
                <ul>
                  {reasons.map(([reason, n]) => (
                    <li key={reason}>
                      <span>{reason}</span>
                      <b>{n} 票</b>
                    </li>
                  ))}
                </ul>
                {reasons.reduce((sum, [, count]) => sum + count, 0) > after.deferred.length && (
                  <small>同一票可能涉及多个原因。</small>
                )}
              </section>
            </>
          )}
          <p className="partial-lock">
            <LockOutlined aria-hidden /> 首次测算成功后，订单和发运配置将锁定。
          </p>
        </div>
      ),
      width: 536,
      centered: true,
      okText: '继续测算 ' + after.eligible.length + ' 票',
      cancelText: '返回处理',
      focusable: { autoFocusButton: 'cancel' },
      onOk: () => resolve(true),
      onCancel: () => resolve(false),
    });
  });
}
