import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { StatusBadge } from './StatusBadge';

describe('StatusBadge', () => {
  it('renders the status text with the kind class', () => {
    render(<StatusBadge kind="ok">完整</StatusBadge>);

    const badge = screen.getByText('完整');
    expect(badge).toHaveClass('status-badge', 'status-badge--ok');
  });
});
