import type { ReactNode } from 'react';
import type { components } from '@/services/generated/api-types';

export type StatusKind = components['schemas']['StatusKind'];

type StatusBadgeProps = {
  kind: StatusKind;
  children: ReactNode;
};

export function StatusBadge({ kind, children }: StatusBadgeProps) {
  return <span className={`status-badge status-badge--${kind}`}>{children}</span>;
}
