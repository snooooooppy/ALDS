import { Button, Modal } from 'antd';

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
export function chooseImport(content: string): Promise<'new' | 'resume' | 'cancel'> {
  return new Promise((resolve) => {
    const modal = Modal.confirm({
      title: '检测到重复文件',
      content: content + '。继续原批次将保留已有确认记录，独立发运请新建批次。',
      centered: true,
      width: 480,
      okText: '继续原批次',
      cancelText: '取消',
      onOk: () => resolve('resume'),
      onCancel: () => resolve('cancel'),
      footer: (_, { OkBtn, CancelBtn }) => (
        <>
          <CancelBtn />
          <Button
            onClick={() => {
              resolve('new');
              modal.destroy();
            }}
          >
            新建批次
          </Button>
          <OkBtn />
        </>
      ),
    });
  });
}
