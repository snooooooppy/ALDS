import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { DataPreparationPage } from './DataPreparationPage';

describe('DataPreparationPage', () => {
  it('renders the step title', () => {
    render(<DataPreparationPage />);

    expect(screen.getByRole('heading', { name: '数据准备' })).toBeInTheDocument();
  });
});
