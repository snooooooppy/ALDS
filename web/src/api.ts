export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public detail: unknown = {},
  ) {
    super(message);
    this.name = "ApiError";
  }
}

const storage = typeof sessionStorage === "undefined" ? null : sessionStorage;
let csrfToken: string | null = storage?.getItem("alds.csrf") ?? null;

export function setCsrf(token: string | null): void {
  csrfToken = token;
  if (token) storage?.setItem("alds.csrf", token);
  else storage?.removeItem("alds.csrf");
}

async function raw(
  path: string,
  init: RequestInit = {},
  retry = true,
): Promise<Response> {
  const headers = new Headers(init.headers);
  const method = (init.method ?? "GET").toUpperCase();
  if (init.body && !(init.body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
  }
  if (method !== "GET" && csrfToken) {
    headers.set("X-CSRF-Token", csrfToken);
  }
  const response = await fetch(`/api/v1${path}`, {
    credentials: "include",
    ...init,
    headers,
  });
  if (!response.ok) {
    let payload: { code?: string; message?: string; detail?: unknown } = {};
    try {
      payload = await response.json();
    } catch {
      // non-JSON error body
    }
    if (
      retry &&
      method !== "GET" &&
      response.status === 403 &&
      payload.code === "CSRF_INVALID"
    ) {
      const refreshed = await fetch("/api/v1/auth/me", {
        credentials: "include",
      });
      if (refreshed.ok) {
        const data = (await refreshed.json()) as LoginResponse;
        if (data.csrf_token) {
          setCsrf(data.csrf_token);
          return raw(path, init, false);
        }
      }
    }
    throw new ApiError(
      response.status,
      payload.code ?? "HTTP_ERROR",
      payload.message ?? `请求失败（${response.status}）`,
      payload.detail,
    );
  }
  return response;
}

async function json<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await raw(path, init);
  return (await response.json()) as T;
}

export interface Account {
  id: number;
  username: string;
  role: string;
  status?: string;
}

export interface LoginResponse {
  account: Account;
  csrf_token: string;
}

export interface DatasetVersion {
  id: number;
  kind: string;
  sha256: string;
  rows: number;
  uploaded_at: string;
}

export interface UploadResult {
  id: number;
  kind: string;
  sha256: string;
  rows: number;
  warnings: string[];
}

export interface BatchSummary {
  id: number;
  created_by: number;
  created_by_name: string;
  created_at: string;
  status: string;
  engine_version: string;
  rule_version: string;
}

export interface RevisionSummary {
  revision_no: number;
  kind: string;
  parent_revision_no: number | null;
  reason: string | null;
  created_by: number;
  created_at: string;
  sha256: string;
}

export interface AuditEvent {
  id: number;
  at: string;
  actor: number;
  action: string;
  object_type: string;
  object_id: string;
  before: unknown;
  after: unknown;
  reason: string | null;
  request_id: string | null;
}

export interface BoxPart {
  box_id: string;
  n_boxes: number;
  unit_price: string | null;
  amount_cents: number | null;
  band_id: string;
}

export interface SegmentLine {
  line_no: number;
  sap_code: string;
  drug_name: string;
  qty: number;
}

export interface Segment {
  unit_id: string;
  order_id: string;
  zone_id: string;
  zone_label: string;
  lines: SegmentLine[];
  qty_total: number;
  business_date: string;
  origin_city: string;
  dest_city: string;
  origin_source: string;
}

export interface PricedSegment {
  segment: Segment;
  parts: BoxPart[];
  amount_cents: number | null;
  status: string;
}

export interface ManualQuote {
  released: boolean;
  source: string;
  total_cents: number;
  unit_price: string | null;
  segments: unknown[];
}

export interface Proposal {
  order_id: string;
  supplier_id: string;
  segments: PricedSegment[];
  total_cents: number | null;
  complete: boolean;
  incomplete_reasons: string[];
  is_recommended: boolean;
  is_selected: boolean;
  manual_quote: ManualQuote | null;
  proposal_id: string;
  objective: string;
  box_count: number;
}

export interface OrderComparison {
  order_id: string;
  proposals: Proposal[];
  segments: Segment[];
  recommended_supplier_id: string | null;
  selected_supplier_id: string | null;
  selected_complete: boolean;
  blocked: boolean;
  selected_proposal_id: string | null;
  fewest_proposal_id: string | null;
  cheapest_proposal_id: string | null;
  selection_pending: boolean;
  bookable: boolean;
  review_required: boolean;
  review_reasons: string[];
  has_excluded_lines: boolean;
}

export interface Anomaly {
  level: string;
  code: string;
  message: string;
  order_id: string;
  supplier_id: string;
  unit_id: string;
  field: string;
  current_value: string;
  suggestion: string;
}

export interface CostSummary {
  best_cents: number | null;
  current_cents: number | null;
  worst_cents: number | null;
  gap_cents: number | null;
  covered: number;
  total: number;
  no_plan: number;
  blocked: number;
  comparable: boolean;
  manual_released: number;
  benchmark_covered: number;
  pending_selection: number;
}

export interface BatchResult {
  comparisons: OrderComparison[];
  anomalies: Anomaly[];
  cost_summary: CostSummary;
  supplier_ids: string[];
  order_ids: string[];
  engine_version: string;
  rule_version: string;
}

export interface BatchPayload {
  batch_id: number;
  revision_no: number;
  revision_kind: string;
  result: BatchResult;
  order_versions: Record<string, number>;
  idempotent?: boolean;
  params?: Record<string, unknown>;
  dataset_version_ids?: Record<string, number | number[]>;
  source_files?: { kind: string; version_id: number; filename: string; sha256: string }[];
}

export interface DatasetKindColumn {
  key: string;
  cn: string;
  required: boolean;
  note: string;
}

export interface DatasetKind {
  key: string;
  label: string;
  description: string;
  required: boolean;
  optional: boolean;
  multi: boolean;
  template: boolean;
  columns: DatasetKindColumn[];
}

export interface DatasetPreview {
  version_id: number;
  kind: string;
  label: string;
  sha256: string;
  filename: string;
  uploaded_at: string;
  columns: DatasetKindColumn[];
  rows: Record<string, unknown>[];
  total: number;
  notes: string[];
}

export interface OrderDetail {
  columns: { key: string; cn: string }[];
  rows: (Record<string, unknown> & { line_no: number; backup_need_review?: boolean })[];
}

export interface BatchValidation {
  revision_no: number;
  snapshot_current: boolean;
  problems: { order_id: string; reasons: string[] }[];
}

export interface DatasetSupplier {
  supplier_id: string;
  supplier_name: string;
  rows: number;
}

export interface BulkItemResult {
  order_id: string;
  status: "applied" | "conflict" | "rejected" | string;
  code?: string;
  message?: string;
  order_version?: number;
  actual?: number;
}

export interface BulkResult {
  batch_id: number;
  revision_no: number;
  idempotent: boolean;
  results: BulkItemResult[];
  comparisons: OrderComparison[];
  cost_summary: CostSummary;
  order_versions: Record<string, number>;
}

export interface OrderOptions {
  order_id: string;
  suppliers: {
    supplier_id: string;
    proposal_id: string;
    objective: string;
    complete: boolean;
    total_cents: number | null;
  }[];
  zones: { zone_id: string; zone_label: string; unit_id: string }[];
  boxes: Record<string, Record<string, { box_id: string; box_name: string; has_rate: boolean }[]>>;
  missing_fields: string[];
}

export function yuan(cents: number | null | undefined): string {
  if (cents === null || cents === undefined) return "—";
  return (cents / 100).toFixed(2);
}

export const api = {
  async login(username: string, password: string): Promise<LoginResponse> {
    const result = await json<LoginResponse>("/auth/login", {
      method: "POST",
      body: JSON.stringify({ username, password }),
    });
    setCsrf(result.csrf_token);
    return result;
  },
  me: async () => {
    const result = await json<LoginResponse>("/auth/me");
    setCsrf(result.csrf_token);
    return result;
  },
  async logout(): Promise<void> {
    await json("/auth/logout", { method: "POST" });
    setCsrf(null);
  },
  datasets: (kind: string) =>
    json<{ versions: DatasetVersion[] }>(`/datasets?kind=${encodeURIComponent(kind)}`),
  datasetKinds: () => json<{ kinds: DatasetKind[] }>("/dataset-kinds"),
  async template(kind: string, shape?: string): Promise<Blob> {
    const suffix = shape ? `?shape=${encodeURIComponent(shape)}` : "";
    const response = await raw(`/templates/${encodeURIComponent(kind)}${suffix}`);
    return response.blob();
  },
  previewDataset: (versionId: number, params: { limit?: number; alpha?: string } = {}) => {
    const query = new URLSearchParams();
    if (params.limit !== undefined) query.set("limit", String(params.limit));
    if (params.alpha) query.set("alpha", params.alpha);
    const suffix = query.toString() ? `?${query.toString()}` : "";
    return json<DatasetPreview>(`/datasets/${versionId}/preview${suffix}`);
  },
  updateDatasetRows: (
    versionId: number,
    body: {
      expected_sha256?: string;
      patches: { index: number; values: Record<string, string> }[];
    },
  ) =>
    json<{ version: { id: number; kind: string; sha256: string; rows: number } }>(
      `/datasets/${versionId}/rows`,
      { method: "PUT", body: JSON.stringify(body) },
    ),
  deleteDataset: (versionId: number) =>
    json<{ id: number; kind: string }>(`/datasets/${versionId}`, { method: "DELETE" }),
  deleteDatasetKind: (kind: string) =>
    json<{ kind: string; deleted: number }>(
      `/datasets?kind=${encodeURIComponent(kind)}`,
      { method: "DELETE" },
    ),
  datasetSuppliers: (versionIds: number[]) =>
    json<{ suppliers: DatasetSupplier[] }>(
      `/dataset-suppliers?ids=${versionIds.join(",")}`,
    ),
  sampleDiagnostics: () => json<{ checks: { name: string; passed: boolean }[] }>("/samples/diagnostics"),
  loadSamples: (scenario: "standard" | "full" | "references" = "standard") =>
    json<{ versions: Record<string, number[]> }>(`/samples/load?scenario=${scenario}`, { method: "POST" }),
  upload: (kind: string, file: File) => {
    const form = new FormData();
    form.append("kind", kind);
    form.append("file", file);
    return json<UploadResult>("/datasets", { method: "POST", body: form });
  },
  createBatch: (body: {
    dataset_version_ids: Record<string, number | number[]>;
    alpha: string;
    origin_city: string;
    supplier_ids?: string[];
  }) => json<BatchPayload>("/batches", { method: "POST", body: JSON.stringify(body) }),
  getBatch: (id: number, revision?: number) =>
    json<BatchPayload>(
      `/batches/${id}${revision === undefined ? "" : `?revision=${revision}`}`,
    ),
  preview: (batchId: number, orderId: string, changes: unknown) =>
    json<{ result: BatchResult }>(
      `/batches/${batchId}/orders/${encodeURIComponent(orderId)}/preview`,
      { method: "POST", body: JSON.stringify({ changes }) },
    ),
  save: (
    batchId: number,
    orderId: string,
    body: {
      changes: unknown;
      expected_order_version: number;
      mutation_id?: string;
      reason?: string;
    },
  ) =>
    json<BatchPayload>(
      `/batches/${batchId}/orders/${encodeURIComponent(orderId)}`,
      { method: "PATCH", body: JSON.stringify(body) },
    ),
  release: (batchId: number, reason: string, expectedRevision?: number) =>
    json<{ revision_no: number; revision_kind: string }>(
      `/batches/${batchId}/release`,
      {
        method: "POST",
        body: JSON.stringify({ reason, expected_revision_no: expectedRevision }),
      },
    ),
  async exportBatch(batchId: number, kind: "result" | "appointment", revisionNo?: number): Promise<Blob> {
    const response = await raw(`/batches/${batchId}/exports`, {
      method: "POST",
      body: JSON.stringify({ kind, revision_no: revisionNo }),
    });
    return response.blob();
  },
  batches: () => json<{ batches: BatchSummary[] }>("/batches"),
  bulkPreview: (
    batchId: number,
    items: { order_id: string; expected_order_version: number; changes: unknown }[],
  ) =>
    json<BulkResult>(`/batches/${batchId}/changes/preview`, {
      method: "POST",
      body: JSON.stringify({ items }),
    }),
  bulkCommit: (
    batchId: number,
    items: { order_id: string; expected_order_version: number; changes: unknown }[],
    mutationId: string,
    reason?: string,
  ) =>
    json<BulkResult>(`/batches/${batchId}/changes`, {
      method: "POST",
      body: JSON.stringify({ items, mutation_id: mutationId, reason }),
    }),
  orderDetail: (batchId: number, orderId: string) =>
    json<OrderDetail>(`/batches/${batchId}/orders/${encodeURIComponent(orderId)}/detail`),
  validateBatch: (batchId: number, revisionNo: number) =>
    json<BatchValidation>(`/batches/${batchId}/validation?revision=${revisionNo}`),
  orderOptions: (batchId: number, orderId: string) =>
    json<OrderOptions>(
      `/batches/${batchId}/orders/${encodeURIComponent(orderId)}/options`,
    ),
  revisions: (batchId: number) =>
    json<{ revisions: RevisionSummary[] }>(`/batches/${batchId}/revisions`),
  audit: (params: Record<string, string>) =>
    json<{ events: AuditEvent[] }>(`/audit?${new URLSearchParams(params)}`),
  accounts: () => json<{ accounts: Account[] }>("/accounts"),
  createAccount: (body: { username: string; password: string; role: string }) =>
    json<{ account: Account }>("/accounts", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  updateAccount: (id: number, body: { status?: string; password?: string }) =>
    json<{ account: Account }>(`/accounts/${id}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
};

export function downloadBlob(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  anchor.click();
  URL.revokeObjectURL(url);
}
