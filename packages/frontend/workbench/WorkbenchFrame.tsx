import type { ReactNode } from 'react';

type Props = {
  title: string;
  className: string;
  brand: ReactNode;
  navigation?: ReactNode;
  indicator?: ReactNode;
  portalLabel?: ReactNode;
  actions?: ReactNode;
  notice?: ReactNode;
  wide?: boolean;
  children: ReactNode;
};

export function WorkbenchFrame({
  title,
  className,
  brand,
  navigation,
  indicator,
  portalLabel,
  actions,
  notice,
  wide,
  children,
}: Props) {
  return (
    <div className={className}>
      <title>{title}</title>
      <header className="dispatch-header">
        <div className="dispatch-bar">
          {brand}
          {navigation && <nav aria-label="操作流程">{navigation}</nav>}
          {indicator}
          <a className="hub-return" href="/" title="返回应用门户" aria-label="返回应用门户">
            {portalLabel ?? '返回应用门户'}
          </a>
          {actions}
        </div>
      </header>
      {notice}
      <main className={'dispatch-main' + (wide ? ' wide' : '')}>{children}</main>
    </div>
  );
}
