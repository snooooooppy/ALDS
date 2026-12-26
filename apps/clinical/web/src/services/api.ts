import { API_PREFIX, request, LONG_TIMEOUT_MS, account, selection } from '@/services/httpClient';
import type { components } from '@/services/generated/api-types';

const SIMULATION_TIMEOUT_MS = 300_000;
type Schemas = components['schemas'];

export type DatasetStatus = Schemas['DatasetStatus'];
export type DatasetStatusResponse = Schemas['DatasetStatusResponse'];
export type DatasetPreview = Schemas['DatasetPreview'];
export type ImportResult = Schemas['ImportResult'];
export type OrderRow = Schemas['OrderDraftRow'];
export type OrderListResponse = Schemas['OrderListResponse'];
export type OrderImportResult = Schemas['OrderImportResult'];
export type PreferencesResponse = Schemas['PreferencesResponse'];
export type SimulationResponse = Schemas['SimulationResponse'];
export type CalculationSettings = Schemas['CalculationSettings'];
export type SimulationParameters = Schemas['SimulationParameters'];
export type OrderResult = Schemas['OrderResult'];
export type SegmentResult = Schemas['SegmentResult'];
export type AdjustmentResult = Schemas['AdjustmentResult'];
export type SegmentAdjustment = Schemas['SegmentAdjustment'];
export type ValidationResult = Schemas['ValidationResult'];
export type CommitResult = Schemas['CommitResult'];
export type CostSummary = Schemas['CostSummary'];

const workspaceHeaders = (id: string) => ({ 'X-ALDS-Workspace': id });
export async function getDatasets(): Promise<DatasetStatusResponse> {
  const data = await request<DatasetStatusResponse>(API_PREFIX + '/datasets');
  if (!data.workspace_id || !data.order_summary || !Array.isArray(data.suppliers))
    throw new Error('当前服务版本较旧，请先导出需保留的结果，重启 ALDS 后刷新页面。');
  if (account.id) {
    selection.workspace = data.workspace_id;
    selection.master = data.master_revision || '';
    selection.revision = data.order_summary.revision;
  }
  return data;
}

export function importDataset(
  kind: string,
  files: File[],
  workspace: string,
): Promise<ImportResult> {
  const form = new FormData();
  for (const file of files) {
    form.append('files', file);
  }
  return request<ImportResult>(`${API_PREFIX}/datasets/${kind}/import`, {
    method: 'POST',
    headers: workspaceHeaders(workspace),
    body: form,
  });
}

export function previewDataset(kind: string, offset = 0) {
  return request<DatasetPreview>(`${API_PREFIX}/datasets/${kind}/preview?offset=${offset}`);
}

export function editDataset(
  preview: DatasetPreview,
  index: number,
  offset: number,
  values: string[],
  workspace: string,
) {
  return request<void>(`${API_PREFIX}/datasets/${preview.kind}/rows/${offset + index}`, {
    method: 'PATCH',
    headers: workspaceHeaders(workspace),
    body: {
      before: preview.rows[index].slice(0, values.length),
      values,
      expected_version: preview.version,
    },
  });
}

export const datasetExportUrl = (kind: DatasetStatus['kind']) =>
  `${API_PREFIX}/datasets/${kind}/export`;
export const getTemperatures = () => request<string[]>(API_PREFIX + '/datasets/temperatures');
export const updateTemperatures = (before: string[], values: string[], workspace: string) =>
  request<string[]>(API_PREFIX + '/datasets/temperatures', {
    method: 'PUT',
    headers: workspaceHeaders(workspace),
    body: { before, values },
  });
export const addDatasetRow = (status: DatasetStatus, values: string[], workspace: string) =>
  request<void>(API_PREFIX + '/datasets/' + status.kind + '/rows', {
    method: 'POST',
    headers: workspaceHeaders(workspace),
    body: { values, expected_version: status.version },
  });
export const deleteDatasetRow = (
  preview: DatasetPreview,
  index: number,
  offset: number,
  workspace: string,
) =>
  request<void>(API_PREFIX + '/datasets/' + preview.kind + '/rows/' + (offset + index), {
    method: 'DELETE',
    headers: workspaceHeaders(workspace),
    body: {
      before: preview.rows[index].slice(
        0,
        preview.columns.filter((c) => !c.includes('自动')).length,
      ),
      expected_version: preview.version,
    },
  });
export const validateDatasets = (origin: string) =>
  request<string[]>(API_PREFIX + '/datasets/validate?origin=' + encodeURIComponent(origin), {
    method: 'POST',
  });

export function clearDataset(kind: string, workspace: string): Promise<void> {
  return request<void>(`${API_PREFIX}/datasets/${kind}`, {
    method: 'DELETE',
    headers: workspaceHeaders(workspace),
  });
}

export function templateUrl(kind: string): string {
  return `${API_PREFIX}/templates/${kind}`;
}

export function getOrders(): Promise<OrderListResponse> {
  return request<OrderListResponse>(API_PREFIX + '/orders');
}

export function importOrders(
  file: File,
  sheet?: string,
  origin?: string,
  suppliers?: string[],
): Promise<OrderImportResult> {
  const form = new FormData();
  form.append('file', file);
  const query = new URLSearchParams();
  if (sheet) query.set('sheet', sheet);
  if (origin) query.set('origin', origin);
  for (const supplier of suppliers ?? []) query.append('supplier', supplier);
  return request<OrderImportResult>(
    API_PREFIX + '/orders/import' + (query.size ? '?' + query : ''),
    { method: 'POST', body: form },
  );
}

export function loadSampleOrders(): Promise<OrderImportResult> {
  return request<OrderImportResult>(API_PREFIX + '/orders/sample', { method: 'POST' });
}

export function exitSample(): Promise<OrderListResponse> {
  return request<OrderListResponse>(API_PREFIX + '/orders/sample', { method: 'DELETE' });
}

export function orderTemplateUrl(): string {
  return API_PREFIX + '/orders/template';
}

export async function saveOrders(
  rows: OrderRow[],
  revision?: number,
  origin?: string,
  suppliers?: string[],
): Promise<OrderListResponse> {
  const saved = await request<OrderListResponse>(API_PREFIX + '/orders', {
    method: 'PUT',
    body: { rows, revision, origin, suppliers },
  });
  selection.revision = saved.revision;
  return saved;
}

export function getPreferences(): Promise<PreferencesResponse> {
  return request<PreferencesResponse>(API_PREFIX + '/preferences');
}

export function savePreferences(hidden: string[]): Promise<PreferencesResponse> {
  return request<PreferencesResponse>(API_PREFIX + '/preferences', {
    method: 'PUT',
    body: { hidden_order_columns: hidden },
  });
}

export function createSimulation(
  parameters: Pick<SimulationParameters, 'suppliers' | 'default_origin_city'>,
): Promise<SimulationResponse> {
  return request<SimulationResponse>(API_PREFIX + '/simulations', {
    timeoutMs: SIMULATION_TIMEOUT_MS,
    method: 'POST',
    body: { parameters },
  });
}

export function getSimulation(simulationId: string): Promise<SimulationResponse> {
  return request<SimulationResponse>(
    `${API_PREFIX}/simulations/${encodeURIComponent(simulationId)}`,
  );
}

export type AdjustmentBody = Pick<
  Schemas['AdjustmentRequest'],
  'draft_id' | 'expected_revision' | 'segments'
> &
  Partial<Pick<Schemas['AdjustmentRequest'], 'supplier_id'>>;

function orderPath(simulationId: string, orderId: string): string {
  return `${API_PREFIX}/simulations/${simulationId}/orders/${encodeURIComponent(orderId)}`;
}

export function previewAdjustment(
  simulationId: string,
  orderId: string,
  body: AdjustmentBody,
): Promise<AdjustmentResult> {
  return request<AdjustmentResult>(`${orderPath(simulationId, orderId)}/preview?persist=true`, {
    method: 'POST',
    body,
  });
}

export function discardAdjustment(
  simulationId: string,
  orderId: string,
  body: Schemas['DiscardRequest'],
): Promise<AdjustmentResult> {
  return request<AdjustmentResult>(`${orderPath(simulationId, orderId)}/discard`, {
    method: 'POST',
    body,
  });
}

export function saveAdjustment(
  simulationId: string,
  orderId: string,
  body: AdjustmentBody,
): Promise<AdjustmentResult> {
  return request<AdjustmentResult>(orderPath(simulationId, orderId), {
    method: 'PATCH',
    body,
  });
}

export function validateSimulation(simulationId: string): Promise<ValidationResult> {
  return request<ValidationResult>(`${API_PREFIX}/simulations/${simulationId}/validation`);
}

export function commitSimulation(simulationId: string): Promise<CommitResult> {
  return request<CommitResult>(`${API_PREFIX}/simulations/${simulationId}/commit`, {
    method: 'POST',
  });
}

export function exportUrl(simulationId: string, kind: 'simulation' | 'appointment'): string {
  return `${API_PREFIX}/simulations/${simulationId}/exports/${kind}`;
}

export function shutdownApplication(): Promise<{ status: string }> {
  return request<{ status: string }>(API_PREFIX + '/shutdown', { method: 'POST' });
}

export type PackingBin = Schemas['PackingBinDetail'];
export type PackingItem = Schemas['PackingPlacement'];
export type PackingPlan = Schemas['PackingPlanSummary'];
const jobs = API_PREFIX + '/packing-jobs/';
export const packingApi = {
  start: (sid: string, order: OrderResult, deep: boolean) =>
    request<Schemas['PackingJobCreated']>(
      orderPath(sid, order.order_id) +
        `/packing-jobs?revision=${order.revision}&deep=${deep}` +
        (order.draft_id ? '&draft_id=' + encodeURIComponent(order.draft_id) : ''),
      { method: 'POST' },
    ),
  cancel: (id: string) => request<void>(jobs + id, { method: 'DELETE' }),
  status: (id: string) => request<Schemas['PackingJobStatus']>(jobs + id),
  plans: (id: string) => request<PackingPlan[]>(jobs + id + '/plans'),
  original: (id: string, plan: string, signal: AbortSignal) =>
    request<PackingBin[]>(jobs + id + '/plans/' + plan + '/original', { signal }),
  bin: (id: string, plan: string, bin: string, signal?: AbortSignal, stage = 0) =>
    request<PackingBin>(
      jobs + id + '/plans/' + plan + '/bins/' + bin + (stage ? '?stage=' + stage : ''),
      {
        signal,
        timeoutMs: 40000,
      },
    ),
};

export type Shipment = Schemas['ShipmentSummary'];
export function shipment(sid: string, orders: OrderResult[], confirm = false, version = 0) {
  return request<Shipment>(API_PREFIX + '/simulations/' + sid + '/shipment?confirm=' + confirm, {
    method: 'POST',
    headers: confirm ? { 'Idempotency-Key': sid } : {},
    body: {
      revisions: Object.fromEntries(orders.map((o) => [o.order_id, o.revision])),
      selection_version: version,
      draft_id: orders.find((order) => order.draft_id)?.draft_id,
    },
    timeoutMs: LONG_TIMEOUT_MS,
  });
}
export async function reports(before: string | null, signal: AbortSignal) {
  const query = before ? '?before=' + encodeURIComponent(before) : '';
  const { data, headers } = await request<{ data: Shipment[]; headers: Headers }>(
    API_PREFIX + '/reports' + query,
    { signal, responseType: 'jsonWithHeaders' },
  );
  return { batches: data, next: headers.get('X-Reports-Before') };
}
export const reportUrl = (sid: string, kind: 'appointment' | 'simulation' | 'remaining' | 'zip') =>
  API_PREFIX + '/reports/' + sid + '/' + kind;
export const restoreRecommendation = (sid: string, o: OrderResult) =>
  request<AdjustmentResult>(
    orderPath(sid, o.order_id) +
      '/recalculate?confirm_reset=true&revision=' +
      o.revision +
      (o.draft_id ? '&draft_id=' + encodeURIComponent(o.draft_id) : ''),
    {
      method: 'POST',
      timeoutMs: SIMULATION_TIMEOUT_MS,
    },
  );

export type OrderIssue = Schemas['OrderIssue'];
export type ReviewLine = Schemas['ReviewLine'];
export function exportReview(rows: ReviewLine[], origin: string, suppliers: string[]) {
  return request<Blob>(API_PREFIX + '/datasets/review/export', {
    method: 'POST',
    body: { rows, origin, suppliers },
    responseType: 'blob',
    timeoutMs: LONG_TIMEOUT_MS,
  });
}
export function reviewOrders(
  rows: ReviewLine[],
  origin: string,
  suppliers: string[],
  signal?: AbortSignal,
) {
  return request<OrderIssue[]>(API_PREFIX + '/datasets/review', {
    method: 'POST',
    body: { rows, origin, suppliers },
    signal,
  });
}

export type DimensionItem = Schemas['DimensionItem'];
export async function saveDimensions(update: Schemas['DimensionUpdate'], workspace: string) {
  const saved = await request<OrderListResponse>(API_PREFIX + '/orders/dimensions', {
    method: 'PUT',
    body: update,
    headers: { 'X-ALDS-Workspace': workspace },
  });
  selection.revision = saved.revision;
  if (account.id && update.action === 'publish') await getDatasets();
  return saved;
}
