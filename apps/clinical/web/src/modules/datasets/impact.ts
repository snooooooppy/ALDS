import { request } from '@/services/httpClient';
import type { CalculationSettings } from '@/services/api';
import { url, type Row, type QuoteChanges } from './center';

export type ImpactSource = {
  revision: string;
  workspace: string;
  geo?: Row[];
  quotes?: Row[];
  quote_changes?: QuoteChanges;
};
export type Summary = {
  lost: string[];
  new_warnings: string[];
  excluded: number;
  routes: number;
  blocked: number;
  warnings: string[];
  examples: string[];
};
type Limit = NonNullable<CalculationSettings['rules']>['duration_limit'];
export function checkImpact(
  { workspace, ...data }: ImpactSource,
  limit: Limit,
  signal?: AbortSignal,
) {
  return request<Summary>(url + '/duration-impact', {
    method: 'POST',
    signal,
    headers: { 'X-ALDS-Workspace': workspace },
    body: { ...data, limit },
  });
}
export function impactText(s: Summary) {
  return (
    '排除 ' +
    s.excluded +
    ' 条有效报价，涉及 ' +
    s.routes +
    ' 条线路，其中 ' +
    s.blocked +
    ' 条线路将无可用箱型'
  );
}
