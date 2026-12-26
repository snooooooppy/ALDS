import { Modal as AntModal } from 'antd';
import type { ReactNode } from 'react';

type ModalProps = {
  title: string;
  className?: string;
  busy?: boolean;
  onClose: () => void;
  children: ReactNode;
  footer?: ReactNode;
};

export function Modal({ title, onClose, children, footer, className, busy }: ModalProps) {
  return (
    <AntModal
      open
      centered
      width={710}
      className={className}
      closable={!busy}
      keyboard={!busy}
      maskClosable={!busy}
      title={title}
      footer={footer ?? null}
      onCancel={onClose}
      styles={{ body: { maxHeight: '68dvh', overflow: 'auto' } }}
    >
      {children}
    </AntModal>
  );
}
