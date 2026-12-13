import { request } from '@/services/httpClient';
import type { components } from '@/services/generated/api-types';

type Schemas = components['schemas'];

export type DatasetStatus = Schemas['DatasetStatus'];
export type DatasetStatusResponse = Schemas['DatasetStatusResponse'];
export type DatasetPreview = Schemas['DatasetPreview'];
export type ImportResult = Schemas['ImportResult'];
export type OrderRow = Schemas['OrderRow'];
export type OrderListResponse = Schemas['OrderListResponse'];
export type OrderImportResult = Schemas['OrderImportResult'];
export type PreferencesResponse = Schemas['PreferencesResponse'];
export type SimulationResponse = Schemas['SimulationResponse'];
export type SimulationParameters = Schemas['SimulationParameters'];
export type OrderResult = Schemas['OrderResult'];
export type SegmentResult = Schemas['SegmentResult'];
export type AdjustmentResult = Schemas['AdjustmentResult'];
export type SegmentAdjustment = Schemas['SegmentAdjustment'];
export type BatchMode = Schemas['BatchMode'];
export type BatchItem = Schemas['BatchItem'];
export type BatchResult = Schemas['BatchResult'];
export type ValidationResult = Schemas['ValidationResult'];
export type CommitResult = Schemas['CommitResult'];
export type CostSummary = Schemas['CostSummary'];

export function getDatasets(): Promise<DatasetStatusResponse> {
  return request<DatasetStatusResponse>('/api/v1/datasets');
}

export function importDataset(kind: string, files: File[]): Promise<ImportResult> {
  const form = new FormData();
  for (const file of files) {
    form.append('files', file);
  }
  return request<ImportResult>(`/api/v1/datasets/${kind}/import`, {
    method: 'POST',
    body: form,
  });
}

export function previewDataset(kind: string): Promise<DatasetPreview> {
  return request<DatasetPreview>(`/api/v1/datasets/${kind}/preview`);
}

export function clearDataset(kind: string): Promise<void> {
  return request<void>(`/api/v1/datasets/${kind}`, { method: 'DELETE' });
}

export function templateUrl(kind: string): string {
  return `/api/v1/templates/${kind}`;
}

export function getOrders(): Promise<OrderListResponse> {
  return request<OrderListResponse>('/api/v1/orders');
}

export function importOrders(file: File): Promise<OrderImportResult> {
  const form = new FormData();
  form.append('file', file);
  return request<OrderImportResult>('/api/v1/orders/import', { method: 'POST', body: form });
}

export function loadSampleOrders(): Promise<OrderImportResult> {
  return request<OrderImportResult>('/api/v1/orders/sample', { method: 'POST' });
}

export function exitSample(): Promise<OrderListResponse> {
  return request<OrderListResponse>('/api/v1/orders/sample', { method: 'DELETE' });
}

export function orderTemplateUrl(): string {
  return '/api/v1/orders/template';
}

export function saveOrders(rows: OrderRow[]): Promise<OrderListResponse> {
  return request<OrderListResponse>('/api/v1/orders', { method: 'PUT', body: { rows } });
}

export function getPreferences(): Promise<PreferencesResponse> {
  return request<PreferencesResponse>('/api/v1/preferences');
}

export function savePreferences(hidden: string[]): Promise<PreferencesResponse> {
  return request<PreferencesResponse>('/api/v1/preferences', {
    method: 'PUT',
    body: { hidden_order_columns: hidden },
  });
}

export function createSimulation(parameters: SimulationParameters): Promise<SimulationResponse> {
  return request<SimulationResponse>('/api/v1/simulations', {
    timeoutMs: 300000,
    method: 'POST',
    body: { parameters },
  });
}

export function getSimulation(simulationId: string): Promise<SimulationResponse> {
  return request<SimulationResponse>(`/api/v1/simulations/${simulationId}`);
}

type AdjustmentBody = {
  segments: SegmentAdjustment[];
  supplier_id?: string | null;
  expected_revision: number;
};

function orderPath(simulationId: string, orderId: string): string {
  return `/api/v1/simulations/${simulationId}/orders/${encodeURIComponent(orderId)}`;
}

export function previewAdjustment(
  simulationId: string,
  orderId: string,
  body: AdjustmentBody,
): Promise<AdjustmentResult> {
  return request<AdjustmentResult>(`${orderPath(simulationId, orderId)}/preview`, {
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

export function batchOperation(
  simulationId: string,
  mode: BatchMode,
  items: BatchItem[],
  signal?: AbortSignal,
): Promise<BatchResult> {
  return request<BatchResult>(`/api/v1/simulations/${simulationId}/batch`, {
    method: 'POST',
    body: { mode, items },
    signal,
  });
}

export function validateSimulation(simulationId: string): Promise<ValidationResult> {
  return request<ValidationResult>(`/api/v1/simulations/${simulationId}/validation`);
}

export function commitSimulation(simulationId: string): Promise<CommitResult> {
  return request<CommitResult>(`/api/v1/simulations/${simulationId}/commit`, { method: 'POST' });
}

export function exportUrl(simulationId: string, kind: 'simulation' | 'appointment'): string {
  return `/api/v1/simulations/${simulationId}/exports/${kind}`;
}

export function shutdownApplication(): Promise<{ status: string }> {
  return request<{ status: string }>('/api/v1/shutdown', { method: 'POST' });
}
