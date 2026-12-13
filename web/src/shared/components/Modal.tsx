import { Modal as AntModal } from 'antd';
import type { ReactNode } from 'react';

type ModalProps = {
  title: string;
  onClose: () => void;
  children: ReactNode;
  footer?: ReactNode;
};

export function Modal({ title, onClose, children, footer }: ModalProps) {
  return (
    <AntModal
      open
      width={760}
      title={title}
      footer={footer ?? null}
      onCancel={onClose}
      styles={{ body: { maxHeight: '68dvh', overflow: 'auto' } }}
    >
      {children}
    </AntModal>
  );
}
