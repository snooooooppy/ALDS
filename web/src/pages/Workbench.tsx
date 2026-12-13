import { useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Fragment,
  lazy,
  Suspense,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { useSearchParams } from "react-router-dom";
import {
  ApiError,
  api,
  downloadBlob,
  yuan,
  type BatchPayload,
  type BatchValidation,
  type BulkItemResult,
  type BulkResult,
  type DatasetKindColumn,
  type DatasetPreview,
  type DatasetSupplier,
  type DatasetVersion,
  type OrderComparison,
  type Proposal,
} from "../api";
import Icon from "../components/Icon";
import Guide from "../components/Guide";
import Tour, { type TourStep } from "../components/Tour";

const OrderGrid = lazy(() => import("../components/OrderGrid"));

type EditorState = {
  version: DatasetVersion;
  rows: Record<string, unknown>[];
  sha: string;
  columns: DatasetKindColumn[];
};

interface KindSpec {
  key: string;
  label: string;
  hint: string;
  multi?: boolean;
  reference?: boolean;
  optional?: boolean;
}

const KINDS: KindSpec[] = [
  { key: "orders", label: "待分析订单信息", hint: "35 列订单模板" },
  { key: "quotes", label: "供应商报价", hint: "可多选多家供应商", multi: true },
  { key: "geo", label: "箱型规格", hint: "8 列模板" },
  { key: "pv", label: "产品体积主数据", hint: "10 列模板" },
  { key: "cap", label: "产品&箱型适配矩阵", hint: "5 列，兼容旧 4 列", optional: true },
  { key: "region", label: "区域字典", hint: "参考数据", reference: true },
  { key: "zones", label: "业务温区字典", hint: "参考数据", reference: true },
  { key: "allowed_boxes", label: "温区允许箱型", hint: "参考数据", reference: true },
  { key: "volume_map", label: "体积档映射", hint: "参考数据", reference: true },
  {
    key: "packing",
    label: "装箱适配数据",
    hint: "已验证的混装组合（可选）",
    optional: true,
  },
];

const STEPS = ["数据准备", "参数设置", "模拟结果", "校验与导出"];
const OBJECTIVE_LABEL: Record<string, string> = {
  fewest: "箱数最少",
  cheapest: "总价最低",
  both: "箱数最少 / 总价最低",
};
const modalStack: HTMLElement[] = [];

function useDialog(onClose: () => void) {
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const node = ref.current;
    if (!node) return;
    modalStack.push(node);
    const previouslyFocused = document.activeElement as HTMLElement | null;
    const first = node.querySelector<HTMLElement>(
      'button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled), a[href]',
    );
    (first ?? node).focus();
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";

    function onKey(event: KeyboardEvent) {
      if (modalStack[modalStack.length - 1] !== node) return;
      if (event.key === "Escape") {
        onClose();
        return;
      }
      if (event.key !== "Tab") return;
      const focusables = Array.from(
        node.querySelectorAll<HTMLElement>(
          'button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled), a[href]',
        ),
      ).filter((element) => element.offsetParent !== null);
      if (!focusables.length) return;
      const firstEl = focusables[0];
      const lastEl = focusables[focusables.length - 1];
      if (event.shiftKey && document.activeElement === firstEl) {
        event.preventDefault();
        lastEl.focus();
      } else if (!event.shiftKey && document.activeElement === lastEl) {
        event.preventDefault();
        firstEl.focus();
      }
    }

    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = previousOverflow;
      const index = modalStack.indexOf(node);
      if (index >= 0) modalStack.splice(index, 1);
      if (previouslyFocused && previouslyFocused.isConnected) {
        previouslyFocused.focus();
      }
    };
    // The modal mounts once per open; re-running would steal focus.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return ref;
}

const FLOW_HINTS = [
  "上传订单与配套资料",
  "供应商、出发城市与折扣",
  "成本和每单方案",
  "异常、放行与导出",
];

export default function Workbench() {
  const [search, setSearch] = useSearchParams();
  const [step, setStep] = useState(1);
  const [batch, setBatch] = useState<BatchPayload | null>(null);
  const [quoteSelection, setQuoteSelection] = useState<number[] | null>(() => {
    try {
      const stored: unknown = JSON.parse(sessionStorage.getItem("alds.quoteSelection") ?? "null");
      return Array.isArray(stored) ? stored.filter((id) => Number.isInteger(id)) : null;
    } catch {
      return null;
    }
  });
  useEffect(() => {
    try {
      sessionStorage.setItem("alds.quoteSelection", JSON.stringify(quoteSelection));
    } catch {
      // Session storage can be unavailable.
    }
  }, [quoteSelection]);
  const [alpha, setAlpha] = useState("0.80");
  const [origin, setOrigin] = useState("苏州");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [uploadCount, setUploadCount] = useState(0);
  const [uploadWarnings, setUploadWarnings] = useState<Record<string, string[]>>({});
  const [preferredVersions, setPreferredVersions] = useState<Record<string, number[]>>({});
  const [previewData, setPreviewData] = useState<DatasetPreview | null>(null);
  const [editor, setEditor] = useState<EditorState | null>(null);
  const [columnsOpen, setColumnsOpen] = useState(false);
  const [hiddenColumns, setHiddenColumns] = useState<Set<string>>(() => {
    try {
      const raw = window.localStorage.getItem("alds.orders.hiddenCols");
      return new Set<string>(JSON.parse(raw || "[]"));
    } catch {
      return new Set<string>();
    }
  });
  const [supplierScope, setSupplierScope] = useState<string[] | null>(null);
  const [guideOpen, setGuideOpen] = useState(false);
  const [tourOpen, setTourOpen] = useState(false);
  const [showOnboarding, setShowOnboarding] = useState(() => {
    try {
      return window.localStorage.getItem("alds.onboarding") !== "1";
    } catch {
      return true;
    }
  });
  const [supportOpen, setSupportOpen] = useState(true);
  const [toast, setToast] = useState("");
  const toastTimer = useRef<number | null>(null);
  useEffect(
    () => () => {
      if (toastTimer.current) window.clearTimeout(toastTimer.current);
    },
    [],
  );
  const queryClient = useQueryClient();

  const datasetQueries = useQueries({
    queries: KINDS.map((kind) => ({
      queryKey: ["datasets", kind.key],
      queryFn: () => api.datasets(kind.key),
    })),
  });

  const versions = useMemo(() => {
    const map: Record<string, DatasetVersion[]> = {};
    KINDS.forEach((kind, index) => {
      map[kind.key] = datasetQueries[index].data?.versions ?? [];
    });
    return map;
  }, [datasetQueries]);

  const kindsQuery = useQuery({ queryKey: ["dataset-kinds"], queryFn: api.datasetKinds });

  const descriptions = useMemo(() => {
    const map: Record<string, string> = {};
    (kindsQuery.data?.kinds ?? []).forEach((kind) => {
      map[kind.key] = kind.description;
    });
    return map;
  }, [kindsQuery.data]);

  const knownQuotes = versions.quotes?.map((version) => version.id) ?? [];
  const quoteIds = quoteSelection?.filter((id) => knownQuotes.includes(id)) ?? knownQuotes;
  const [removedSuppliers, setRemovedSuppliers] = useState<Set<string>>(new Set());
  const suppliersQuery = useQuery({
    queryKey: ["dataset-suppliers", quoteIds.join(",")],
    queryFn: () => api.datasetSuppliers(quoteIds),
    enabled: quoteIds.length > 0,
  });
  const suppliers: DatasetSupplier[] = (suppliersQuery.data?.suppliers ?? [])
    .filter((supplier) => !removedSuppliers.has(supplier.supplier_id));
  const availableSupplierIds = suppliers.map((item) => item.supplier_id);
  const selectedSuppliers = availableSupplierIds.filter((id) => supplierScope === null || supplierScope.includes(id));

  const selectedIds = (kind: KindSpec): number[] => {
    const list = versions[kind.key] ?? [];
    if (kind.multi) return quoteIds;
    const preferred = preferredVersions[kind.key];
    if (preferred?.length && list.some((version) => version.id === preferred[0])) {
      return [preferred[0]];
    }
    if (!list.length) return [];
    return [list[0].id];
  };

  const requiredCount = KINDS.filter((kind) => !kind.optional).length;
  const readyCount = KINDS.filter(
    (kind) => !kind.optional && selectedIds(kind).length > 0,
  ).length;
  const ready = readyCount === requiredCount;
  const alphaValid = Number(alpha) > 0 && Number(alpha) <= 1;
  const released = batch?.revision_kind === "released";
  const batchParams = (batch?.params ?? {}) as { alpha?: string; origin_city?: string; supplier_ids?: string[] };
  function normalizeIds(value: number | number[] | undefined): number[] {
    if (Array.isArray(value)) return [...value].sort((a, b) => a - b);
    return value == null ? [] : [value];
  }
  const currentVersions: Record<string, number | number[]> = {};
  KINDS.forEach((kind) => {
    const ids = selectedIds(kind);
    if (ids.length) currentVersions[kind.key] = kind.multi ? ids : ids[0];
  });
  const versionsDiffer = KINDS.some(
    (kind) =>
      JSON.stringify(normalizeIds(currentVersions[kind.key])) !==
      JSON.stringify(
        normalizeIds((batch?.dataset_version_ids ?? {})[kind.key]),
      ),
  );
  const sourceChanged = batch?.source_files?.some((file) =>
    versions[file.kind]?.some((version) => version.id === file.version_id && version.sha256 !== file.sha256),
  );
  const scopeChanged = suppliersQuery.isSuccess &&
    [...selectedSuppliers].sort().join(",") !==
      [...(batchParams.supplier_ids?.length ? batchParams.supplier_ids : batch?.result.supplier_ids ?? [])].sort().join(",");
  const inputsDiffer =
    Boolean(batch) &&
    (Number(batchParams.alpha ?? "0.80") !== Number(alpha) ||
      String(batchParams.origin_city ?? "苏州") !== origin.trim() ||
      scopeChanged || sourceChanged || versionsDiffer);
  const flowComplete = [ready, Boolean(batch), Boolean(batch), Boolean(released)];
  const flowStatus = [
    {
      state: ready ? "ok" : readyCount > 0 ? "warn" : "idle",
      text: ready
        ? "必填资料齐了"
        : readyCount > 0
          ? `还差 ${requiredCount - readyCount} 项资料`
          : "还没导入资料",
    },
    {
      state: batch ? "ok" : "idle",
      text: batch ? "已生成批次" : "尚未运行",
    },
    {
      state: batch ? "ok" : "idle",
      text: batch ? "可查看结果" : "尚未生成",
    },
    {
      state: released ? "ok" : batch ? "warn" : "idle",
      text: released ? "已放行" : batch ? "还没放行" : "还没生成",
    },
  ];
  const warningCount = Object.values(uploadWarnings).reduce(
    (sum, warnings) => sum + warnings.length,
    0,
  );
  const orderKind = KINDS.find((kind) => kind.key === "orders") ?? KINDS[0];
  const supportKinds = KINDS.filter((kind) => kind.key !== "orders");
  const supportPrimary = supportKinds.filter((kind) => !kind.reference);
  const supportReference = supportKinds.filter((kind) => kind.reference);
  const referenceReady = supportReference.filter(
    (kind) => selectedIds(kind).length > 0,
  ).length;
  const supportRequiredCount = supportKinds.filter((kind) => !kind.optional).length;
  const supportReadyCount = supportKinds.filter(
    (kind) => !kind.optional && selectedIds(kind).length > 0,
  ).length;

  useEffect(() => {
    const id = search.get("batch");
    if (!id) return;
    setBusy(true);
    api
      .getBatch(Number(id))
      .then((payload) => {
        setBatch(payload);
        setAlpha(String(payload.params?.alpha ?? "0.80"));
        setOrigin(String(payload.params?.origin_city ?? "苏州"));
        setPreferredVersions(Object.fromEntries(
          Object.entries(payload.dataset_version_ids ?? {}).map(([kind, ids]) => [kind, normalizeIds(ids)]),
        ));
        setQuoteSelection(normalizeIds(payload.dataset_version_ids?.quotes));
        setSupplierScope(payload.result.supplier_ids);
        setStep(3);
      })
      .catch((exc) => setError((exc as Error).message))
      .finally(() => setBusy(false));
  }, [search]);

  async function uploadFiles(kind: KindSpec, files: File[]) {
    if (!files.length) return;
    setError("");
    setUploadCount((count) => count + 1);
    const uploadedIds: number[] = [];
    try {
      for (const file of files) {
        const result = await api.upload(kind.key, file);
        uploadedIds.push(result.id);
        setUploadWarnings((prev) => ({ ...prev, [kind.key]: result.warnings }));
      }
    } catch (exc) {
      setError((exc as Error).message);
    } finally {
      try {
        if (uploadedIds.length) {
          if (kind.multi) {
            setRemovedSuppliers(new Set());
            setQuoteSelection((previous) => [...new Set([...(previous ?? quoteIds), ...uploadedIds])]);
            setSupplierScope(null);
          } else {
            setPreferredVersions((previous) => ({ ...previous, [kind.key]: uploadedIds.slice(-1) }));
          }
          await queryClient.invalidateQueries({ queryKey: ["datasets", kind.key] });
          showToast(`${kind.label}已导入 ${uploadedIds.length} 个版本`);
        }
      } finally {
        setUploadCount((count) => count - 1);
      }
    }
  }

  async function downloadTemplate(kind: KindSpec) {
    setError("");
    try {
      const blob = await api.template(kind.key);
      downloadBlob(blob, `${kind.label}模板.xlsx`);
      showToast(`「${kind.label}」模板已开始下载`);
    } catch (exc) {
      setError((exc as Error).message);
    }
  }

  function showToast(message: string) {
    setToast(message);
    if (toastTimer.current) window.clearTimeout(toastTimer.current);
    toastTimer.current = window.setTimeout(() => setToast(""), 2600);
  }

  async function openPreview(kind: KindSpec, versionId?: number) {
    const selected = selectedIds(kind);
    const version =
      (versions[kind.key] ?? []).find((item) => versionId === undefined ? selected.includes(item.id) : item.id === versionId) ??
      versions[kind.key]?.[0];
    if (!version) {
      setError("请先导入或载入示例数据");
      return;
    }
    setError("");
    try {
      setPreviewData(await api.previewDataset(version.id, { alpha }));
    } catch (exc) {
      setError((exc as Error).message);
    }
  }

  async function clearKind(kind: KindSpec) {
    if (
      !window.confirm(
        `确定清空「${kind.label}」的全部数据版本？已建批次仍按当时的数据导出。`,
      )
    ) {
      return;
    }
    setError("");
    try {
      await api.deleteDatasetKind(kind.key);
      setPreferredVersions((previous) => {
        if (!(kind.key in previous)) return previous;
        const next = { ...previous };
        delete next[kind.key];
        return next;
      });
      if (kind.multi) setQuoteSelection(null);
      await queryClient.invalidateQueries({ queryKey: ["datasets", kind.key] });
      showToast(`「${kind.label}」已清空`);
    } catch (exc) {
      setError((exc as Error).message);
    }
  }

  async function loadSamples(scenario: "standard" | "full" | "references" = "standard") {
    setError("");
    setBusy(true);
    try {
      const result = await api.loadSamples(scenario);
      await queryClient.invalidateQueries({ queryKey: ["datasets"] });
      setPreferredVersions((previous) => ({ ...previous, ...result.versions }));
      if (scenario !== "references") {
        setRemovedSuppliers(new Set());
        setQuoteSelection(result.versions.quotes ?? null);
        setSupplierScope(null);
      }
      showToast(scenario === "references" ? "内置参考数据已启用" :
        scenario === "full" ? "已载入 50 票订单、64 行明细和三家示例报价" : "示例数据已载入");
    } catch (exc) {
      setError((exc as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function openEditor() {
    const selected = selectedIds(orderKind);
    const version =
      (versions.orders ?? []).find((item) => selected.includes(item.id)) ??
      versions.orders?.[0];
    if (!version) {
      setError("请先导入或载入订单");
      return;
    }
    setError("");
    try {
      const data = await api.previewDataset(version.id);
      setEditor({
        version,
        rows: data.rows,
        sha: data.sha256,
        columns: data.columns.filter((column) => column.key !== "order_id"),
      });
    } catch (exc) {
      setError((exc as Error).message);
    }
  }

  async function saveEditor() {
    if (!editor) return;
    setError("");
    setBusy(true);
    try {
      const patches = editor.rows.map((row, index) => ({
        index,
        values: Object.fromEntries(
          editor.columns.map((column) => [column.key, String(row[column.key] ?? "")]),
        ),
      }));
      await api.updateDatasetRows(editor.version.id, {
        expected_sha256: editor.sha,
        patches,
      });
      setEditor(null);
      await queryClient.invalidateQueries({ queryKey: ["datasets", "orders"] });
      if (batch) {
        setError("订单数据已更新；已建批次仍按当时的数据；要使用新数据，请新建批次。");
      }
    } catch (exc) {
      setError((exc as Error).message);
    } finally {
      setBusy(false);
    }
  }

  function saveHidden(next: Set<string>) {
    setHiddenColumns(next);
    try {
      window.localStorage.setItem("alds.orders.hiddenCols", JSON.stringify([...next]));
    } catch {
      // localStorage may be unavailable; column settings remain session-only.
    }
  }

  function toggleSupplier(supplierId: string) {
    setSupplierScope((previous) => {
      const current = previous ?? suppliers.map((item) => item.supplier_id);
      return current.includes(supplierId)
        ? current.filter((id) => id !== supplierId)
        : [...current, supplierId];
    });
  }

  function toggleQuote(id: number) {
    const current = quoteIds;
    setQuoteSelection(
      current.includes(id) ? current.filter((item) => item !== id) : [...current, id],
    );
  }

  async function runBatch() {
    setError("");
    const alphaValue = Number(alpha);
    if (!(alphaValue > 0 && alphaValue <= 1)) {
      setError("装箱折扣 α 必须大于 0 且不超过 1");
      return;
    }
    if (!suppliersQuery.isSuccess && quoteIds.length) {
      setError(suppliersQuery.isError ? suppliersQuery.error.message : "正在读取供应商，请稍候。");
      return;
    }
    if (quoteIds.length > 0 && selectedSuppliers.length === 0) {
      setError("请至少选择一家供应商");
      return;
    }
    const ids: Record<string, number | number[]> = {};
    for (const kind of KINDS) {
      const selected = selectedIds(kind);
      if (!selected.length) {
        if (kind.optional) continue;
        setError(`请先导入：${kind.label}`);
        return;
      }
      ids[kind.key] = kind.multi ? selected : selected[0];
    }
    setBusy(true);
    try {
      const payload = await api.createBatch({
        dataset_version_ids: ids,
        alpha,
        origin_city: origin.trim(),
        supplier_ids: selectedSuppliers,
      });
      setBatch(payload);
      if (search.has("batch")) {
        const next = new URLSearchParams(search);
        next.delete("batch");
        setSearch(next, { replace: true });
      }
      setStep(3);
    } catch (exc) {
      setError((exc as Error).message);
    } finally {
      setBusy(false);
    }
  }

  function dismissOnboarding() {
    setShowOnboarding(false);
    try {
      window.localStorage.setItem("alds.onboarding", "1");
    } catch {
      // localStorage may be unavailable; the guide button still works.
    }
  }

  function openGuideFromOnboarding() {
    dismissOnboarding();
    setGuideOpen(true);
  }

  function startTour() {
    dismissOnboarding();
    setGuideOpen(false);
    setTourOpen(true);
  }

  function startGuideStep(nextStep: number) {
    setGuideOpen(false);
    setStep(nextStep);
    window.scrollTo(0, 0);
  }

  function renderDatasetRow(kind: KindSpec) {
    return (
      <DatasetRow
        key={kind.key}
        kind={kind}
        description={descriptions[kind.key] ?? kind.hint}
        versions={versions[kind.key] ?? []}
        loading={datasetQueries[KINDS.indexOf(kind)].isLoading}
        selected={selectedIds(kind)}
        warnings={uploadWarnings[kind.key] ?? []}
        onUpload={(files) => uploadFiles(kind, files)}
        onTemplate={() => downloadTemplate(kind)}
        onPreview={(versionId) => openPreview(kind, versionId)}
        onClear={() => clearKind(kind)}
        onEdit={kind.key === "orders" ? openEditor : undefined}
        onToggle={kind.multi ? toggleQuote : undefined}
        emphasis={kind.key === "orders"}
      />
    );
  }

  const tourSteps: TourStep[] = [
    {
      title: "先带你走一遍",
      body: "下面会一步步指给你看：先点哪里、看什么、为什么这样算。随时可以跳过。",
      principle:
        "这只是讲解，不会替你上传、运行或放行；真正的操作还是你自己点。",
    },
    {
      target: '[data-tour="flow"]',
      title: "四步走完一次发货",
      body: "流程分四步：准备数据 → 设置参数 → 看结果 → 检查并导出。做完一步会打勾。",
      principle:
        "每一步用的都是同一份数据。中途换报价或参数，只影响下一次计算，不会改掉已经算过的结果。",
    },
    {
      target: '[data-tour="dataset-row"]',
      title: "先传这次的订单",
      body: "订单每次发货都要重新传。绿色点表示已经传好；黄色点表示还没传，或者传的时候有提醒。",
      principle:
        "每传一次，系统都会存一份新的文件记录。以后再传新文件，也不会覆盖这次计算用过的数据。",
      before: () => setStep(1),
    },
    {
      target: '[data-tour="readiness"]',
      title: "检查资料齐不齐",
      body: `右上角显示 ${requiredCount} 项必填资料已经准备了几项。上传时的提醒会显示在对应资料下面。`,
      principle:
        "资料不齐，不能进入下一步。提醒可以先记下；如果有红色错误，这张订单就不能预约。",
      before: () => setStep(1),
    },
    {
      target: '[data-tour="next"]',
      title: "齐了再往下走",
      body: `全部 ${requiredCount} 项资料齐了，这个按钮才会亮。想知道每项资料怎么算填对，可以点右上角「查看指引」。`,
      principle: "点下一步只是换页面，不会自动开始计算，也不会保存什么。",
      before: () => setStep(1),
    },
    {
      target: '[data-tour="suppliers"]',
      title: "选参与比价的供应商",
      body: "至少留一家。勾选哪几家，系统就只在它们之间比价。",
      principle:
        "一张订单只选一家供应商；多选供应商时，每家各出一份整单方案，最后按整单金额比较。",
      before: () => setStep(2),
    },
    {
      target: '[data-tour="alpha"]',
      title: "设置装箱折扣",
      body: "α 是装箱折扣，默认 0.80。意思是箱子按 80% 的容量来算能装多少货。",
      principle:
        "箱子很难塞得一点空隙都没有，所以先打个折再估算。这个折扣只影响能装多少箱，不影响按体积档查价格，也不影响选箱的先后顺序。",
      before: () => setStep(2),
    },
    {
      target: '[data-tour="origin"]',
      title: "设置从哪里出发",
      body: "订单里只有收货城市，没有出发城市。这里统一填一个出发城市。",
      principle:
        "报价是按「哪家供应商、什么温度、多大体积、从哪到哪」来匹配的。出发地填错，可能就找不到对应价格。",
      before: () => setStep(2),
    },
    {
      target: '[data-tour="run"]',
      title: "开始计算",
      body: "点「运行模拟」，系统会算出每张订单该用什么箱、多少钱。",
      principle:
        "这次计算会把当时用的订单、报价、参数和规则都存一份。以后再改，只会生成新结果，旧结果不会被改掉。",
      before: () => setStep(2),
    },
  ];

  if (batch) {
    tourSteps.push(
      {
        target: '[data-tour="cost"]',
        title: "先看要花多少钱",
        body: "这里显示现在的方案花多少、最省能花多少、最贵会花多少，以及差多少钱。",
        principle:
          "差额就是「现在比最省多花多少」。你手动改箱子或价格，只会改这次实际执行的方案，不会改系统算出来的比价基准。",
        before: () => setStep(3),
      },
      {
        target: '[data-tour="order-action"]',
        title: "查看方案，或手动指定",
        body: "点「查看方案」看系统算出的方案，换供应商、改箱数；系统方案不适用时，用「手动指定」直接填供应商、箱子和单价。",
        principle:
          "一张订单只能选一家供应商。系统会同时算「箱数最少」和「总价最低」；如果两个结果不是同一家，就要你自己选一个。",
        before: () => setStep(3),
      },
      {
        target: '[data-tour="release"]',
        title: "全部处理完再放行",
        body: "放行要填原因。放行前，先把异常和还没选的订单处理掉。",
        principle:
          "只要有一张订单还没核对、还没选供应商、没有方案、方案不完整，或者混装没验证，整批都不能放行。",
        before: () => setStep(4),
      },
      {
        target: '[data-tour="export"]',
        title: "导出结果和预约单",
        body: "可以导出模拟结果；放行之后，才能导出预约单。",
        principle:
          "预约单只能用已经放行的结果生成。同一份结果反复导出，内容完全一样，方便对账。",
        before: () => setStep(4),
      },
    );
  }

  tourSteps.push({
    title: "走完了",
    body: batch
      ? "想再看一遍，点右上角「查看指引」，再点「开始交互导览」。"
      : "先去运行模拟。算完后点右上角「查看指引」→「开始交互导览」，我带你继续看结果和导出。",
    principle: "这套导览只是讲解，不会替你操作。",
  });

  return (
    <div className="workbench">
      <div className="workbench-layout">
        <header className="workbench-head">
          <div className="workbench-title">
            <h1>发运工作台</h1>
            <p className="workbench-sub">
              {batch
                ? `批次 #${batch.batch_id} · 第 R${batch.revision_no} 版 · 每次修改另存一版，旧版可复核`
                : "把一次发货的选箱、比价和预约算清楚；每一步都能查。"}
            </p>
          </div>
          <div className="workbench-meta">
            <span
              className={`status ${
                batch
                  ? batch.revision_kind === "released"
                    ? "status--ok"
                    : "status--warn"
                  : "status--idle"
              }`}
            >
              {batch
                ? batch.revision_kind === "released"
                  ? "已放行"
                  : "还没放行"
                : "尚未运行"}
            </span>
            {batch && (
              <>
                <span className="ctx-chip mono">#{batch.batch_id}</span>
                <span className="ctx-chip mono">R{batch.revision_no}</span>
              </>
            )}
            <span className={`ctx-chip ${ready ? "ctx-chip--ok" : "ctx-chip--warn"}`}>
              资料 {readyCount}/{requiredCount}
            </span>
            {suppliers.length > 0 && (
              <span className="ctx-chip">供应商 {selectedSuppliers.length} 家</span>
            )}
            <span className="ctx-chip mono">α {alpha || "—"}</span>
            <button
              className="btn btn--ghost btn--sm"
              data-tour="guide-button"
              onClick={() => setGuideOpen(true)}
            >
              <Icon name="help" size={15} />
              查看指引
            </button>
          </div>
        </header>

        <aside className="flow-rail" aria-label="操作流程" data-tour="flow">
          <p className="flow-cap">操作流程</p>
          <div className="flow-steps">
            <span className="flow-track" aria-hidden="true">
              <span
                style={{
                  transform: `scaleY(${(step - 1) / (STEPS.length - 1)})`,
                }}
              />
            </span>
            <ol className="flow-step-list">
              {STEPS.map((label, index) => {
              const number = index + 1;
              const disabled = number >= 3 && !batch;
              const isActive = step === number;
              const complete = flowComplete[index];
              const status = flowStatus[index];
              return (
                <li key={label}>
                  <button
                    className={`flow-step ${isActive ? "is-active" : ""} ${
                      complete ? "is-complete" : ""
                    }`}
                    disabled={disabled}
                    aria-current={isActive ? "step" : undefined}
                    onClick={() => setStep(number)}
                  >
                    <span className="flow-no">
                      {complete && !isActive ? (
                        <Icon name="check" size={14} />
                      ) : (
                        String(number).padStart(2, "0")
                      )}
                    </span>
                    <span className="flow-main">
                      <span className="flow-label">{label}</span>
                      <span className="flow-desc">{FLOW_HINTS[index]}</span>
                      <span className="sr-only">{status.text}</span>
                    </span>
                    <span
                      className={`flow-dot is-${status.state}`}
                      aria-hidden="true"
                    />
                  </button>
                </li>
              );
            })}
            </ol>
          </div>
          <p className="flow-foot">这里改的东西只影响下一次计算；以前算过的结果不会变。</p>
        </aside>

        <div className="workbench-main">
          {error && (
            <div className="banner banner--error" role="alert">
              {error}
            </div>
          )}
          {batch && inputsDiffer && (
            <div className="banner banner--warn" role="status">
              <span>
                当前表单与批次输入不一致；已建批次仍按建批次时的数据与参数。
              </span>
              <button
                className="btn btn--secondary btn--sm"
                onClick={() => {
                  setBatch(null);
                  setStep(2);
                }}
              >
                用当前选择新建批次
              </button>
              <button
                className="btn btn--ghost btn--sm"
                onClick={() => {
                  setAlpha(String(batchParams.alpha ?? "0.80"));
                  setOrigin(String(batchParams.origin_city ?? "苏州"));
                  setRemovedSuppliers(new Set());
                  setSupplierScope(batch.result.supplier_ids);
                }}
              >
                恢复批次参数
              </button>
            </div>
          )}

          <div className="step-body" key={step}>
        {step === 1 && showOnboarding && !search.get("batch") && (
          <section className="guide-strip" aria-labelledby="onboarding-title">
            <div className="guide-strip-text">
              <h2 id="onboarding-title">发货前，先算三件事</h2>
              <p>
                用什么箱子、装多少、哪家供应商更便宜。现在先传订单
                {ready
                  ? "，资料已经齐了，可以进入参数设置。"
                  : `，再核对配套数据（还差 ${requiredCount - readyCount} 项）。`}
              </p>
            </div>
            <div className="guide-strip-actions">
              <button className="btn btn--primary btn--sm" onClick={startTour}>
                开始交互导览
                <Icon name="arrow" size={15} />
              </button>
              <button className="btn btn--secondary btn--sm" onClick={openGuideFromOnboarding}>
                查看完整指引
              </button>
              <button
                className="btn btn--ghost btn--sm guide-strip-close"
                onClick={dismissOnboarding}
                aria-label="关闭新手指引"
              >
                <Icon name="close" size={15} />
              </button>
            </div>
          </section>
        )}
        {step === 1 && (
          <>
            <section className="panel panel--order">
              <div className="panel-head panel-head--split">
                <div>
                  <h2>待分析订单</h2>
                  <p className="panel-sub">
                    每次发货都要重新传。先传订单，再核对配套数据。
                  </p>
                </div>
                <div className="readiness" data-tour="readiness">
                  <span className="readiness-value">
                    {readyCount}
                    <span> / {requiredCount}</span>
                  </span>
                  <span className="readiness-label">本步资料就绪</span>
                  {warningCount > 0 && (
                    <span className="readiness-warning">上传提醒 {warningCount} 条</span>
                  )}
                </div>
              </div>
              <div className="readiness-track" aria-hidden="true">
                <span style={{ transform: `scaleX(${readyCount / requiredCount})` }} />
              </div>
              <div className="sample-row">
                <p className="panel-note">没有真实数据？一套完整示例可以直接跑通全流程。</p>
                <div className="sample-actions">
                  <button
                    className="btn btn--secondary btn--sm"
                    disabled={busy}
                    onClick={() => loadSamples()}
                  >
                    载入示例数据
                  </button>
                  <button className="btn btn--secondary btn--sm" disabled={busy} onClick={() => loadSamples("full")}>
                    载入 50 票完整示例
                  </button>
                </div>
              </div>
              <ul className="dataset-list dataset-list--order">{renderDatasetRow(orderKind)}</ul>
            </section>

            <section className="panel">
              <div className="panel-head panel-head--split">
                <div>
                  <h2>配套数据</h2>
                  <p className="panel-sub">
                    报价、箱型规格、产品体积和适配矩阵。参考数据随系统内置，可单独替换。
                  </p>
                </div>
                <div className="panel-actions panel-actions--compact">
                  <span className="panel-note">
                    必填 {supportReadyCount}/{supportRequiredCount}
                  </span>
                  <button className="btn btn--secondary btn--sm" disabled={busy} onClick={() => loadSamples("references")}>
                    使用内置参考数据
                  </button>
                  <button
                    className="btn btn--secondary btn--sm support-toggle"
                    aria-expanded={supportOpen}
                    onClick={() => setSupportOpen((open) => !open)}
                  >
                    {supportOpen ? "收起" : "展开"}
                    <Icon
                      name="chevron"
                      size={15}
                      className={supportOpen ? "is-open" : undefined}
                    />
                  </button>
                </div>
              </div>
              {supportOpen && (
                <>
                  <ul className="dataset-list dataset-list--grid">
                    {supportPrimary.map(renderDatasetRow)}
                  </ul>
                  <details className="reference-block">
                    <summary>
                      <span>参考数据</span>
                      <span className="reference-count">
                        {referenceReady}/{supportReference.length} 已就绪
                      </span>
                    </summary>
                    <ul className="dataset-list dataset-list--grid">
                      {supportReference.map(renderDatasetRow)}
                    </ul>
                  </details>
                </>
              )}
            </section>

            <div className="step-actions step-dock">
              <p className="panel-note">
                {ready
                  ? `全部 ${requiredCount} 项资料齐了，可以下一步。`
                  : `还差 ${requiredCount - readyCount} 项资料。`}
              </p>
              <button
                className="btn btn--primary"
                data-tour="next"
                disabled={!ready || busy || uploadCount > 0}
                onClick={() => setStep(2)}
              >
                下一步：参数设置
                <Icon name="arrow" size={15} />
              </button>
            </div>
          </>
        )}

        {step === 2 && (
          <>
            <section className="panel" data-tour="suppliers">
              <div className="panel-head">
                <div>
                  <h2>供应商范围</h2>
                  <p className="panel-sub">勾选参与比价的供应商；至少保留一家。</p>
                </div>
              </div>
              {suppliers.length ? (
                <>
                  <div className="scope-options">
                    {suppliers.map((supplier) => {
                      const active = selectedSuppliers.includes(supplier.supplier_id);
                      return (
                        <div className="supplier-scope-item" key={supplier.supplier_id}>
                          <button
                            className={`scope-chip ${active ? "is-active" : ""}`}
                            aria-pressed={active}
                            onClick={() => toggleSupplier(supplier.supplier_id)}
                          >
                            <span className="scope-check" aria-hidden="true">
                              {active && <Icon name="check" size={12} />}
                            </span>
                            <span>
                              {supplier.supplier_id} · {supplier.supplier_name}
                            </span>
                            <span className="scope-meta">{supplier.rows} 行</span>
                          </button>
                          <button className="btn btn--ghost btn--sm"
                            aria-label={`移除供应商 ${supplier.supplier_id}`}
                            onClick={() => setRemovedSuppliers((previous) => new Set([...previous, supplier.supplier_id]))}>
                            <Icon name="close" size={14} />
                          </button>
                        </div>
                      );
                    })}
                  </div>
                  <div className="panel-actions scope-actions">
                    <button
                      className="btn btn--ghost btn--sm"
                      onClick={() =>
                        setSupplierScope(suppliers.map((item) => item.supplier_id))
                      }
                    >
                      全选
                    </button>
                    <button
                      className="btn btn--ghost btn--sm"
                      onClick={() => setSupplierScope([])}
                    >
                      清空
                    </button>
                    <span className="panel-note">
                      已选 {selectedSuppliers.length}/{suppliers.length} 家
                    </span>
                  </div>
                </>
              ) : (
                <p className="panel-note">当前没有报价供应商，请先在数据准备导入报价。</p>
              )}
              {removedSuppliers.size > 0 && (
                <div className="panel-actions">
                  <button className="btn btn--ghost btn--sm" onClick={() => setRemovedSuppliers(new Set())}>
                    恢复已移除的供应商
                  </button>
                </div>
              )}
            </section>
            <section className="panel">
              <div className="panel-head panel-head--split">
                <div>
                  <h2>分析参数</h2>
                  <p className="panel-sub">
                    整批统一生效，只影响下一次计算，不改已经算过的结果。
                  </p>
                </div>
              </div>
              <div className="param-grid">
                <label className={`field ${alphaValid ? "" : "field--invalid"}`} data-tour="alpha">
                  <span className="field-label">装箱折扣 α</span>
                  <input
                    value={alpha}
                    inputMode="decimal"
                    aria-invalid={!alphaValid}
                    onChange={(event) => setAlpha(event.target.value)}
                  />
                  <span className="field-help">
                    箱内容积按 α 打折；取值 0 &lt; α ≤ 1，默认 0.80。
                  </span>
                  {!alphaValid && (
                    <span className="field-error">请输入大于 0 且不超过 1 的数字</span>
                  )}
                </label>
                <label className="field" data-tour="origin">
                  <span className="field-label">默认起点城市</span>
                  <input value={origin} onChange={(event) => setOrigin(event.target.value)} />
                  <span className="field-help">订单里没有出发城市，整批统一用这里填的。</span>
                </label>
                <aside className="param-preview" aria-label="本次参数摘要">
                  <span className="param-preview-label">这次将使用</span>
                  <div>
                    <span>参与比价</span>
                    <b>{selectedSuppliers.length} 家供应商</b>
                  </div>
                  <div>
                    <span>起点</span>
                    <b>{origin.trim() || "—"}</b>
                  </div>
                  <div>
                    <span>装箱折扣</span>
                    <b>α {alpha || "—"}</b>
                  </div>
                  <div>
                    <span>资料</span>
                    <b>
                      {readyCount}/{requiredCount}
                    </b>
                  </div>
                  <p>运行后另存为新批次，旧结果不会被改写。</p>
                </aside>
              </div>
              <details className="inline-details">
                <summary>参数如何生效</summary>
                <ol className="fact-list fact-list--inline">
                  <li>
                    <span className="fact-no">01</span>
                    <div>
                      <h3>可用容量</h3>
                      <p>箱内几何容积乘 α 得到有效容积，用于体积过滤和容量推算；报价的体积档按箱型标称容积匹配。</p>
                    </div>
                  </li>
                  <li>
                    <span className="fact-no">02</span>
                    <div>
                      <h3>出发城市</h3>
                      <p>报价按「供应商、温区、体积档、起点到目的」匹配，起点填错就查不到价。</p>
                    </div>
                  </li>
                  <li>
                    <span className="fact-no">03</span>
                    <div>
                      <h3>保存这次计算</h3>
                      <p>运行后会把当时用的数据、参数和规则存一份快照；以后再传新文件，只影响下一次计算。</p>
                    </div>
                  </li>
                </ol>
              </details>
              <div className="panel-actions">
                <button className="btn btn--ghost" onClick={() => setStep(1)}>
                  上一步
                </button>
              </div>
            </section>

            <div className="step-actions step-dock">
              <p className="panel-note">
                {selectedSuppliers.length
                  ? `${selectedSuppliers.length} 家供应商参与比价 · 起点 ${origin.trim() || "—"} · α ${alpha || "—"}`
                  : "至少选择一家供应商才能运行。"}
              </p>
              <button
                className="btn btn--primary"
                data-tour="run"
                disabled={
                  busy ||
                  !alphaValid ||
                  !origin.trim() ||
                  uploadCount > 0 ||
                  (suppliersQuery.isPending && quoteIds.length > 0)
                }
                onClick={runBatch}
              >
                {busy ? "模拟中…" : "运行模拟"}
                {!busy && <Icon name="arrow" size={15} />}
              </button>
            </div>
          </>
        )}

        {step === 3 && batch && (
          <ResultView key={batch.batch_id} payload={batch} onChange={setBatch} onNext={() => setStep(4)} />
        )}

        {step === 4 && batch && (
          <ExportView
            payload={batch}
            stale={inputsDiffer && !search.has("batch")}
            onChange={setBatch}
            onBack={() => setStep(3)}
            onToast={showToast}
          />
        )}
          </div>
        </div>
      </div>
      {previewData && (
        <PreviewModal data={previewData} onClose={() => setPreviewData(null)} />
      )}
      {editor && (
        <OrderEditor
          editor={editor}
          hidden={hiddenColumns}
          busy={busy}
          onChange={setEditor}
          onOpenColumns={() => setColumnsOpen(true)}
          onSave={saveEditor}
          onClose={() => setEditor(null)}
        />
      )}
      {columnsOpen && (
        <ColumnSettings
          columns={
            editor?.columns ??
            kindsQuery.data?.kinds.find((kind) => kind.key === "orders")?.columns ??
            []
          }
          hidden={hiddenColumns}
          onChange={saveHidden}
          onClose={() => setColumnsOpen(false)}
        />
      )}
      <Guide
        open={guideOpen}
        onClose={() => setGuideOpen(false)}
        onStart={startGuideStep}
        onTour={startTour}
        context={{
          ready,
          readyCount,
          requiredCount,
          hasBatch: Boolean(batch),
          released: Boolean(released),
        }}
      />
      {tourOpen && (
        <Tour steps={tourSteps} onClose={() => setTourOpen(false)} />
      )}
      {toast && (
        <div className="toast" role="status" aria-live="polite">
          <Icon name="check" size={15} />
          {toast}
        </div>
      )}
    </div>
  );
}

function PreviewModal({
  data,
  onClose,
}: {
  data: DatasetPreview;
  onClose: () => void;
}) {
  const dialogRef = useDialog(onClose);
  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div
        ref={dialogRef}
        className="modal modal--wide"
        role="dialog"
        aria-modal="true"
        aria-labelledby="preview-title"
        onClick={(event) => event.stopPropagation()}
      >
        <header className="modal-head">
          <div>
            <h2 id="preview-title">{data.label} · 在线预览</h2>
            <p className="panel-note">
              {data.filename} · 共 {data.total} 行，显示前 {data.rows.length} 行
            </p>
          </div>
          <button className="btn btn--ghost btn--sm" onClick={onClose}>
            关闭
          </button>
        </header>
        {data.notes.length > 0 && (
          <ul className="modal-notes">
            {data.notes.map((note, index) => (
              <li key={index}>{note}</li>
            ))}
          </ul>
        )}
        <div className="table-wrap table-wrap--tall">
          <table className="data-table data-table--compact">
            <thead>
              <tr>
                {data.columns.map((column) => (
                  <th key={column.key} title={column.note}>
                    {column.cn}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {data.rows.map((row, rowIndex) => (
                <tr key={rowIndex}>
                  {data.columns.map((column) => (
                    <td key={column.key} className="mono">
                      {String(row[column.key] ?? "")}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

function OrderEditor({
  editor,
  hidden,
  busy,
  onChange,
  onOpenColumns,
  onSave,
  onClose,
}: {
  editor: EditorState;
  hidden: Set<string>;
  busy: boolean;
  onChange: (next: EditorState) => void;
  onOpenColumns: () => void;
  onSave: () => void;
  onClose: () => void;
}) {
  const dialogRef = useDialog(onClose);
  const visibleCount = editor.columns.filter(
    (column) => !hidden.has(column.key),
  ).length;
  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div
        ref={dialogRef}
        className="modal modal--wide"
        role="dialog"
        aria-modal="true"
        aria-labelledby="editor-title"
        onClick={(event) => event.stopPropagation()}
      >
        <header className="modal-head">
          <div>
            <h2 id="editor-title">在线编辑订单 · {editor.rows.length} 行</h2>
            <p className="panel-note">
              全部 35 列可编辑；当前显示 {visibleCount} 列。隐藏只影响网页，导出仍为
              35 列。保存后需新建批次才能使用新订单数据。
            </p>
          </div>
          <div className="modal-head-actions">
            <button className="btn btn--secondary btn--sm" onClick={onOpenColumns}>
              列设置
            </button>
            <button className="btn btn--ghost btn--sm" onClick={onClose}>
              关闭
            </button>
          </div>
        </header>
        <Suspense
          fallback={<div className="order-grid-loading">准备编辑器…</div>}
        >
          <OrderGrid
            columns={editor.columns}
            rows={editor.rows}
            hidden={hidden}
            onChange={(rows) => onChange({ ...editor, rows })}
          />
        </Suspense>
        <footer className="modal-actions">
          <span className="panel-note">保存后需新建批次才能使用新订单数据。</span>
          <button className="btn btn--ghost" onClick={onClose}>
            取消
          </button>
          <button className="btn btn--primary" disabled={busy} onClick={onSave}>
            {busy ? "保存中…" : "保存订单"}
          </button>
        </footer>
      </div>
    </div>
  );
}

function ColumnSettings({
  columns,
  hidden,
  onChange,
  onClose,
}: {
  columns: DatasetKindColumn[];
  hidden: Set<string>;
  onChange: (next: Set<string>) => void;
  onClose: () => void;
}) {
  const dialogRef = useDialog(onClose);
  const [draft, setDraft] = useState<Set<string>>(new Set(hidden));
  function toggle(key: string) {
    setDraft((previous) => {
      const next = new Set(previous);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  }
  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div
        ref={dialogRef}
        className="modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="columns-title"
        onClick={(event) => event.stopPropagation()}
      >
        <header className="modal-head">
          <div>
            <h2 id="columns-title">列显隐设置</h2>
            <p className="panel-note">
              勾选即显示；设置保存在本机浏览器，导出恒为 35 列。
            </p>
          </div>
          <button className="btn btn--ghost btn--sm" onClick={onClose}>
            关闭
          </button>
        </header>
        <div className="panel-actions">
          <button
            className="btn btn--secondary btn--sm"
            onClick={() => setDraft(new Set())}
          >
            全显
          </button>
          <button
            className="btn btn--secondary btn--sm"
            onClick={() => setDraft(new Set(columns.map((column) => column.key)))}
          >
            全隐
          </button>
          <span className="panel-note">共 {columns.length} 列</span>
        </div>
        {columns.length === 0 ? (
          <p className="panel-note">列信息尚未加载。</p>
        ) : (
          <div className="column-list">
            {columns.map((column) => (
              <label className="check" key={column.key}>
                <input
                  type="checkbox"
                  checked={!draft.has(column.key)}
                  onChange={() => toggle(column.key)}
                />
                <span>{column.cn}</span>
              </label>
            ))}
          </div>
        )}
        <footer className="modal-actions">
          <button className="btn btn--ghost" onClick={onClose}>
            取消
          </button>
          <button
            className="btn btn--primary"
            onClick={() => {
              onChange(draft);
              onClose();
            }}
          >
            应用并记住
          </button>
        </footer>
      </div>
    </div>
  );
}

function DatasetRow({
  kind,
  description,
  versions,
  loading,
  selected,
  warnings,
  onUpload,
  onTemplate,
  onPreview,
  onClear,
  onEdit,
  onToggle,
  emphasis,
}: {
  kind: KindSpec;
  description: string;
  versions: DatasetVersion[];
  loading: boolean;
  selected: number[];
  warnings: string[];
  onUpload: (files: File[]) => void;
  onTemplate: () => void;
  onPreview: (versionId?: number) => void;
  onClear: () => void;
  onEdit?: () => void;
  onToggle?: (id: number) => void;
  emphasis?: boolean;
}) {
  const latest =
    versions.find((version) => selected.includes(version.id)) ?? versions[0];
  const isReady = selected.length > 0;
  return (
    <li
      className={`dataset-row ${
        isReady ? "is-ready" : kind.optional ? "is-optional" : "is-missing"
      } ${kind.multi ? "dataset-row--wide" : ""}`}
      data-tour={kind.key === "orders" ? "dataset-row" : undefined}
      onDragOver={(event) => {
        event.preventDefault();
        event.currentTarget.classList.add("is-dragging");
      }}
      onDragLeave={(event) => event.currentTarget.classList.remove("is-dragging")}
      onDrop={(event) => {
        event.preventDefault();
        event.currentTarget.classList.remove("is-dragging");
        const files = Array.from(event.dataTransfer.files);
        if (files.length) onUpload(files);
      }}
    >
      <span className="dataset-dot" aria-hidden="true" />
      <div className="dataset-id">
        <h3>
          {kind.label}
          {kind.reference && <span className="tag">参考</span>}
          {kind.optional && <span className="tag tag--ghost">可选</span>}
        </h3>
        <p>{description}</p>
      </div>
      <div className="dataset-version">
        {loading ? (
          <span className="cell-muted">读取中…</span>
        ) : latest ? (
          <>
            <span className="dataset-state dataset-state--ok">已就绪</span>
            <span className="dataset-version-line">
              <span className="mono cell-strong">v{latest.id}</span>
              <span className="dataset-meta">{latest.rows} 行</span>
            </span>
            <span className="dataset-meta mono">
              {latest.uploaded_at.slice(5, 16).replace("T", " ")}
            </span>
          </>
        ) : (
          <>
            <span
              className={`dataset-state ${
                kind.optional ? "dataset-state--optional" : "dataset-state--missing"
              }`}
            >
              {kind.optional ? "可选" : "未导入"}
            </span>
            <span className="dataset-drop-hint">拖入文件或点「上传」</span>
          </>
        )}
      </div>
      <label
        className={`btn ${emphasis ? "btn--primary" : "btn--quiet"} dataset-upload`}
      >
        <Icon name="upload" size={15} />
        <span>上传</span>
        <span className="sr-only">{kind.label}</span>
        <input
          type="file"
          accept=".csv,.xlsx"
          multiple={kind.multi}
          onChange={(event) => {
            const files = Array.from(event.target.files ?? []);
            if (files.length) onUpload(files);
            event.target.value = "";
          }}
        />
      </label>
      <div className="dataset-actions">
        <button className="btn btn--link btn--sm" onClick={onTemplate}>
          下载模板
        </button>
        <button className="btn btn--link btn--sm" disabled={!latest} onClick={() => onPreview()}>
          预览
        </button>
        {onEdit && (
          <button className="btn btn--link btn--sm" disabled={!latest} onClick={onEdit}>
            编辑
          </button>
        )}
        <button
          className="btn btn--link btn--sm dataset-action--danger"
          disabled={!versions.length}
          onClick={onClear}
        >
          清空
        </button>
      </div>
      {kind.multi && versions.length > 0 && (
        <div className="dataset-versions">
          <p className="dataset-versions-title">参与模拟的报价版本</p>
          <div className="check-list">
            {versions.map((version) => (
              <div className="row-actions" key={version.id}>
                <label className="check">
                  <input
                    type="checkbox"
                    checked={selected.includes(version.id)}
                    onChange={() => onToggle?.(version.id)}
                  />
                  <span className="mono">v{version.id}</span>
                  <span className="cell-muted">
                    {version.rows} 行 · {version.sha256.slice(0, 8)}
                  </span>
                </label>
                <button className="btn btn--link btn--sm" onClick={() => onPreview(version.id)}>
                  查看 v{version.id}
                </button>
              </div>
            ))}
          </div>
        </div>
      )}
      {warnings.length > 0 && (
        <div className="dataset-warnings" role="status">
          <span className="dataset-warnings-title">上传时的提醒</span>
          <ul>
            {warnings.slice(0, 3).map((warning, index) => (
              <li key={`${kind.key}-warning-${index}`}>{warning}</li>
            ))}
            {warnings.length > 3 && <li>另有 {warnings.length - 3} 条提示</li>}
          </ul>
        </div>
      )}
    </li>
  );
}

type BulkItem = {
  order_id: string;
  expected_order_version: number;
  changes: unknown;
};

function selectedOf(item: OrderComparison) {
  return (
    item.proposals.find((proposal) => proposal.proposal_id === item.selected_proposal_id) ??
    item.proposals.find(
      (proposal) => proposal.supplier_id === item.selected_supplier_id && proposal.complete,
    )
  );
}

type OrderState = "blocked" | "pending" | "no-plan" | "incomplete" | "complete";

function orderState(item: OrderComparison, proposal: Proposal | undefined): OrderState {
  if (!item.bookable) return "blocked";
  if (item.selection_pending) return "pending";
  if (!proposal) return "no-plan";
  if (proposal.complete || proposal.manual_quote?.released) return "complete";
  return "incomplete";
}

function boxSummary(proposal: Proposal | undefined): string {
  if (!proposal) return "";
  const counts = new Map<string, number>();
  for (const segment of proposal.segments) {
    for (const part of segment.parts) {
      counts.set(part.box_id, (counts.get(part.box_id) ?? 0) + part.n_boxes);
    }
  }
  return [...counts.entries()]
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([box, boxes]) => `${box} × ${boxes}`)
    .join(" · ");
}

function OrderDetails({ batchId, comparison }: { batchId: number; comparison: OrderComparison }) {
  const detail = useQuery({
    queryKey: ["order-detail", batchId, comparison.order_id],
    queryFn: () => api.orderDetail(batchId, comparison.order_id),
    staleTime: Infinity,
  });
  const selected = selectedOf(comparison);
  const priced = new Map(selected?.segments.map((item) => [item.segment.unit_id, item]));
  const segments = new Map(comparison.segments.flatMap((segment) =>
    segment.lines.map((line) => [line.line_no, segment] as const),
  ));
  const rows = detail.data?.rows ?? [];
  const overviewKeys = ["submitter", "sap_code", "drug_name", "zone_raw", "qty", "unit"];
  const columnLabels = new Map(detail.data?.columns.map((column) => [column.key, column.cn]));
  return (
    <div className="order-detail">
      {detail.isPending && <p role="status">正在加载原始订单明细…</p>}
      {detail.isError && (
        <div className="banner banner--error" role="alert">
          {detail.error.message}
          <button className="btn btn--secondary btn--sm" onClick={() => detail.refetch()}>重试</button>
        </div>
      )}
      {rows.length > 0 && (
        <>
          <div className="table-wrap">
            <table className="data-table data-table--compact detail-table">
              <caption className="sr-only">订单品规与装箱明细</caption>
              <thead>
                <tr>
                  <th>源数据行</th>
                  {overviewKeys.map((key) => <th key={key}>{columnLabels.get(key) ?? key}</th>)}
                  <th>模拟温区</th>
                  <th>推荐箱型 × 箱数</th>
                  <th>单箱金额（元）</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => {
                  const segment = segments.get(row.line_no);
                  const parts = segment ? priced.get(segment.unit_id)?.parts : undefined;
                  return (
                    <tr key={row.line_no}>
                      <td>{row.line_no}</td>
                      {overviewKeys.map((key) => <td key={key}>{String(row[key] || "—")}</td>)}
                      <td>{segment?.zone_label ?? "未参与装箱"}</td>
                      <td>{parts?.map((part) => `${part.box_id} × ${part.n_boxes}`).join(" / ") || "—"}</td>
                      <td>{parts?.map((part) => part.unit_price ?? "—").join(" / ") || "—"}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          {rows.some((row) => row.backup_need_review) && (
            <p className="panel-note">部分订单行的 Backup 联系信息待人工复核。</p>
          )}
          <details>
            <summary>查看原始订单全部 35 列</summary>
            <div className="table-wrap">
              <table className="data-table data-table--compact detail-table">
                <thead><tr>
                  {detail.data?.columns.map((column) => <th key={column.key}>{column.cn}</th>)}
                </tr></thead>
                <tbody>
                  {rows.map((row) => (
                    <tr key={row.line_no}>
                      {detail.data?.columns.map((column) => (
                        <td key={column.key}>{String(row[column.key] ?? "")}</td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </details>
        </>
      )}
    </div>
  );
}

function BatchSegmentEditor({
  payload, orders, busy, onApply, onClose,
}: {
  payload: BatchPayload;
  orders: OrderComparison[];
  busy: boolean;
  onApply: (items: BulkItem[]) => Promise<void>;
  onClose: () => void;
}) {
  const dialogRef = useDialog(onClose);
  const [draft, setDraft] = useState<Record<string, { box_id: string; n_boxes: string }>>({});
  const [zone, setZone] = useState("");
  const [quickBox, setQuickBox] = useState("");
  const [quickQty, setQuickQty] = useState("");
  const ordersWithPlans = orders.filter((order) => {
    const selected = selectedOf(order);
    return selected?.complete && !selected.manual_quote?.released;
  });
  const queries = useQueries({
    queries: ordersWithPlans.map((order) => ({
      queryKey: ["order-options", payload.batch_id, order.order_id],
      queryFn: () => api.orderOptions(payload.batch_id, order.order_id),
    })),
  });
  const rows = ordersWithPlans.flatMap((order, index) => {
    const selected = selectedOf(order);
    return selected?.segments.flatMap(({ segment, parts }) => {
      if (parts.length !== 1) return [];
      const [part] = parts;
      const options = queries[index].data?.boxes[selected.supplier_id]?.[segment.zone_id] ?? [];
      return [{ order, selected, segment, part, options }];
    }) ?? [];
  });
  const zones = new Map(rows.map(({ segment }) => [segment.zone_id, segment.zone_label]));
  const boxOptions = Array.from(new Set(rows
    .filter(({ segment }) => !zone || segment.zone_id === zone)
    .flatMap(({ options }) => options.filter((box) => box.has_rate).map((box) => box.box_id)))).sort();
  const loading = queries.some((query) => query.isPending);
  const failed = queries.some((query) => query.isError);
  const validQty = (value: string) => Number.isSafeInteger(Number(value)) && Number(value) > 0;
  function fill(field: "box_id" | "n_boxes", value: string) {
    const next = { ...draft };
    for (const { segment, part, options } of rows) {
      if (zone && segment.zone_id !== zone) continue;
      if (field === "box_id" && !options.some((box) => box.box_id === value && box.has_rate)) continue;
      next[segment.unit_id] = {
        ...(next[segment.unit_id] ?? { box_id: part.box_id, n_boxes: String(part.n_boxes) }),
        [field]: value,
      };
    }
    setDraft(next);
  }
  const changes = rows.filter(({ segment, part }) => {
    const value = draft[segment.unit_id];
    return value && (value.box_id !== part.box_id || Number(value.n_boxes) !== part.n_boxes);
  });
  function apply() {
    const items = new Map<string, BulkItem & {
      changes: { segments: { unit_id: string; box_id: string; n_boxes: number }[] };
    }>();
    for (const { order, segment } of changes) {
      const item = items.get(order.order_id) ?? {
        order_id: order.order_id,
        expected_order_version: payload.order_versions[order.order_id] ?? 1,
        changes: { segments: [] },
      };
      const value = draft[segment.unit_id];
      item.changes.segments.push({ unit_id: segment.unit_id, box_id: value.box_id, n_boxes: Number(value.n_boxes) });
      items.set(order.order_id, item);
    }
    void onApply([...items.values()]);
  }
  return (
    <div className="modal-backdrop" onClick={busy ? undefined : onClose}>
      <div ref={dialogRef} className="modal modal--wide" role="dialog" aria-modal="true"
        aria-labelledby="batch-edit-title" onClick={(event) => event.stopPropagation()}>
        <header className="modal-head">
          <div>
            <h2 id="batch-edit-title">批量逐段编辑</h2>
            <p className="panel-note">可编辑已选方案中的单一箱型段。统一填入箱型时，只更新有该箱型报价的段。</p>
          </div>
          <button className="btn btn--ghost btn--sm" disabled={busy} onClick={onClose}>关闭</button>
        </header>
        <div className="batch-row">
          <label className="field"><span className="field-label">统一填入的温区</span>
            <select value={zone} onChange={(event) => { setZone(event.target.value); setQuickBox(""); }}>
              <option value="">全部温区</option>
              {[...zones].map(([id, label]) => <option value={id} key={id}>{label}</option>)}
            </select>
          </label>
          <label className="field"><span className="field-label">统一箱型</span>
            <select value={quickBox} onChange={(event) => setQuickBox(event.target.value)}>
              <option value="">选择箱型</option>
              {boxOptions.map((box) => <option key={box}>{box}</option>)}
            </select>
          </label>
          <button className="btn btn--secondary btn--sm" disabled={!quickBox || busy || loading} onClick={() => fill("box_id", quickBox)}>填入箱型</button>
          <label className="field"><span className="field-label">统一箱数</span>
            <input type="number" min={1} value={quickQty} onChange={(event) => setQuickQty(event.target.value)} />
          </label>
          <button className="btn btn--secondary btn--sm" disabled={!validQty(quickQty) || busy || loading} onClick={() => fill("n_boxes", quickQty)}>填入箱数</button>
        </div>
        {loading && <p role="status">正在读取箱型选项…</p>}
        {failed && <p role="alert">部分箱型选项读取失败，请关闭后重试。</p>}
        {!rows.length && <p className="panel-note">已选订单没有可批量编辑的温区段。</p>}
        {!!rows.length && (
          <div className="table-wrap table-wrap--tall">
            <table className="data-table data-table--compact detail-table">
              <thead><tr><th>订单</th><th>供应商</th><th>温区</th><th>箱型</th><th>箱数</th></tr></thead>
              <tbody>
                {rows.map(({ order, selected, segment, part, options }) => {
                  const value = draft[segment.unit_id] ?? { box_id: part.box_id, n_boxes: String(part.n_boxes) };
                  const label = `${order.order_id} ${segment.zone_label}`;
                  const available = options.filter((box) => box.has_rate);
                  return (
                    <tr key={segment.unit_id}>
                      <td>{order.order_id}</td><td>{selected.supplier_id}</td><td>{segment.zone_label}</td>
                      <td>
                        <select aria-label={`${label} 箱型`} value={value.box_id} disabled={busy || loading || failed}
                          onChange={(event) => setDraft({ ...draft, [segment.unit_id]: { ...value, box_id: event.target.value } })}>
                          {!available.some((box) => box.box_id === part.box_id) && <option>{part.box_id}</option>}
                          {available.map((box) => <option key={box.box_id} value={box.box_id}>{box.box_id}</option>)}
                        </select>
                      </td>
                      <td>
                        <input aria-label={`${label} 箱数`} type="number" min={1} value={value.n_boxes} disabled={busy || loading || failed}
                          onChange={(event) => setDraft({ ...draft, [segment.unit_id]: { ...value, n_boxes: event.target.value } })} />
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
        <footer className="panel-actions">
          <button className="btn btn--primary" onClick={apply}
            disabled={busy || loading || failed || !changes.length || changes.some(({ segment }) => !validQty(draft[segment.unit_id].n_boxes))}>
            应用并计算
          </button>
        </footer>
      </div>
    </div>
  );
}

function ResultView({
  payload,
  onChange,
  onNext,
}: {
  payload: BatchPayload;
  onChange: (payload: BatchPayload) => void;
  onNext: () => void;
}) {
  const [detailIds, setDetailIds] = useState<Set<string>>(new Set());
  const [openId, setOpenId] = useState<string | null>(null);
  const [manualId, setManualId] = useState<string | null>(null);
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [query, setQuery] = useState("");
  const [batchOpen, setBatchOpen] = useState(false);
  const [statusFilter, setStatusFilter] = useState<
    "all" | "pending" | "no-plan" | "blocked" | "incomplete" | "complete"
  >("all");
  const [batchSupplier, setBatchSupplier] = useState("");
  const [batchZone, setBatchZone] = useState("");
  const [batchBox, setBatchBox] = useState("");
  const [batchQty, setBatchQty] = useState("1");
  const [bulkItems, setBulkItems] = useState<BulkItem[]>([]);
  const [bulkResults, setBulkResults] = useState<BulkItemResult[]>([]);
  const [bulkBusy, setBulkBusy] = useState(false);
  const [bulkError, setBulkError] = useState("");
  const [bulkPreview, setBulkPreview] = useState<BulkResult | null>(null);
  const [batchEditOpen, setBatchEditOpen] = useState(false);
  const result = payload.result;
  const summary = result.cost_summary;
  const comparison = openId
    ? result.comparisons.find((item) => item.order_id === openId) ?? null
    : null;

  const anomaliesByOrder = new Map<string, typeof result.anomalies>();
  for (const anomaly of result.anomalies) {
    const existing = anomaliesByOrder.get(anomaly.order_id);
    if (existing) existing.push(anomaly);
    else anomaliesByOrder.set(anomaly.order_id, [anomaly]);
  }

  function isAbnormal(item: OrderComparison) {
    const selected = selectedOf(item);
    return (
      !item.bookable ||
      item.selection_pending ||
      !selected ||
      (!selected.complete && !selected.manual_quote?.released)
    );
  }
  const segments = result.comparisons.reduce(
    (count, item) => count + item.segments.length,
    0,
  );
  const completeCount = result.comparisons.filter(
    (item) => selectedOf(item)?.complete,
  ).length;
  const manualCount = result.comparisons.filter((item) =>
    item.proposals.some(
      (proposal) => proposal.is_selected && proposal.manual_quote?.released,
    ),
  ).length;
  const zoneOptions = Array.from(
    new Map(
      result.comparisons.flatMap((item) =>
        item.segments.map((segment) => [segment.zone_id, segment.zone_label] as const),
      ),
    ).entries(),
  ).map(([zone_id, label]) => ({ zone_id, label }));

  const stateCounts: Record<string, number> = {
    all: result.comparisons.length,
    pending: 0,
    "no-plan": 0,
    blocked: 0,
    incomplete: 0,
    complete: 0,
  };
  for (const item of result.comparisons) {
    const state = orderState(item, selectedOf(item));
    if (state === "pending") stateCounts.pending += 1;
    else if (state === "no-plan") stateCounts["no-plan"] += 1;
    else if (state === "blocked") stateCounts.blocked += 1;
    else if (state === "incomplete") stateCounts.incomplete += 1;
    else if (state === "complete") stateCounts.complete += 1;
  }
  const normalizedQuery = query.trim().toLowerCase();
  const visibleComparisons = result.comparisons.filter((item) => {
    if (normalizedQuery && !item.order_id.toLowerCase().includes(normalizedQuery)) {
      return false;
    }
    if (statusFilter === "all") return true;
    return orderState(item, selectedOf(item)) === statusFilter;
  });

  function togglePick(orderId: string) {
    setPicked((previous) => {
      const next = new Set(previous);
      if (next.has(orderId)) next.delete(orderId);
      else next.add(orderId);
      return next;
    });
  }
  function selectAll() {
    setPicked(new Set(result.comparisons.map((item) => item.order_id)));
  }
  function invertPicked() {
    setPicked(
      new Set(
        result.comparisons
          .filter((item) => !picked.has(item.order_id))
          .map((item) => item.order_id),
      ),
    );
  }
  function pickAbnormal() {
    setPicked(new Set(result.comparisons.filter(isAbnormal).map((item) => item.order_id)));
  }
  function buildItems(kind: "supplier" | "box"): BulkItem[] {
    const items: BulkItem[] = [];
    for (const orderId of picked) {
      const item = result.comparisons.find((row) => row.order_id === orderId);
      if (!item) continue;
      const expected = payload.order_versions[orderId] ?? 1;
      if (kind === "supplier") {
        if (!batchSupplier) continue;
        items.push({
          order_id: orderId,
          expected_order_version: expected,
          changes: { selected_supplier: batchSupplier },
        });
      } else {
        const quantity = Number(batchQty);
        if (!batchBox.trim() || !Number.isSafeInteger(quantity) || quantity < 1) continue;
        const chosen = batchZone
          ? item.segments.filter((segment) => segment.zone_id === batchZone)
          : item.segments;
        if (!chosen.length) continue;
        items.push({
          order_id: orderId,
          expected_order_version: expected,
          changes: {
            segments: chosen.map((segment) => ({
              unit_id: segment.unit_id,
              box_id: batchBox,
              n_boxes: quantity,
            })),
          },
        });
      }
    }
    return items;
  }
  async function previewBulk(items: BulkItem[]) {
    if (!items.length) {
      setBulkError("请先勾选订单，并确认批量内容。");
      return;
    }
    setBulkBusy(true);
    setBulkError("");
    try {
      const response = await api.bulkPreview(payload.batch_id, items);
      setBulkPreview(response);
      setBulkResults(response.results);
      const applied = new Set(response.results.filter((item) => item.status === "applied").map((item) => item.order_id));
      setBulkItems(items.filter((item) => applied.has(item.order_id)));
      setBatchEditOpen(false);
    } catch (exc) {
      setBulkError((exc as Error).message);
    } finally {
      setBulkBusy(false);
    }
  }
  async function applySupplier() {
    await previewBulk(buildItems("supplier"));
  }
  async function applyBox() {
    await previewBulk(buildItems("box"));
  }
  async function saveBulk() {
    if (!bulkItems.length) {
      setBulkError("请先应用一次批量修改，再保存。");
      return;
    }
    setBulkBusy(true);
    setBulkError("");
    try {
      const response = await api.bulkCommit(
        payload.batch_id,
        bulkItems,
        crypto.randomUUID(),
      );
      const fresh = await api.getBatch(payload.batch_id);
      onChange(fresh);
      setBulkResults(response.results);
      setBulkItems([]);
      setBulkPreview(null);
    } catch (exc) {
      setBulkError((exc as Error).message);
    } finally {
      setBulkBusy(false);
    }
  }
  const appliedCount = bulkResults.filter((item) => item.status === "applied").length;
  const conflictCount = bulkResults.filter((item) => item.status === "conflict").length;
  const rejectedCount = bulkResults.filter((item) => item.status === "rejected").length;
  const failures = bulkResults.filter((item) => item.status !== "applied");

  return (
    <>
      <section className="panel">
        <div className="panel-head">
          <div>
            <h2>成本概览</h2>
            <p className="panel-sub">金额按这次保存的结果计算，单位：元。</p>
          </div>
        </div>

        <div className="summary-grid">
          <div className="cost-figure" data-tour="cost">
            <span className="stat-label">当前方案成本</span>
            <span className="cost-number">¥ {yuan(summary.current_cents)}</span>
            <span className="cost-sub">
              最优 ¥{yuan(summary.best_cents)}
              <span aria-hidden="true"> · </span>
              最差 ¥{yuan(summary.worst_cents)}
            </span>
            {summary.gap_cents !== null && (
              <span
                className={`delta ${summary.gap_cents > 0 ? "delta--warn" : "delta--ok"}`}
              >
                {summary.gap_cents > 0
                  ? `高于最优 ¥${yuan(summary.gap_cents)}`
                  : "与最优方案一致"}
              </span>
            )}
          </div>
          <CostRange
            best={summary.best_cents}
            current={summary.current_cents}
            worst={summary.worst_cents}
          />
        </div>

        <div className="stat-strip">
          <div className="stat-strip-item">
            <span className="stat-label">订单 / 发运单元</span>
            <span className="stat-value">
              {result.comparisons.length}
              <small> / {segments}</small>
            </span>
          </div>
          <div className="stat-strip-item">
            <span className="stat-label">完整方案</span>
            <span className="stat-value">{completeCount}</span>
          </div>
          <div className="stat-strip-item">
            <span className="stat-label">需要你选择</span>
            <span className="stat-value">{summary.pending_selection}</span>
          </div>
          <div className="stat-strip-item">
            <span className="stat-label">红色错误</span>
            <span className="stat-value">{summary.blocked}</span>
          </div>
        </div>
        <p className="stat-note">
          已算出方案 {summary.covered} / {summary.total} · 没有可用方案{" "}
          {summary.no_plan} · 手动指定 {manualCount}
        </p>
      </section>

      <section className={`panel panel--batch ${batchOpen ? "is-open" : ""}`}>
        <div className="panel-head panel-head--split">
          <div>
            <h2>批量处理</h2>
            <p className="panel-sub">
              勾选订单后可批量改供应商或箱子/箱数；应用只预览，保存才真正生效。
            </p>
          </div>
          <div className="panel-actions panel-actions--compact">
            <span className={`panel-note ${picked.size ? "cell-strong" : ""}`}>
              已选 {picked.size} / {result.comparisons.length}
            </span>
            <button
              className="btn btn--secondary btn--sm"
              aria-expanded={batchOpen}
              onClick={() => setBatchOpen((open) => !open)}
            >
              {batchOpen ? "收起" : "展开"}
              <Icon name="chevron" size={15} className={batchOpen ? "is-open" : undefined} />
            </button>
          </div>
        </div>
        {batchOpen && (
          <>
        {!picked.size && (
          <p className="batch-hint">先在下方列表勾选订单，再改供应商或箱子/箱数。</p>
        )}
        <div className="batch-row">
          <label className="field field--inline">
            <span className="field-label">批量供应商</span>
            <select
              value={batchSupplier}
              onChange={(event) => setBatchSupplier(event.target.value)}
            >
              <option value="">选择供应商</option>
              {result.supplier_ids.map((supplierId) => (
                <option key={supplierId} value={supplierId}>
                  {supplierId}
                </option>
              ))}
            </select>
          </label>
          <button
            className="btn btn--secondary btn--sm"
            disabled={bulkBusy || !picked.size || !batchSupplier}
            onClick={applySupplier}
          >
            应用供应商
          </button>
        </div>
        <div className="batch-row">
          <label className="field field--inline">
            <span className="field-label">温度范围</span>
            <select
              value={batchZone}
              onChange={(event) => setBatchZone(event.target.value)}
            >
              <option value="">全部温度范围</option>
              {zoneOptions.map((zone) => (
                <option key={zone.zone_id} value={zone.zone_id}>
                  {zone.label}
                </option>
              ))}
            </select>
          </label>
          <label className="field field--inline">
            <span className="field-label">箱子编号</span>
            <input
              placeholder="如 BX28"
              value={batchBox}
              onChange={(event) => setBatchBox(event.target.value)}
            />
          </label>
          <label className="field field--inline">
            <span className="field-label">箱数</span>
            <input
              type="number"
              min={1}
              value={batchQty}
              onChange={(event) => setBatchQty(event.target.value)}
            />
          </label>
          <button
            className="btn btn--secondary btn--sm"
            disabled={bulkBusy || !picked.size || !batchBox.trim() || !batchQty}
            onClick={applyBox}
          >
            应用箱子/箱数
          </button>
          <button
            className="btn btn--primary btn--sm"
            disabled={bulkBusy || !bulkItems.length}
            onClick={saveBulk}
          >
            保存批量修改
          </button>
          <button className="btn btn--secondary btn--sm" disabled={bulkBusy || !picked.size}
            onClick={() => setBatchEditOpen(true)}>
            批量逐段编辑
          </button>
        </div>
          </>
        )}
        {bulkError && (
          <p className="banner banner--error" role="alert">
            {bulkError}
          </p>
        )}
        {bulkPreview && (
          <div className="banner banner--warn" role="status">
            <span>批量预览成本 ¥{yuan(bulkPreview.cost_summary.current_cents)}，请保存后进入校验与导出。</span>
            <button className="btn btn--ghost btn--sm" onClick={() => {
              setBulkPreview(null);
              setBulkItems([]);
              setBulkResults([]);
            }}>取消预览</button>
          </div>
        )}
        {bulkResults.length > 0 && (
          <p className="panel-note">
            已应用 {appliedCount} · 冲突 {conflictCount} · 拒绝 {rejectedCount}
            {failures.length > 0 && (
              <>
                ；失败：
                {failures
                  .map((item) => `${item.order_id}（${item.message ?? item.code ?? item.status}）`)
                  .join("；")}
              </>
            )}
          </p>
        )}
      </section>

      <section className="panel">
        <div className="panel-head panel-head--split">
          <div>
            <h2>逐单处理</h2>
            <p className="panel-sub">
              参与比价：{result.supplier_ids.join("、") || "—"}。「查看方案」选系统方案、改箱数；「手动指定」用于系统方案不适用时，直接填供应商、箱子和单价。
            </p>
          </div>
          <span className="panel-note">
            共 {result.comparisons.length} 张 · 需要选择 {summary.pending_selection} 张
          </span>
        </div>
        <div className="table-tools">
          <div className="filter-chips" role="group" aria-label="按状态筛选">
            {([
              ["all", "全部", stateCounts.all],
              ["pending", "需要选择", stateCounts.pending],
              ["no-plan", "没有方案", stateCounts["no-plan"]],
              ["blocked", "红色错误", stateCounts.blocked],
              ["incomplete", "方案不完整", stateCounts.incomplete],
              ["complete", "方案完整", stateCounts.complete],
            ] as const).map(([key, label, count]) => (
              <button
                key={key}
                className={`filter-chip ${statusFilter === key ? "is-active" : ""}`}
                aria-pressed={statusFilter === key}
                onClick={() => setStatusFilter(key)}
              >
                {label}
                <span className="filter-count">{count}</span>
              </button>
            ))}
          </div>
          <div className="table-tools-right">
            <button
              className="btn btn--quiet btn--sm"
              disabled={!result.comparisons.length}
              onClick={selectAll}
            >
              全选
            </button>
            <button
              className="btn btn--quiet btn--sm"
              disabled={!result.comparisons.length}
              onClick={invertPicked}
            >
              反选
            </button>
            <button
              className="btn btn--quiet btn--sm"
              disabled={!result.comparisons.length}
              onClick={pickAbnormal}
            >
              仅选异常
            </button>
            <button
              className="btn btn--quiet btn--sm"
              disabled={!picked.size}
              onClick={() => setPicked(new Set())}
            >
              清空
            </button>
            <label className="search-field">
              <Icon name="search" size={15} />
              <input
                type="search"
                aria-label="搜索订单号"
                placeholder="搜索订单号"
                value={query}
                onChange={(event) => setQuery(event.target.value)}
              />
            </label>
          </div>
        </div>
        <div className="table-wrap table-wrap--orders">
          <table className="data-table orders-table">
            <caption className="sr-only">每张订单的方案和处理状态</caption>
            <colgroup>
              <col className="col-check" />
              <col className="col-order" />
              <col className="col-plan" />
              <col className="col-boxes" />
              <col className="col-amount" />
              <col className="col-status" />
              <col className="col-actions" />
            </colgroup>
            <thead>
              <tr>
                <th aria-label="选择">
                  <input
                    type="checkbox"
                    aria-label="全选订单"
                    checked={
                      result.comparisons.length > 0 &&
                      picked.size === result.comparisons.length
                    }
                    onChange={(event) =>
                      event.target.checked
                        ? selectAll()
                        : setPicked(new Set())
                    }
                  />
                </th>
                <th>订单号</th>
                <th>方案 / 箱型</th>
                <th className="num">箱数</th>
                <th className="num">金额（元）</th>
                <th>状态</th>
                <th aria-label="操作" />
              </tr>
            </thead>
            <tbody>
              {visibleComparisons.map((item) => {
                const selected = selectedOf(item);
                const expanded = detailIds.has(item.order_id);
                return (
                  <Fragment key={item.order_id}>
                    <tr
                      className={picked.has(item.order_id) ? "row--picked" : undefined}
                    >
                      <td>
                        <input
                          type="checkbox"
                          aria-label={`选择 ${item.order_id}`}
                          checked={picked.has(item.order_id)}
                          onChange={() => togglePick(item.order_id)}
                        />
                      </td>
                      <td className="mono cell-strong order-id">{item.order_id}</td>
                      <td data-label="方案">
                        {item.selection_pending ? (
                          <span className="cell-muted">供应商待选择</span>
                        ) : selected ? (
                          <div className="plan-cell">
                            <span>
                              <b>{selected.supplier_id}</b>
                              <span className="plan-objective">
                                {OBJECTIVE_LABEL[selected.objective] ?? selected.objective}
                              </span>
                            </span>
                            <span className="plan-boxes mono">
                              {boxSummary(selected) || "—"}
                            </span>
                          </div>
                        ) : (
                          <span className="cell-muted">没有可用方案</span>
                        )}
                      </td>
                      <td data-label="箱数" className="num">
                        {selected?.box_count ?? "—"}
                      </td>
                      <td data-label="金额" className="num">
                        {item.selection_pending ? "—" : yuan(selected?.total_cents)}
                      </td>
                      <td data-label="状态">
                        <StatusBadge comparison={item} proposal={selected} />
                      </td>
                      <td className="cell-action">
                        <div className="row-actions">
                          <button
                            className="btn btn--quiet btn--sm"
                            aria-expanded={expanded}
                            onClick={() => setDetailIds((previous) => {
                              const next = new Set(previous);
                              if (next.has(item.order_id)) next.delete(item.order_id);
                              else next.add(item.order_id);
                              return next;
                            })}
                          >
                            {expanded ? "收起明细" : "订单明细"}
                          </button>
                          <button
                            className="link-arrow"
                            data-tour={item === result.comparisons[0] ? "order-action" : undefined}
                            onClick={() => setOpenId(item.order_id)}
                          >
                            查看方案
                            <Icon name="arrow" size={14} />
                          </button>
                          <button
                            className="btn btn--quiet btn--sm"
                            onClick={() => setManualId(item.order_id)}
                          >
                            手动指定
                          </button>
                        </div>
                      </td>
                    </tr>
                    {expanded && (
                      <tr className="order-detail-row">
                        <td colSpan={7}>
                          <OrderDetails batchId={payload.batch_id} comparison={item} />
                          {isAbnormal(item) && !!anomaliesByOrder.get(item.order_id)?.length && (
                            <details className="order-anomalies">
                              <summary>异常说明与修改意见</summary>
                              <ul className="modal-notes">
                                {anomaliesByOrder.get(item.order_id)?.map((anomaly, index) => (
                                  <li key={index}>
                                    {[anomaly.supplier_id, anomaly.message, anomaly.suggestion].filter(Boolean).join(" · ")}
                                  </li>
                                ))}
                              </ul>
                            </details>
                          )}
                        </td>
                      </tr>
                    )}
                  </Fragment>
                );
              })}
              {!visibleComparisons.length && (
                <tr>
                  <td colSpan={7}>
                    <div className="empty empty--inline">
                      <p className="empty-title">没有匹配的订单</p>
                      <p className="empty-text">换个状态或清空搜索再试。</p>
                    </div>
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>

      <div className="step-actions step-dock">
        <p className="panel-note">
          已显示 {visibleComparisons.length} / {result.comparisons.length} 张
          {picked.size > 0 && ` · 已选 ${picked.size} 张`}
          {bulkItems.length > 0 && " · 批量修改待保存"}
        </p>
        <button className="btn btn--primary" disabled={bulkBusy || bulkItems.length > 0} onClick={onNext}>
          下一步：校验与导出
          <Icon name="arrow" size={15} />
        </button>
      </div>

      {batchEditOpen && (
        <BatchSegmentEditor
          payload={payload}
          orders={result.comparisons.filter((item) => picked.has(item.order_id))}
          busy={bulkBusy}
          onApply={previewBulk}
          onClose={() => setBatchEditOpen(false)}
        />
      )}
      {comparison && (
        <OrderPanel
          payload={payload}
          comparison={comparison}
          onChange={onChange}
          onClose={() => setOpenId(null)}
        />
      )}
      {manualId && (
        <ManualModal
          payload={payload}
          orderId={manualId}
          onChange={onChange}
          onClose={() => setManualId(null)}
        />
      )}
    </>
  );
}

function ManualModal({
  payload,
  orderId,
  onChange,
  onClose,
}: {
  payload: BatchPayload;
  orderId: string;
  onChange: (payload: BatchPayload) => void;
  onClose: () => void;
}) {
  const comparison = payload.result.comparisons.find((item) => item.order_id === orderId);
  const selected =
    comparison?.proposals.find(
      (proposal) => proposal.proposal_id === comparison.selected_proposal_id,
    ) ??
    comparison?.proposals.find(
      (proposal) => proposal.supplier_id === comparison.selected_supplier_id,
    );
  const options = useQuery({
    queryKey: ["order-options", payload.batch_id, orderId],
    queryFn: () => api.orderOptions(payload.batch_id, orderId),
  });
  const [supplierId, setSupplierId] = useState("");
  const [rows, setRows] = useState<Record<string, { box: string; n: string; price: string }>>({});
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const dialogRef = useDialog(onClose);

  useEffect(() => {
    if (!options.data) return;
    setSupplierId(
      (previous) =>
        previous || selected?.supplier_id || options.data.suppliers[0]?.supplier_id || "",
    );
  }, [options.data, selected?.supplier_id]);

  useEffect(() => {
    if (!options.data) return;
    const next: Record<string, { box: string; n: string; price: string }> = {};
    options.data.zones.forEach((zone) => {
      const fromSelected =
        selected?.supplier_id === supplierId
          ? selected?.segments.find((item) => item.segment.zone_id === zone.zone_id)
          : undefined;
      const boxes = options.data.boxes[supplierId]?.[zone.zone_id] ?? [];
      next[zone.zone_id] = {
        box: fromSelected?.parts[0]?.box_id ?? boxes[0]?.box_id ?? "",
        n: String(fromSelected?.parts[0]?.n_boxes ?? 1),
        price: selected?.manual_quote?.released && fromSelected?.parts[0] && !fromSelected.parts[0].band_id
          ? fromSelected.parts[0].unit_price ?? ""
          : "",
      };
    });
    setRows(next);
  }, [options.data, supplierId, selected]);

  function update(zoneId: string, key: "box" | "n" | "price", value: string) {
    setRows((previous) => ({
      ...previous,
      [zoneId]: { ...(previous[zoneId] ?? { box: "", n: "1", price: "" }), [key]: value },
    }));
  }

  async function submit() {
    if (!options.data) return;
    setError("");
    if (!reason.trim()) {
      setError("手动指定或补价必须填写原因。");
      return;
    }
    if (!options.data.zones.length) {
      setError("该订单没有可处理的温度段，请先在数据准备修正订单后新建批次。");
      return;
    }
    try {
      const segments = options.data.zones.map((zone) => {
        const row = rows[zone.zone_id] ?? { box: "", n: "1", price: "" };
        const chosenBox = options.data!.boxes[supplierId]?.[zone.zone_id]?.find(
          (item) => item.box_id === row.box,
        );
        if (!row.box) throw new Error(`${zone.zone_label} 请选择箱子`);
        if (!Number.isSafeInteger(Number(row.n)) || Number(row.n) < 1) throw new Error(`${zone.zone_label} 箱数必须是正整数`);
        if (chosenBox && !chosenBox.has_rate && !row.price.trim()) {
          throw new Error(`${zone.zone_label} 的箱子没有报价，请填写单价`);
        }
        return {
          unit_id: zone.unit_id,
          box_id: row.box,
          n_boxes: Number(row.n),
          ...(row.price.trim() ? { unit_price: row.price.trim() } : {}),
        };
      });
      const proposal =
        options.data.suppliers.find((item) => item.supplier_id === supplierId) ??
        options.data.suppliers[0];
      setBusy(true);
      const next = await api.save(payload.batch_id, orderId, {
        changes: {
          manual: {
            segments,
            supplier_id: supplierId,
            proposal_id: proposal?.proposal_id,
          },
        },
        expected_order_version: payload.order_versions[orderId] ?? 1,
        mutation_id: crypto.randomUUID(),
        reason: reason.trim(),
      });
      onChange(next);
      onClose();
    } catch (exc) {
      setError((exc as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div
        ref={dialogRef}
        className="modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="manual-title"
        onClick={(event) => event.stopPropagation()}
      >
        <header className="modal-head">
          <div>
            <h2 id="manual-title">手动指定 / 补价</h2>
            <p className="panel-sub">
              系统方案不适用时用这里：直接填供应商、箱子和单价。保存后会写入手动方案并立即生效；整批放行仍在第四步。
            </p>
            <p className="panel-note mono">{orderId}</p>
          </div>
          <button className="btn btn--ghost btn--sm" onClick={onClose}>
            关闭
          </button>
        </header>
        {options.isLoading && <p className="panel-note">读取可选箱子…</p>}
        {options.isError && (
          <p className="banner banner--error">{(options.error as Error).message}</p>
        )}
        {options.data && (
          <>
            {!options.data.zones.length ? (
              <p className="panel-note">
                该订单没有可处理的温度段，请先在数据准备修正订单后新建批次。
              </p>
            ) : (
              <>
                <div className="panel-actions">
                  <label className="field field--inline">
                    <span className="field-label">供应商</span>
                    <select
                      value={supplierId}
                      onChange={(event) => setSupplierId(event.target.value)}
                    >
                      {options.data.suppliers.map((supplier) => (
                        <option key={supplier.proposal_id} value={supplier.supplier_id}>
                          {supplier.supplier_id}
                          {supplier.complete ? "" : "（方案不完整）"}
                        </option>
                      ))}
                    </select>
                  </label>
                </div>
                <div className="table-wrap table-wrap--tall">
                  <table className="data-table data-table--compact manual-table">
                    <thead>
                      <tr>
                        <th>温度范围</th>
                        <th>箱子</th>
                        <th className="num">箱数</th>
                        <th className="num">单价（元/箱，可空）</th>
                      </tr>
                    </thead>
                    <tbody>
                      {options.data.zones.map((zone) => {
                        const boxes = options.data?.boxes[supplierId]?.[zone.zone_id] ?? [];
                        const row = rows[zone.zone_id] ?? { box: "", n: "1", price: "" };
                        return (
                          <tr key={zone.zone_id}>
                            <td data-label="温度范围" className="mono">
                              {zone.zone_label}
                            </td>
                            <td data-label="箱子">
                              <select
                                aria-label={`${zone.zone_label} 箱子`}
                                value={row.box}
                                onChange={(event) => update(zone.zone_id, "box", event.target.value)}
                              >
                                {!boxes.some((item) => item.box_id === row.box) && row.box && (
                                  <option value={row.box}>{row.box}</option>
                                )}
                                {boxes.map((box) => (
                                  <option key={box.box_id} value={box.box_id}>
                                    {box.box_id}
                                    {box.has_rate ? "" : "（无报价，需填单价）"}
                                  </option>
                                ))}
                              </select>
                            </td>
                            <td data-label="箱数" className="num">
                              <input
                                aria-label={`${zone.zone_label} 箱数`}
                                type="number"
                                min={1}
                                value={row.n}
                                onChange={(event) => update(zone.zone_id, "n", event.target.value)}
                              />
                            </td>
                            <td data-label="单价（元/箱）" className="num">
                              <input
                                aria-label={`${zone.zone_label} 单价`}
                                inputMode="decimal"
                                placeholder="按报价"
                                value={row.price}
                                onChange={(event) => update(zone.zone_id, "price", event.target.value)}
                              />
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              </>
            )}
            <label className="field">
              <span className="field-label">原因（必填）</span>
              <input
                value={reason}
                onChange={(event) => setReason(event.target.value)}
                placeholder="例如：客户确认用大箱运输"
              />
            </label>
            {error && <p className="banner banner--error">{error}</p>}
            <footer className="modal-actions">
              <button className="btn btn--ghost" onClick={onClose}>
                取消
              </button>
              <button className="btn btn--primary" disabled={busy} onClick={submit}>
                {busy ? "保存中…" : "保存并生效"}
              </button>
            </footer>
          </>
        )}
      </div>
    </div>
  );
}

function StatusBadge({
  comparison,
  proposal,
}: {
  comparison: OrderComparison;
  proposal?: Proposal;
}) {
  if (!comparison.bookable) {
    return (
      <span className="status status--bad">
        {comparison.review_required ? "待核对" : "有红色错误"}
      </span>
    );
  }
  if (comparison.selection_pending) return <span className="status status--warn">需要选择</span>;
  if (proposal?.manual_quote?.released) {
    return <span className="status status--info">手动指定·已计入</span>;
  }
  if (!proposal) return <span className="status status--warn">没有可用方案</span>;
  if (proposal.complete) return <span className="status status--ok">方案完整</span>;
  return <span className="status status--warn">有问题·未计入成本</span>;
}

function CostRange({
  best,
  current,
  worst,
}: {
  best: number | null;
  current: number | null;
  worst: number | null;
}) {
  if (best === null || current === null || worst === null) {
    return (
      <div className="cost-range">
        <div className="cost-range-head">
          <span className="stat-label">成本区间</span>
          <span className="mono cell-muted">—</span>
        </div>
        <p className="cost-flat">还没有完整方案，暂时算不出区间。</p>
        <div className="cost-legend">
          <span>
            <i className="legend-dot legend-dot--best" />
            最优 <b className="mono">{yuan(best)}</b>
          </span>
          <span>
            <i className="legend-dot legend-dot--current" />
            当前 <b className="mono">{yuan(current)}</b>
          </span>
          <span>
            <i className="legend-dot legend-dot--worst" />
            最差 <b className="mono">{yuan(worst)}</b>
          </span>
        </div>
      </div>
    );
  }

  const span = worst - best;
  if (span <= 0) {
    return (
      <div className="cost-range">
        <div className="cost-range-head">
          <span className="stat-label">成本区间</span>
          <span className="mono cell-muted">一致</span>
        </div>
        <p className="cost-flat">最低、当前与最高一致：¥{yuan(best)}</p>
        <div className="cost-legend">
          <span>
            <i className="legend-dot legend-dot--best" />
            最优 <b className="mono">{yuan(best)}</b>
          </span>
          <span>
            <i className="legend-dot legend-dot--current" />
            当前 <b className="mono">{yuan(current)}</b>
          </span>
          <span>
            <i className="legend-dot legend-dot--worst" />
            最差 <b className="mono">{yuan(worst)}</b>
          </span>
        </div>
      </div>
    );
  }

  const pct = (value: number) =>
    Math.min(100, Math.max(0, ((value - best) / span) * 100));

  return (
    <div className="cost-range">
      <div className="cost-range-head">
        <span className="stat-label">成本区间</span>
        <span className="mono cell-muted">低 → 高</span>
      </div>
      <div
        className="cost-track"
        role="img"
        aria-label={`成本区间：最低 ${yuan(best)} 元，当前 ${yuan(current)} 元，最高 ${yuan(worst)} 元`}
      >
        <span className="cost-track-base" />
        <span className="cost-track-fill" style={{ width: `${pct(current)}%` }} />
        <span className="cost-marker cost-marker--best" style={{ left: `${pct(best)}%` }} />
        <span
          className="cost-marker cost-marker--current"
          style={{ left: `${pct(current)}%` }}
        />
        <span
          className="cost-marker cost-marker--worst"
          style={{ left: `${pct(worst)}%` }}
        />
      </div>
      <div className="cost-legend">
        <span>
          <i className="legend-dot legend-dot--best" />
          最优 <b className="mono">{yuan(best)}</b>
        </span>
        <span>
          <i className="legend-dot legend-dot--current" />
          当前 <b className="mono">{yuan(current)}</b>
        </span>
        <span>
          <i className="legend-dot legend-dot--worst" />
          最差 <b className="mono">{yuan(worst)}</b>
        </span>
      </div>
    </div>
  );
}

function OrderPanel({
  payload,
  comparison,
  onChange,
  onClose,
}: {
  payload: BatchPayload;
  comparison: OrderComparison;
  onChange: (payload: BatchPayload) => void;
  onClose: () => void;
}) {
  const selected = selectedOf(comparison);
  const options = useQuery({
    queryKey: ["order-options", payload.batch_id, comparison.order_id],
    queryFn: () => api.orderOptions(payload.batch_id, comparison.order_id),
    enabled: Boolean(selected && !selected.manual_quote?.released),
  });
  const [boxes, setBoxes] = useState<Record<string, { box: string; n: string }>>({});
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const closeRef = useRef<HTMLButtonElement>(null);
  const drawerRef = useRef<HTMLElement>(null);

  useEffect(() => {
    const previouslyFocused = document.activeElement as HTMLElement | null;
    closeRef.current?.focus();
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape") {
        onClose();
        return;
      }
      if (event.key !== "Tab" || !drawerRef.current) return;
      const focusables = Array.from(
        drawerRef.current.querySelectorAll<HTMLElement>(
          'a[href], button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled), [tabindex]:not([tabindex="-1"])',
        ),
      ).filter((element) => element.offsetParent !== null);
      if (!focusables.length) return;
      const first = focusables[0];
      const last = focusables[focusables.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    }
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = previousOverflow;
      previouslyFocused?.focus();
    };
    // The dialog is mounted for one order at a time; re-running would steal focus.
  }, []);

  useEffect(() => {
    const next: Record<string, { box: string; n: string }> = {};
    selected?.segments.forEach((item) => {
      if (item.parts.length !== 1 || selected.manual_quote?.released) return;
      const [part] = item.parts;
      next[item.segment.unit_id] = {
        box: part?.box_id ?? "",
        n: String(part?.n_boxes ?? 1),
      };
    });
    setBoxes(next);
  }, [selected]);


  async function commit(changes: unknown) {
    setBusy(true);
    setError("");
    try {
      const version = payload.order_versions[comparison.order_id] ?? 1;
      const next = await api.save(payload.batch_id, comparison.order_id, {
        changes,
        expected_order_version: version,
        mutation_id: crypto.randomUUID(),
      });
      onChange(next);
    } catch (exc) {
      if (exc instanceof ApiError && exc.status === 409) {
        setError("该订单已被他人修改，请刷新批次后重试。");
      } else {
        setError((exc as Error).message);
      }
    } finally {
      setBusy(false);
    }
  }

  const changes = selected?.segments.flatMap(({ segment, parts }) => {
    const value = boxes[segment.unit_id];
    if (!value || (parts[0]?.box_id === value.box && parts[0]?.n_boxes === Number(value.n))) return [];
    return [{ unit_id: segment.unit_id, box_id: value.box, n_boxes: Number(value.n) }];
  }) ?? [];

  return (
    <div className="drawer-backdrop" onClick={onClose}>
      <aside
        ref={drawerRef}
        className="drawer"
        role="dialog"
        aria-modal="true"
        aria-labelledby="order-panel-title"
        onClick={(event) => event.stopPropagation()}
      >
        <header className="drawer-head">
          <div>
            <p className="eyebrow">ALDS · 订单</p>
            <h2 id="order-panel-title">方案与改箱</h2>
            <p className="panel-sub">
              在系统算出的方案里选供应商、改箱数；需要直接指定供应商、箱子或单价，请用列表里的「手动指定」。
            </p>
            <p className="mono cell-muted">{comparison.order_id}</p>
          </div>
          <button ref={closeRef} className="btn btn--ghost btn--sm" onClick={onClose}>
            <Icon name="close" size={15} />
            关闭
          </button>
        </header>

        <div className="drawer-body">
          {error && (
            <div className="banner banner--error" role="alert">
              {error}
            </div>
          )}

          <section className="drawer-section">
            <h3>订单明细</h3>
            <OrderDetails batchId={payload.batch_id} comparison={comparison} />
          </section>
          <section className="drawer-section">
            <div className="drawer-section-head">
              <h3>供应商方案</h3>
              <span className="panel-note">同时保留「箱数最少」和「总价最低」两个方案</span>
            </div>
            {comparison.selection_pending && (
              <p className="panel-note">箱数最少和总价最低不是同一家，请选一个。</p>
            )}
            <div className="table-wrap">
              <table className="data-table data-table--compact">
                <caption className="sr-only">供应商方案对比</caption>
                <thead>
                  <tr>
                    <th>供应商</th>
                    <th>目标</th>
                    <th className="num">箱数</th>
                    <th className="num">金额（元）</th>
                    <th>状态</th>
                    <th aria-label="操作" />
                  </tr>
                </thead>
                <tbody>
                  {comparison.proposals.map((proposal) => (
                    <tr key={proposal.proposal_id}>
                      <td>
                        <span className="cell-strong">{proposal.supplier_id}</span>
                        {proposal.is_recommended && <span className="tag">推荐</span>}
                      </td>
                      <td>{OBJECTIVE_LABEL[proposal.objective] ?? proposal.objective}</td>
                      <td className="num">{proposal.box_count}</td>
                      <td className="num">{yuan(proposal.total_cents)}</td>
                      <td>
                        <span
                          className={`status ${
                            proposal.complete ? "status--ok" : "status--warn"
                          }`}
                        >
                          {proposal.complete ? "方案完整" : "方案不完整"}
                        </span>
                      </td>
                      <td className="cell-action">
                        <button
                          className="btn btn--link btn--sm"
                          disabled={
                            busy ||
                            proposal.is_selected ||
                            (!proposal.complete && !proposal.manual_quote?.released)
                          }
                          onClick={() =>
                            commit({ selected_proposal_id: proposal.proposal_id })
                          }
                        >
                          {proposal.is_selected ? "当前" : "选用"}
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          <section className="drawer-section">
            <div className="drawer-section-head">
              <h3>按温度段改箱</h3>
              <span className="panel-note">按温度范围调整箱子和箱数</span>
            </div>
            {!selected && <p className="panel-note">请先在上方选择方案。</p>}
            <div className="form-grid">
              <div className="row-edit row-edit--head">
                <span>温度范围</span>
                <span>箱子编号</span>
                <span>箱数</span>
              </div>
              {selected?.segments.map(({ segment, parts }) => {
                const value = boxes[segment.unit_id];
                const available = options.data?.boxes[selected.supplier_id]?.[segment.zone_id]
                  ?.filter((box) => box.has_rate) ?? [];
                return (
                  <div className="row-edit" key={segment.unit_id}>
                    <span>{segment.zone_label}</span>
                    {value ? (
                      <>
                        <select aria-label={`${segment.zone_label} 箱子编号`} value={value.box}
                          disabled={busy || !options.isSuccess}
                          onChange={(event) => setBoxes({
                            ...boxes, [segment.unit_id]: { ...value, box: event.target.value },
                          })}>
                          {!available.some((box) => box.box_id === parts[0].box_id) && <option>{parts[0].box_id}</option>}
                          {available.map((box) => <option key={box.box_id} value={box.box_id}>{box.box_id}</option>)}
                        </select>
                        <input aria-label={`${segment.zone_label} 箱数`} type="number" min={1} value={value.n}
                          disabled={busy || !options.isSuccess}
                          onChange={(event) => setBoxes({
                            ...boxes, [segment.unit_id]: { ...value, n: event.target.value },
                          })} />
                      </>
                    ) : (
                      <>
                        <span>{parts.map((part) => part.box_id).join(" / ") || "—"}</span>
                        <span>{parts.map((part) => part.n_boxes).join(" / ") || "—"}</span>
                      </>
                    )}
                  </div>
                );
              })}
              {options.isError && <p role="alert">{options.error.message}</p>}
              {selected?.manual_quote?.released && <p className="panel-note">在「手动指定」中修改人工方案及单价。</p>}
            </div>
            <button className="btn btn--secondary" disabled={busy || !changes.length || changes.some((item) => !Number.isSafeInteger(item.n_boxes) || item.n_boxes < 1)}
              onClick={() => commit({ segments: changes })}>
              保存箱数
            </button>
          </section>

        </div>
      </aside>
    </div>
  );
}

function ExportView({
  payload,
  stale,
  onChange,
  onBack,
  onToast,
}: {
  payload: BatchPayload;
  stale: boolean;
  onChange: (payload: BatchPayload) => void;
  onBack: () => void;
  onToast?: (message: string) => void;
}) {
  const [reason, setReason] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [validation, setValidation] = useState<BatchValidation | null>(null);
  const [diagnostics, setDiagnostics] = useState<{ name: string; passed: boolean }[] | null>(null);
  const [anomalyFilter, setAnomalyFilter] = useState<"all" | "fatal" | "warn">("all");
  const currentValidation = validation?.revision_no === payload.revision_no ? validation : null;
  async function validate() {
    setBusy(true);
    setError("");
    try {
      const [current, selfTest] = await Promise.allSettled([
        api.validateBatch(payload.batch_id, payload.revision_no),
        api.sampleDiagnostics(),
      ]);
      setValidation(current.status === "fulfilled" ? current.value : null);
      setDiagnostics(selfTest.status === "fulfilled" ? selfTest.value.checks : null);
      const failures = [current, selfTest].flatMap((item) =>
        item.status === "rejected" ? [String(item.reason.message ?? item.reason)] : [],
      );
      setError(failures.join("、"));
    } catch (exc) {
      setError((exc as Error).message);
    } finally {
      setBusy(false);
    }
  }
  const revisions = useQuery({
    queryKey: ["revisions", payload.batch_id],
    queryFn: () => api.revisions(payload.batch_id),
  });

  async function refresh() {
    const fresh = await api.getBatch(payload.batch_id);
    onChange(fresh);
  }

  async function release() {
    if (stale) return;
    if (!reason.trim()) {
      setError("放行必须填写原因。");
      return;
    }
    setBusy(true);
    setError("");
    try {
      await api.release(payload.batch_id, reason.trim(), payload.revision_no);
      await refresh();
      setReason("");
      onToast?.(`已放行 R${payload.revision_no}，现在可以导出预约单`);
    } catch (exc) {
      if (exc instanceof ApiError && exc.code === "BATCH_NOT_BOOKABLE") {
        const detail = exc.detail as {
          orders?: { order_id: string; reasons: string[] }[];
        };
        const orders = detail?.orders ?? [];
        setError(
          "不能放行：" +
            orders
              .map((item) => `${item.order_id}（${item.reasons.join("；")}）`)
              .join("；"),
        );
      } else {
        setError((exc as Error).message);
      }
    } finally {
      setBusy(false);
    }
  }

  async function exportWorkbook(kind: "result" | "appointment") {
    if (stale) return;
    setBusy(true);
    setError("");
    try {
      const blob = await api.exportBatch(payload.batch_id, kind, payload.revision_no);
      const label = kind === "result" ? "模拟结果" : "预约单";
      downloadBlob(blob, `${label}-${payload.batch_id}-R${payload.revision_no}.xlsx`);
      onToast?.(`${label}已开始下载`);
    } catch (exc) {
      setError((exc as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const released = payload.revision_kind === "released";
  const fatal = payload.result.anomalies.filter((item) => item.level === "fatal").length;
  const warnings = payload.result.anomalies.length - fatal;
  const comparisons = payload.result.comparisons;
  const summary = payload.result.cost_summary;
  const total = comparisons.length;
  const completeCount = comparisons.filter((item) => selectedOf(item)?.complete).length;
  const manualCount = comparisons.filter((item) =>
    item.proposals.some(
      (proposal) => proposal.is_selected && proposal.manual_quote?.released,
    ),
  ).length;
  const blockedCount = comparisons.filter((item) => !item.bookable).length;
  const reviewCount = comparisons.filter((item) => item.review_required).length;
  const visibleAnomalies = payload.result.anomalies.filter((item) =>
    anomalyFilter === "all" ? true : item.level === anomalyFilter,
  );

  return (
    <>
      {error && (
        <div className="banner banner--error" role="alert">
          {error}
        </div>
      )}

      <div className="export-layout">
        <div className="export-main">
      <section className="panel">
        <div className="panel-head">
          <div>
            <h2>校验</h2>
            <p className="panel-sub">
              放行前检查订单是否完整、有没有异常、手动指定和结果状态。
            </p>
          </div>
        </div>
        <div className="panel-actions">
          <button className="btn btn--secondary" disabled={busy} onClick={validate}>运行校验</button>
          {currentValidation && (
            <p role="status">
              {!currentValidation.snapshot_current
                ? "该批次使用较早的快照格式，请重新模拟后放行。"
                : currentValidation.problems.length
                  ? `R${currentValidation.revision_no} 有 ${currentValidation.problems.length} 票待处理`
                  : `R${currentValidation.revision_no} 校验通过`}
            </p>
          )}
        </div>
        {diagnostics && (
          <details className="validation-diagnostics">
            <summary>内置回归检查 {diagnostics.filter((check) => check.passed).length}/{diagnostics.length}</summary>
            <ul className="modal-notes">
              {diagnostics.map((check) => <li key={check.name}>{check.name} · {check.passed ? "通过" : "失败"}</li>)}
            </ul>
          </details>
        )}
        {!!currentValidation?.problems.length && (
          <ul className="modal-notes">
            {currentValidation.problems.map((problem) => (
              <li key={problem.order_id}>{problem.order_id} · {problem.reasons.join("、")}</li>
            ))}
          </ul>
        )}
        <div className="table-wrap">
          <table className="data-table data-table--compact validation-table">
            <caption className="sr-only">批次校验</caption>
            <thead>
              <tr>
                <th>指标</th>
                <th>结果</th>
                <th>说明</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td>订单完整</td>
                <td>
                  {completeCount} / {total}
                </td>
                <td>
                  需要核对 {reviewCount} · 红色错误 {blockedCount}
                </td>
              </tr>
              <tr>
                <td>异常订单</td>
                <td>
                  没有方案 {summary.no_plan} · 需要选择 {summary.pending_selection}
                </td>
                <td>需要选择的订单，要先在结果页选好方案才能放行。</td>
              </tr>
              <tr>
                <td>手动指定</td>
                <td>{manualCount} 张</td>
                <td>已放行的手动方案计入当前成本</td>
              </tr>
              <tr>
                <td>结果状态</td>
                <td>{released ? "已放行" : "还没放行"}</td>
                <td>
                  {released
                    ? "可导出预约单"
                    : "放行后才能导出预约单"}
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      <section className="panel">
        <div className="panel-head panel-head--split">
          <div>
            <h2>异常内容</h2>
            <p className="panel-sub">红色错误不能预约；黄色提醒放行前看一眼。</p>
          </div>
        </div>
        {payload.result.anomalies.length > 0 && (
          <div className="filter-chips filter-chips--inline" role="group" aria-label="按级别筛选异常">
            {([
              ["all", "全部", payload.result.anomalies.length],
              ["fatal", "红色错误", fatal],
              ["warn", "提醒", warnings],
            ] as const).map(([key, label, count]) => (
              <button
                key={key}
                className={`filter-chip ${anomalyFilter === key ? "is-active" : ""}`}
                aria-pressed={anomalyFilter === key}
                onClick={() => setAnomalyFilter(key)}
              >
                {label}
                <span className="filter-count">{count}</span>
              </button>
            ))}
          </div>
        )}
        {payload.result.anomalies.length === 0 ? (
          <div className="empty empty--inline">
            <span className="empty-icon">
              <Icon name="check" size={20} />
            </span>
            <p className="empty-title">没有异常</p>
            <p className="empty-text">这批结果可以继续放行和导出。</p>
          </div>
        ) : (
          <div className="table-wrap">
            <table className="data-table">
              <caption className="sr-only">这批结果的异常记录</caption>
              <thead>
                <tr>
                  <th>订单号</th>
                  <th>供应商</th>
                  <th>级别</th>
                  <th>说明</th>
                  <th>建议</th>
                </tr>
              </thead>
              <tbody>
                {visibleAnomalies.map((anomaly, index) => (
                  <tr key={`${anomaly.order_id}-${index}`}>
                    <td className="mono cell-strong">{anomaly.order_id}</td>
                    <td>{anomaly.supplier_id}</td>
                    <td>
                      <span
                        className={`status ${
                          anomaly.level === "fatal" ? "status--bad" : "status--warn"
                        }`}
                      >
                        {anomaly.level === "fatal" ? "红色错误" : "提醒"}
                      </span>
                    </td>
                    <td>{anomaly.message}</td>
                    <td className="cell-muted">{anomaly.suggestion}</td>
                  </tr>
                ))}
                {!visibleAnomalies.length && (
                  <tr>
                    <td colSpan={5}>
                      <div className="empty empty--inline">
                        <p className="empty-title">这个级别没有异常</p>
                        <p className="empty-text">切换到「全部」查看其他记录。</p>
                      </div>
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        )}
      </section>
        </div>

        <aside className="export-side">
      <section className="panel panel--release">
        <div className="panel-head panel-head--split">
          <div>
            <h2>放行与导出</h2>
            {stale && <p className="panel-note">当前输入与批次不同。请重新运行模拟，或从批次记录打开已保存的结果。</p>}
            <p className="panel-sub">
              预约单只能用已经放行的结果导出；同一份结果反复导出，内容一样。
            </p>
          </div>
        </div>

        <form
          className="release-form"
          data-tour="release"
          onSubmit={(event) => {
            event.preventDefault();
            release();
          }}
        >
          <label className="field field--inline">
            <span className="field-label">放行原因</span>
            <input
              placeholder="放行原因"
              value={reason}
              onChange={(event) => setReason(event.target.value)}
            />
          </label>
          <button
            className={`btn ${released ? "btn--secondary" : "btn--primary"}`}
            type="submit"
            disabled={busy || stale}
          >
            放行这批结果
          </button>
        </form>

        <div className="export-bar">
          <div className="export-item">
            <div>
              <h3>模拟结果</h3>
              <p>每张订单的方案、成本汇总和异常明细，存成一份完整结果。</p>
            </div>
            <button
              className="btn btn--secondary"
              disabled={busy || stale}
              onClick={() => exportWorkbook("result")}
            >
              导出模拟结果
            </button>
          </div>
          <div className="export-item">
            <div>
              <h3>预约单</h3>
              <p>只能用已经放行的结果导出；反复导出内容一样。</p>
            </div>
            <button
              className={`btn ${released ? "btn--primary" : "btn--secondary"}`}
              data-tour="export"
              disabled={busy || stale || !released}
              onClick={() => exportWorkbook("appointment")}
            >
              导出预约单
            </button>
          </div>
        </div>
        {!released && (
          <p className="panel-note">先放行，才能导出预约单。</p>
        )}
      </section>
        </aside>
      </div>

      <section className="panel">
        <div className="panel-head">
          <div>
            <h2>结果记录</h2>
            <p className="panel-sub">每改一次，系统会存一份新记录，旧的不会变。</p>
          </div>
        </div>
        <div className="table-wrap">
          <table className="data-table data-table--compact record-table">
            <caption className="sr-only">结果记录</caption>
            <thead>
              <tr>
                <th>版本</th>
                <th>状态</th>
                <th>上一版</th>
                <th>原因</th>
                <th>时间</th>
              </tr>
            </thead>
            <tbody>
              {(revisions.data?.revisions ?? []).map((revision) => (
                <tr key={revision.revision_no}>
                  <td data-label="版本" className="mono cell-strong">
                    R{revision.revision_no}
                  </td>
                  <td data-label="状态">
                    <span
                      className={`status ${
                        revision.kind === "released" ? "status--ok" : "status--warn"
                      }`}
                    >
                      {revision.kind === "released" ? "已放行" : "未放行"}
                    </span>
                  </td>
                  <td data-label="上一版">{revision.parent_revision_no ?? "—"}</td>
                  <td data-label="原因">{revision.reason ?? "—"}</td>
                  <td data-label="时间" className="mono cell-muted">
                    {revision.created_at.slice(0, 19)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="panel-actions">
          <button className="btn btn--ghost" onClick={onBack}>
            返回订单处理
          </button>
        </div>
      </section>
    </>
  );
}

export function Panel({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="panel">
      <div className="panel-head">
        <h2>{title}</h2>
      </div>
      {children}
    </section>
  );
}
