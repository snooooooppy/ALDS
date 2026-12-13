import { Component, type ReactNode } from 'react';
import { Modal } from '@/shared/components/Modal';

type Props = { children: ReactNode; onClose: () => void };

export class PreviewBoundary extends Component<Props, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  render() {
    if (!this.state.failed) return this.props.children;
    return (
      <Modal title="3D 预览暂时无法显示" onClose={this.props.onClose}>
        <p>模拟结果仍可查看。请关闭窗口后重新打开预览。</p>
        <p>如果仍然失败，请先保存修改，再刷新工作台。</p>
      </Modal>
    );
  }
}
