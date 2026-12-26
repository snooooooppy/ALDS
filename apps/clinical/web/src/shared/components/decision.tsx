import { Modal } from 'antd';

export function ask(content: string): Promise<boolean> {
  return new Promise((resolve) => {
    Modal.confirm({
      getContainer: () =>
        document.querySelector<HTMLDialogElement>('dialog[open]') ?? document.body,
      title: '确认操作',
      content,
      centered: true,
      okText: '确定',
      cancelText: '取消',
      focusable: { autoFocusButton: 'cancel' },
      onOk: () => resolve(true),
      onCancel: () => resolve(false),
    });
  });
}
export function notice(content: string) {
  Modal.warning({ title: '请检查数据', content, centered: true, okText: '知道了' });
}
