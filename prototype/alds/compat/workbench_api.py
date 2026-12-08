"""旧 ``workbench`` 命名空间的显式兼容门面。

只做转发，不含实现。``prototype/workbench.py`` 改为薄壳后，QA 脚本与旧调用方
仍可按原方式 ``import workbench as W`` 并访问 ``W.simulate`` / ``W.Handler`` /
``W.DATASETS`` 等符号。
"""
from __future__ import annotations

from alds.config import MAX_UPLOAD_BYTES, SERVER_VERSION
from alds.domain import engine
from alds.domain import schema as SCH
from alds.domain import costs as CC
from alds.adapters import channel_w as ADP
from alds.adapters import order_data as D
from alds.application import order_blocks as BL
from alds.application import workbooks as E
from alds.application import samples as SM
from alds.application import catalog, context, diagnostics, errors, orders, simulation
from alds.application.datasets import COLUMN_NOTES, DATASETS, ORDER_META
from alds.application.session import EXAMPLE_QUOTES
from alds.infra import files, paths
from alds.interface import cli
from alds.interface.http import errors as http_errors
from alds.interface.http.handler import Handler
from alds.interface.http.server import Server

B, R, V = engine.B, engine.R, engine.V

ROOT = paths.ROOT
BASE = paths.BASE
DATA = paths.DATA
QUOTES_SAMPLE = paths.QUOTES_SAMPLE
UPLOADS = paths.UPLOADS
TEMPLATES = paths.TEMPLATES
HTML = paths.HTML

RECALC_HTTP = http_errors.RECALC_HTTP
RECALC_ERRORS = errors.RECALC_ERRORS
CostSummaryMismatch = errors.CostSummaryMismatch

# --- 文件层 ---------------------------------------------------------------
_safe_name = files._safe_name
_decode_csv = files._decode_csv
_kind_dir = files._kind_dir
list_uploads = files.list_uploads

# --- 数据目录 / 模板 ------------------------------------------------------
_sample_paths = catalog._sample_paths
_header = catalog._header
_describe = catalog._describe
_active_paths = catalog._active_paths
_visible_supplier_paths = catalog._visible_supplier_paths
_sample_supplier_map = catalog._sample_supplier_map
_visible_supplier_ids = catalog._visible_supplier_ids
_supplier_names_from_paths = catalog._supplier_names_from_paths
_SAMPLE_SID_MAP = catalog._SAMPLE_SID_MAP
_GEO_BANNED_INTERNAL = catalog._GEO_BANNED_INTERNAL
_geo_banned_columns = catalog._geo_banned_columns
_validated_temp = catalog._validated_temp
upload = catalog.upload
parse_order = catalog.parse_order
upload_batch = catalog.upload_batch
reset = catalog.reset
state = catalog.state
preview = catalog.preview
load_example = catalog.load_example
clear_supplier = catalog.clear_supplier
ensure_templates = catalog.ensure_templates
template_bytes = catalog.template_bytes

# --- 上下文 ---------------------------------------------------------------
_CTX_CACHE = context._CTX_CACHE
_CTX_CACHE_MAX = context._CTX_CACHE_MAX
_data_mtime_sig = context._data_mtime_sig
_cached_load_all = context._cached_load_all
build_ctx = context.build_ctx

# --- 模拟 / 订单 ----------------------------------------------------------
_enrich_packing = simulation._enrich_packing
_apply_selection = simulation._apply_selection
ctx_cfg = simulation.ctx_cfg
_names_from_ctx = simulation._names_from_ctx
_others_fingerprint = simulation._others_fingerprint
_slim_universe = simulation._slim_universe
_cost_summary = simulation._cost_summary
_order_ids = simulation._order_ids
_sync_universe = simulation._sync_universe
_apply_order_segments = simulation._apply_order_segments
_blocks = simulation._blocks
_one_block = simulation._one_block
_zone_group_map = simulation._zone_group_map
_resolve_manual_specs = simulation._resolve_manual_specs
_apply_order_releases = simulation._apply_order_releases
simulate = simulation.simulate

_selected_proposal = orders._selected_proposal
_released_merge_segments = orders._released_merge_segments
save_order = orders.save_order
recalc_order = orders.recalc_order

# --- 诊断 / 自检 ----------------------------------------------------------
sample_orders_50 = diagnostics.sample_orders_50
_demo_regression = diagnostics._demo_regression
_ext_regression = diagnostics._ext_regression
_v6_segment_checks = diagnostics._v6_segment_checks
_v6_cost_checks = diagnostics._v6_cost_checks
_v6_block_checks = diagnostics._v6_block_checks
_v7_checks = diagnostics._v7_checks
_SELFTEST_LOCK = diagnostics._SELFTEST_LOCK
selftest = diagnostics.selftest

# --- 启动 -----------------------------------------------------------------
_probe = cli._probe
main = cli.main

__all__ = [
    # 模块与常量
    "B", "R", "V", "SCH", "ADP", "BL", "CC", "D", "E", "SM",
    "ROOT", "BASE", "DATA", "QUOTES_SAMPLE", "UPLOADS", "TEMPLATES", "HTML",
    "MAX_UPLOAD_BYTES", "SERVER_VERSION", "EXAMPLE_QUOTES",
    "DATASETS", "ORDER_META", "COLUMN_NOTES",
    # 类 / 映射
    "Handler", "Server", "CostSummaryMismatch", "RECALC_HTTP", "RECALC_ERRORS",
    # 对外函数
    "list_uploads", "state", "preview", "upload", "upload_batch", "parse_order",
    "reset", "ensure_templates", "template_bytes", "build_ctx", "simulate",
    "save_order", "recalc_order", "sample_orders_50", "selftest",
    "load_example", "clear_supplier", "main", "_probe",
    # QA 兼容的私有符号
    "_safe_name", "_decode_csv", "_kind_dir", "_sample_paths", "_header",
    "_describe", "_active_paths", "_visible_supplier_paths", "_sample_supplier_map",
    "_visible_supplier_ids", "_supplier_names_from_paths", "_SAMPLE_SID_MAP",
    "_GEO_BANNED_INTERNAL", "_geo_banned_columns", "_validated_temp",
    "_CTX_CACHE", "_CTX_CACHE_MAX", "_data_mtime_sig", "_cached_load_all",
    "_enrich_packing", "_apply_selection", "ctx_cfg", "_names_from_ctx",
    "_others_fingerprint", "_slim_universe", "_cost_summary", "_order_ids",
    "_sync_universe", "_apply_order_segments", "_blocks", "_one_block",
    "_zone_group_map", "_resolve_manual_specs", "_apply_order_releases",
    "_selected_proposal", "_released_merge_segments",
    "_demo_regression", "_ext_regression", "_v6_segment_checks", "_v6_cost_checks",
    "_v6_block_checks", "_v7_checks", "_SELFTEST_LOCK",
]
