import type { ReactNode } from 'react';
import type { components } from '@/services/generated/api-types';

export type StatusKind = components['schemas']['StatusKind'];

type StatusBadgeProps = {
  kind: StatusKind;
  children: ReactNode;
};

export function StatusBadge({ kind, children }: StatusBadgeProps) {
  const tone = kind === 'default' ? '' : kind;
  return <span className={`tag${tone ? ` ${tone}` : ''}`}>{children}</span>;
}
