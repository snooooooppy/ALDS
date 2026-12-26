import type { ComponentPropsWithoutRef } from 'react';

type SelectionProps = Omit<ComponentPropsWithoutRef<'input'>, 'type'> & {
  indeterminate?: boolean;
};

/** The owning table defines which rows participate in this selection. */
export function SelectionCell({ indeterminate = false, className = '', ...props }: SelectionProps) {
  return (
    <input
      {...props}
      className={`selection-cell ${className}`}
      type="checkbox"
      ref={(input) => {
        if (input) input.indeterminate = indeterminate;
      }}
    />
  );
}
