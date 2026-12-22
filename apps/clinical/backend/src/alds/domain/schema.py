# -*- coding: utf-8 -*-
"""工作台 v5 数据契约「单一真源」（纯常量 + 纯函数，零 IO、零领域层依赖）。

通道 W（工作台运行）的「下载模板 / 上传校验 / 在线预览 / 导出表头」一律只从本模块
取值；通道 S（自检基准）继续沿用 ``common.TEMPLATE_COLUMNS``（22 列英文）与
``make_volume_data`` 的 ``PV_COLUMNS``(19) / ``GEO_COLUMNS``(20)，本模块不参与、
不修改，也不作为其模板来源。

本模块不引入任何新增第三方依赖。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

# ===========================================================================
# 1. 四类中文列（通道 W 对外唯一真源，顺序固定同 PRD §5② / 架构 §4.1）
# ===========================================================================
QUOTE_CN_COLUMNS = [
    "供应商编码",
    "供应商名称",
    "是否含税",
    "报价温区组编码",
    "组内业务温区",
    "体积档编码",
    "体积档名称",
    "档位下限（L）",
    "档位上限（L）",
    "始发城市",
    "目的城市",
    "单价（元/箱）",
]

GEO_CN_COLUMNS = [
    "供应商编码",
    "箱型编码",
    "箱型名称",
    "标称容积（L）",
    "箱内长度（mm）",
    "箱内宽度（mm）",
    "箱内高度（mm）",
    "尺寸单位",
]

PV_CN_COLUMNS = [
    "药物SAP编码",
    "药物名称",
    "长度（mm）",
    "宽度（mm）",
    "高度（mm）",
    "尺寸单位",
    "尺寸体积（L）",
    "单件体积（L）",
    "包装规格",
    "最小包装单位",
]

CAP_CN_COLUMNS = [
    "供应商",
    "箱型编码",
    "产品",
    "最大装箱数量",
    "最小包装单位",
]

# ---------------------------------------------------------------------------
# 对应的内部英文字段（停用 10 字段后，通道 W 报价行 dict 只含这 12 个键）
# ---------------------------------------------------------------------------
QUOTE_12_EN = [
    "supplier_id",
    "supplier_name",
    "tax_included",
    "price_zone_group_id",
    "group_zones",
    "volume_band_id",
    "band_label",
    "min_l",
    "max_l",
    "origin_city",
    "dest_city",
    "unit_price",
]
GEO_8_EN = [
    "supplier_id",
    "box_id",
    "box_name",
    "nominal_volume_l",
    "inner_l_mm",
    "inner_w_mm",
    "inner_h_mm",
    "dim_unit",
]
PV_10_EN = [
    "sap_code",
    "drug_name",
    "length_mm",
    "width_mm",
    "height_mm",
    "dim_unit",
    "dim_volume_l_calc",
    "volume_l_per_unit",
    "packaging_spec",
    "unit",
]
CAP_5_EN = ["supplier_id", "box_id", "sap_code", "max_qty", "unit"]

EXPECTED_CN = {
    "quotes": QUOTE_CN_COLUMNS,
    "geo": GEO_CN_COLUMNS,
    "pv": PV_CN_COLUMNS,
    "cap": CAP_CN_COLUMNS,
}
EXPECTED_EN = {
    "quotes": QUOTE_12_EN,
    "geo": GEO_8_EN,
    "pv": PV_10_EN,
    "cap": CAP_5_EN,
}

# 用户 E 项：停用（不补值、不回填、不设隐藏高级字段页）的 10 个字段。
# 仅在此登记用于说明与自检，不作为补全依据。
QUOTE_DISABLED_FIELDS = [
    "quote_version",
    "effective_from",
    "effective_to",
    "currency",
    "price_type",
    "price_zone_group_name",
    "lead_time_h",
    "surcharge_type",
    "source_ref",
    "remark",
]

# ===========================================================================
# 2. 显式映射表（禁止 zip 隐式对齐）
#    CN2EN    ：中文列名 → 内部英文（中文优先）
#    EN_ALIAS ：22/20/19/4 列英文旧表头 → 内部英文（恒等兜底，保证通道 S 零变化）
#    CN_LEGACY：v4 中文旧表头 → 内部英文（历史文件兜底）
# ===========================================================================
CN2EN = {
    "quotes": {
        "供应商编码": "supplier_id",
        "供应商名称": "supplier_name",
        "是否含税": "tax_included",
        "报价温区组编码": "price_zone_group_id",
        "组内业务温区": "group_zones",
        "体积档编码": "volume_band_id",
        "体积档名称": "band_label",
        "档位下限（L）": "min_l",
        "档位上限（L）": "max_l",
        "始发城市": "origin_city",
        "目的城市": "dest_city",
        "单价（元/箱）": "unit_price",
    },
    "geo": {
        "供应商编码": "supplier_id",
        "箱型编码": "box_id",
        "箱型名称": "box_name",
        "标称容积（L）": "nominal_volume_l",
        "箱内长度（mm）": "inner_l_mm",
        "箱内宽度（mm）": "inner_w_mm",
        "箱内高度（mm）": "inner_h_mm",
        "尺寸单位": "dim_unit",
    },
    "pv": {
        "药物SAP编码": "sap_code",
        "药物名称": "drug_name",
        "长度（mm）": "length_mm",
        "宽度（mm）": "width_mm",
        "高度（mm）": "height_mm",
        "尺寸单位": "dim_unit",
        "尺寸体积（L）": "dim_volume_l_calc",
        "单件体积（L）": "volume_l_per_unit",
        "包装规格": "packaging_spec",
        "最小包装单位": "unit",
    },
    "cap": {
        "供应商": "supplier_id",
        "箱型编码": "box_id",
        "产品": "sap_code",
        "最大装箱数量": "max_qty",
        "最小包装单位": "unit",
    },
}

# 22 列英文报价旧表头（common.TEMPLATE_COLUMNS）
_QUOTE_22_EN = [
    "supplier_id",
    "supplier_name",
    "quote_version",
    "effective_from",
    "effective_to",
    "currency",
    "tax_included",
    "price_type",
    "price_zone_group_id",
    "price_zone_group_name",
    "group_zones",
    "volume_band_id",
    "band_label",
    "min_l",
    "max_l",
    "origin_city",
    "dest_city",
    "unit_price",
    "lead_time_h",
    "surcharge_type",
    "source_ref",
    "remark",
]
# 20 列英文箱型旧表头（make_volume_data.GEO_COLUMNS）
_GEO_20_EN = [
    "supplier_id",
    "box_id",
    "box_name",
    "nominal_volume_l",
    "inner_l_mm",
    "inner_w_mm",
    "inner_h_mm",
    "dim_unit",
    "effective_volume_l",
    "volume_threshold_factor",
    "alpha_source",
    "alpha_confirmed_by",
    "alpha_confirmed_at",
    "load_threshold_T",
    "data_version",
    "effective_from",
    "effective_to",
    "source",
    "status",
    "remark",
]
# 19 列英文产品体积旧表头（make_volume_data.PV_COLUMNS）
_PV_19_EN = [
    "sap_code",
    "drug_name",
    "project_id",
    "length_mm",
    "width_mm",
    "height_mm",
    "dim_unit",
    "dim_volume_l_calc",
    "volume_l_per_unit",
    "volume_source",
    "override_reason",
    "packaging_spec",
    "unit",
    "data_version",
    "effective_from",
    "effective_to",
    "source",
    "status",
    "remark",
]
# 4 列英文容量矩阵旧表头
_CAP_4_EN = ["project_id", "box_id", "max_qty", "unit"]

EN_ALIAS = {
    "quotes": {k: k for k in _QUOTE_22_EN},
    "geo": {k: k for k in _GEO_20_EN},
    "pv": {k: k for k in _PV_19_EN},
    "cap": {k: k for k in _CAP_4_EN},
}

# v4 工作台中文旧表头（workbench_data.CN）→ 内部英文，供历史文件兜底。
CN_LEGACY = {
    "quotes": {
        "报价版本号": "quote_version",
        "生效日期": "effective_from",
        "失效日期": "effective_to",
        "币种": "currency",
        "价格类型": "price_type",
        "报价温区组名称": "price_zone_group_name",
        "分项费用类型": "surcharge_type",
        "时效（小时）": "lead_time_h",
        "原始出处": "source_ref",
        "备注": "remark",
    },
    "geo": {
        "有效容积（L）": "effective_volume_l",
        "容积折减系数": "volume_threshold_factor",
        "系数来源": "alpha_source",
        "系数确认人": "alpha_confirmed_by",
        "系数确认日期": "alpha_confirmed_at",
        "装载率阈值": "load_threshold_T",
        "数据版本": "data_version",
        "生效日期": "effective_from",
        "失效日期": "effective_to",
        "数据来源": "source",
        "状态": "status",
        "备注": "remark",
    },
    "pv": {
        "项目编号": "project_id",
        "体积来源": "volume_source",
        "人工覆盖原因": "override_reason",
        "数据版本": "data_version",
        "生效日期": "effective_from",
        "失效日期": "effective_to",
        "数据来源": "source",
        "状态": "status",
        "备注": "remark",
    },
    "cap": {
        "项目编号": "project_id",
        "箱型编码": "box_id",
        "最大装箱数量": "max_qty",
        "最小包装单位": "unit",
    },
}


def mapping_for(kind: str) -> dict:
    """返回 ``internalize`` 使用的显式映射：英文旧表头兜底 + v4 中文旧表头 + 新中文优先。

    对通道 S 的 22/20/19/4 列英文样本，本映射对每个键都是 ``k -> k`` 恒等变换，
    因此 ``internalize`` 不会改变任何一行数据（29/29、35/35、5/5 零影响）。
    """
    m = {}
    m.update(EN_ALIAS.get(kind, {}))
    m.update(CN_LEGACY.get(kind, {}))
    m.update(CN2EN.get(kind, {}))
    return m


def en2cn(kind: str) -> dict:
    """内部英文 → v5 中文列名（预览 / 模板展示用，显式配对，不用 zip 对齐）。"""
    return {en: cn for cn, en in CN2EN.get(kind, {}).items()}


# ===========================================================================
# 3. 订单 35 列（去 backup收货人及电话，原位插 Backup收货人 / Backup联系方式）
# ===========================================================================
ORDER_COLUMNS = [
    "提交人",
    "方案编号",
    "中心编号（如：01， 02）",
    "物流部审核修改项",
    "收货中心SAP编号",
    "药物名称",
    "药物SAP编码",
    "运输温区",
    "最小包装单位",
    "数量（不拆盒发货，单只产品请注意数量）",
    "指定包装批次（AP开头）",
    "IRT系统订单号（杉互艾尔通、Calyx、Endpoint等）",
    "到货时间",
    "特殊要求（无特殊要求就不填）",
    "医院所在城市",
    "医院名称",
    "医院地址",
    "第一收货人（收货人名字）",
    "第一收货人电话",
    "Backup收货人",
    "Backup联系方式",
    "申请单附件（需上传已批准版本--PDF）",
    "医院是否要求药物编码连号",
    "医院对药物效期要求",
    "提交时间",
    "更新时间",
    "创建人",
    "创建人.部门",
    "创建人.部门树",
    "创建人.直属上级",
    "创建人.职位",
    "创建人.邮箱",
    "更新人",
    "唯一值",
    "父记录",
]
BACKUP_NAME_COL = "Backup收货人"
BACKUP_CONTACT_COL = "Backup联系方式"
BACKUP_MERGED = "backup收货人及电话"
ORDER_COLUMNS_OLD34 = ORDER_COLUMNS[:19] + [BACKUP_MERGED] + ORDER_COLUMNS[21:]
ORDER_KEY_FIELDS = ["方案编号", "中心编号（如：01， 02）", "收货中心SAP编号"]

# 文本列（按列名定义，1-based 列号由 derive_text_columns 推导）
ORDER_TEXT_FIELDS = [
    "中心编号（如：01， 02）",
    "收货中心SAP编号",
    "药物SAP编码",
    "IRT系统订单号（杉互艾尔通、Calyx、Endpoint等）",
    "第一收货人电话",
    "Backup收货人",
    "Backup联系方式",
    "申请单附件（需上传已批准版本--PDF）",
    "唯一值",
]
# 订单级列（导出纵向合并的列名基准；列号由 derive_merge_cols 从列数推导）
ORDER_MERGE_FIELDS = ORDER_COLUMNS[:5] + ORDER_COLUMNS[12:]

# 历史英文 / 旧写法的表头别名（Q7：中文优先、英文映射兜底）
ORDER_HEADER_ALIAS = {
    "backup收货人及电话": BACKUP_MERGED,
    "Backup收货人及电话": BACKUP_MERGED,
    "backup_receiver_and_phone": BACKUP_MERGED,
    "backup_receiver": BACKUP_NAME_COL,
    "backup_contact": BACKUP_CONTACT_COL,
    "Backup收货人": BACKUP_NAME_COL,
    "Backup联系方式": BACKUP_CONTACT_COL,
    "submitter": "提交人",
    "plan_id": "方案编号",
    "plan_no": "方案编号",
    "center_id": "中心编号（如：01， 02）",
    "center_no": "中心编号（如：01， 02）",
    "logistics_review": "物流部审核修改项",
    "center_sap": "收货中心SAP编号",
    "drug_name": "药物名称",
    "drug_sap": "药物SAP编码",
    "sap_code": "药物SAP编码",
    "zone_raw": "运输温区",
    "temperature_zone": "运输温区",
    "unit": "最小包装单位",
    "qty": "数量（不拆盒发货，单只产品请注意数量）",
    "quantity": "数量（不拆盒发货，单只产品请注意数量）",
    "package_batch": "指定包装批次（AP开头）",
    "irt_order": "IRT系统订单号（杉互艾尔通、Calyx、Endpoint等）",
    "arrival_time": "到货时间",
    "special_requirement": "特殊要求（无特殊要求就不填）",
    "hospital_city": "医院所在城市",
    "hospital_name": "医院名称",
    "hospital_address": "医院地址",
    "receiver": "第一收货人（收货人名字）",
    "receiver_phone": "第一收货人电话",
    "attachment": "申请单附件（需上传已批准版本--PDF）",
    "serial_requirement": "医院是否要求药物编码连号",
    "expiry_requirement": "医院对药物效期要求",
    "submit_time": "提交时间",
    "update_time": "更新时间",
    "creator": "创建人",
    "creator_dept": "创建人.部门",
    "creator_dept_tree": "创建人.部门树",
    "creator_manager": "创建人.直属上级",
    "creator_title": "创建人.职位",
    "creator_email": "创建人.邮箱",
    "updater": "更新人",
    "unique_value": "唯一值",
    "parent_record": "父记录",
}


def order_key(row: dict) -> str:
    """订单身份键（方案编号 | 中心编号 | 收货中心SAP编号）。"""
    return "|".join(str(row.get(c, "") or "").strip() for c in ORDER_KEY_FIELDS)


def normalize_order_header(header: list) -> tuple:
    """识别 35 列分列模板和 34 列合并联系人模板。"""
    cols = [str(h).strip() for h in header]
    mapped = [ORDER_HEADER_ALIAS.get(c, c) for c in cols]
    # 大小写不敏感的二次兜底（仅对仍非中文列名者）
    lower_map = {str(c).lower(): c for c in ORDER_HEADER_ALIAS}
    cn_lower = {str(c).lower(): c for c in ORDER_COLUMNS}
    mapped2 = []
    for c in mapped:
        if c in ORDER_COLUMNS:
            mapped2.append(c)
            continue
        low = str(c).lower()
        if low in lower_map:
            mapped2.append(ORDER_HEADER_ALIAS[lower_map[low]])
        elif low in cn_lower:
            mapped2.append(cn_lower[low])
        else:
            mapped2.append(c)
    for cand, mode35 in ((mapped, "exact35"), (mapped2, "alias35")):
        if len(cand) == 35 and set(cand) == set(ORDER_COLUMNS):
            return mode35, cand
    if len(mapped2) == len(ORDER_COLUMNS_OLD34) and set(mapped2) == set(ORDER_COLUMNS_OLD34):
        return "merged34", mapped2
    expected = ORDER_COLUMNS_OLD34 if BACKUP_MERGED in mapped2 else ORDER_COLUMNS
    missing = [c for c in expected if c not in mapped2]
    extra = [c for c in mapped2 if c not in expected]
    raise ValueError(
        f"请使用 35 列分列模板或 34 列合并联系人模板。缺列={missing[:5]}，多列={extra[:5]}"
    )


# ===========================================================================
# 4. α / T / 容量来源常量
# ===========================================================================
DEFAULT_ALPHA = "0.80"
FIXED_T = "0.50"
ALPHA_MIN = Decimal("0")
ALPHA_MAX = Decimal("1")
SOURCE_MATRIX = "矩阵参考"
SOURCE_GEOMETRY = "体积推算"
CAPACITY_SOURCE_LABEL_MATRIX = "容量来源：矩阵参考"
CAPACITY_SOURCE_LABEL_GEOMETRY = "容量来源：体积推算"


def validate_alpha(v) -> str:
    """校验批级 α：``0 < α <= 1``；非法抛中文 ValueError，合法返回规范化字符串。

    保留原字符串形态（如 ``0.80``）以保证「同输入两次运行字节一致」。
    """
    s = str(v if v is not None else "").strip()
    if not s:
        raise ValueError("箱型容积折减系数 α 不能为空（取值 0<α≤1，默认 0.80）")
    try:
        d = Decimal(s)
    except (InvalidOperation, ValueError, ArithmeticError):
        raise ValueError(f"箱型容积折减系数 α 必须是数字：{s}")
    if not d.is_finite() or not (ALPHA_MIN < d <= ALPHA_MAX):
        raise ValueError(f"箱型容积折减系数 α 超出范围（0<α≤1）：{s}")
    return s


# ===========================================================================
# 5. Backup 拆列纯函数（R1–R5）+ 7 条固定用例
# ===========================================================================
@dataclass(frozen=True)
class BackupSplit:
    """Backup 拆列结果。"""

    name: str
    contact: str
    need_review: bool


# R1：中英文标签词（按长度降序剥离，避免「电话」先切碎「联系电话」）
_LABEL_WORDS = [
    "收货人及电话",
    "及电话",
    "第二联系人",
    "备用联系电话",
    "备用电话",
    "联系电话",
    "联系方式",
    "联系人",
    "Secondary contact",
    "Contact number",
    "Contact",
    "Phone",
    "Tel",
    "电话",
    "手机",
]
_LABELS_DESC = sorted(_LABEL_WORDS, key=len, reverse=True)
# R3：固话（含区号-号码）、手机号、纯数字号码
_PHONE_RE = re.compile(r"(?<!\d)(?:\d{3,4}-\d{6,8}|1\d{10}|\d{7,12})(?!\d)")
_BRACKET_RE = re.compile(r"[【】\[\]（）()]")
_SEP_CHARS_RE = re.compile(r"[【】\[\]（）()/\\,，;；:：\-]+")


def _join_sep(sep: str) -> str:
    """R4：分隔符归一。原本是「中文逗号 + 空白」时保留单空格，其余统一中文逗号。"""
    if ("，" in sep or "," in sep) and re.search(r"[,，]\s", sep):
        return "， "
    return "，"


def split_backup(raw) -> BackupSplit:
    """把 ``backup收货人及电话`` 原值拆为 ``Backup收货人`` / ``Backup联系方式``。

    R1 剥离中英文标签词与冒号/斜杠；R2 非电话文本作收货人、机构名去内部空格、
    姓名原样；R3 全部电话按出现顺序保序保留，不去重不截断；R4 分隔符归一；
    R5 空值两列均空、仅电话首列空、无法判定则原值留首列并 ``need_review=True``。
    """
    text = "" if raw is None else str(raw).strip()
    if not text or not re.search(r"[\w\u4e00-\u9fff]", text):
        return BackupSplit("", "", False)

    # R1：剥离标签词及其后可选的冒号与空白
    clean = text
    for word in _LABELS_DESC:
        clean = re.sub(re.escape(word) + r"\s*[：:]?\s*", " ", clean, flags=re.IGNORECASE)
    # R4：去括号
    clean = _BRACKET_RE.sub(" ", clean)

    # Only join grouped mobile numbers, never adjacent full phone numbers.
    clean = re.sub(r"(?<!\d)(1\d{2})[ \t-]+(\d{4})[ \t-]+(\d{4})(?!\d)", r"\1\2\3", clean)
    matches = list(_PHONE_RE.finditer(clean))
    if not matches:
        remainder = _SEP_CHARS_RE.sub(" ", clean)
        remainder = re.sub(r"\s+", "", remainder)
        # R5：含数字却无法识别为电话 → 无法判定，原值整体留首列、标待人工复核
        if re.search(r"\d", text) and remainder:
            return BackupSplit(text, "", True)
        return BackupSplit(remainder, "", False)

    # R3：全部电话保序；相邻电话之间的分隔符按 R4 归一
    contacts = [m.group() for m in matches]
    contact = contacts[0]
    for i in range(len(matches) - 1):
        sep = clean[matches[i].end() : matches[i + 1].start()]
        contact += _join_sep(sep) + contacts[i + 1]

    # R2：挖掉电话后的剩余非电话文本作收货人（去分隔符与空白）
    remainder = _PHONE_RE.sub(" ", clean)
    if re.search(r"\d", remainder):
        return BackupSplit(text, "", True)
    parts = [re.sub(r"\s+", "", part) for part in _SEP_CHARS_RE.split(remainder)]
    name = "/".join(filter(None, parts))
    return BackupSplit(name, contact, False)


# PRD §6.3 的 7 条固定用例（T1–T7）；T4 覆盖 "" 与 "【】" 两个输入。
BACKUP_CASES = [
    {
        "id": "T1",
        "name": "中文标签、机构名空格、多固话",
        "raws": ["【GCP 药房/联系电话： 0571-88122202， 0571-88123733】"],
        "name_expected": "GCP药房",
        "contact_expected": "0571-88122202， 0571-88123733",
        "need_review": False,
    },
    {
        "id": "T2",
        "name": "连字符分隔、手机号",
        "raws": ["【黄茹-15011078757】"],
        "name_expected": "黄茹",
        "contact_expected": "15011078757",
        "need_review": False,
    },
    {
        "id": "T3",
        "name": "中英文标签混排、斜杠与冒号",
        "raws": ["【Secondary contact/第二联系人：弥文娟 Contact number/联系电话：17757424472】"],
        "name_expected": "弥文娟",
        "contact_expected": "17757424472",
        "need_review": False,
    },
    {
        "id": "T4",
        "name": "空值",
        "raws": ["", "【】"],
        "name_expected": "",
        "contact_expected": "",
        "need_review": False,
    },
    {
        "id": "T5",
        "name": "仅电话",
        "raws": ["0571-88122202"],
        "name_expected": "",
        "contact_expected": "0571-88122202",
        "need_review": False,
    },
    {
        "id": "T6",
        "name": "多标签混排、多电话保序、分隔符归一",
        "raws": ["第二联系人：李雷 / 联系电话：13800000000，010-88886666；备用电话 13900000000"],
        "name_expected": "李雷",
        "contact_expected": "13800000000，010-88886666，13900000000",
        "need_review": False,
    },
    {
        "id": "T7",
        "name": "无标签、空格分隔、固话+手机",
        "raws": ["王芳 021-12345678 13911112222"],
        "name_expected": "王芳",
        "contact_expected": "021-12345678，13911112222",
        "need_review": False,
    },
]


def run_backup_cases() -> list:
    """执行 7 条固定用例，返回独立分组的自检结果（不并入 29 条原断言）。"""
    checks = []
    for case in BACKUP_CASES:
        details, ok = [], True
        for raw in case["raws"]:
            got = split_backup(raw)
            good = (
                got.name == case["name_expected"]
                and got.contact == case["contact_expected"]
                and got.need_review == case["need_review"]
            )
            ok = ok and good
            details.append(
                f"{raw!r} → 收货人={got.name!r} 联系方式={got.contact!r} 待复核={got.need_review}"
            )
        checks.append(
            {
                "name": f"Backup {case['id']} {case['name']}",
                "pass": ok,
                "detail": "；".join(details),
            }
        )
    return checks


# ===========================================================================
# 6. 导出列号自动推导（取消 39 / 33 等裸列号硬编码）
# ===========================================================================
def derive_text_columns(cols: list) -> list:
    """按列名推导 1-based 文本列号（防前导零丢失）。

    ``derive_text_columns(ORDER_COLUMNS)`` 恒产出 ``[3,5,7,12,19,20,21,22,34]``。
    """
    fields = set(ORDER_TEXT_FIELDS)
    return [i + 1 for i, c in enumerate(cols) if c in fields]


def derive_merge_cols(n_order: int, n_extra: int) -> list:
    """按订单列数 / 扩展列数推导 1-based 纵向合并列号。

    前 5 列（订单级）合并，第 6–12 列（品规级）不合并，第 13 列起（订单级 +
    扩展列）合并。``derive_merge_cols(35, 5)`` 恒产出
    ``list(range(1, 6)) + list(range(13, 41))``。
    """
    return list(range(1, 6)) + list(range(13, int(n_order) + int(n_extra) + 1))


# ===========================================================================
# 7. 异常去代码对照表（页面与导出文案统一适用）
# ===========================================================================
ANOMALY_CN = {
    "MULTI_ZONE_SPLIT": "同一张订单含多种温区，法规禁止混装",
    "MULTI_ZONE_IN_LINE": "同一行填写了多种温区，法规禁止混装",
    "INCOMPLETE": "某供应商方案不完整，需按下列缺失项补充",
    "incomplete_reasons": "方案不完整原因",
    "MAPPING_MISSING": "「箱型规格 / 体积档映射」缺该箱型的体积档，需补充后重新模拟",
    "NO_ROUTE_PRICE": "该线路缺有效报价，需补充报价或改选供应商",
    "SAP_UNMATCHED": "「产品体积主数据」缺该药品 SAP 的单件体积，需补充尺寸与单件体积",
    "VOLUME_INFEASIBLE": "单件体积超过箱型有效容积，或没有体积可行的箱型方案",
    "VOLUME_OVER": "方案总体积超过所选箱型的总有效容积",
    "ALPHA_UNCONFIRMED": "容积折减系数未确认（通道 W 不触发，通道 S 自检保留）",
    "CITY_EMPTY": "城市为空，红级阻断该票",
    "PROVINCE_LEVEL_NOT_CITY": "填到了省级而非地级市，红级阻断该票",
    "CITY_UNMAPPED": "城市未登记在区域字典，红级阻断该票",
    "ZONE_EMPTY": "运输温区为空，红级阻断该行",
    "ZONE_PARSE_ERROR": "运输温区写法无法识别，红级阻断该行",
    "QTY_NON_NUMERIC": "数量不是正整数，红级阻断该行",
    "CAPACITY_KEY_MISSING": "缺方案编号（容量矩阵键），红级阻断该行",
    "CAPACITY_KEY_AMBIGUOUS": "同一发运单元出现多个方案编号，容量键歧义，红级阻断",
    "GEO_KEY_EMPTY": "箱型规格缺供应商编码或箱型编码，红级阻断该行",
    "GEO_SUPPLIER_AMBIGUOUS": "同一供应商箱型有重复规格行，红级阻断该箱型",
    "DIM_NON_NUMERIC": "尺寸 / 体积 / 单价非正数或非数值，红级阻断该行",
    "DIM_UNIT_MISSING": "尺寸单位缺失（须为 mm 或 cm），红级阻断该行",
    "ITEM_VOLUME_MISSING": "缺生效单件体积，红级阻断该品规",
    "VOLUME_SOURCE_CONFLICT": "人工覆盖体积与推导值不一致（已留痕，不静默采用填报值）",
    "DUPLICATE_ITEM_VOLUME": "同一 SAP 与数据版本重复登记，红级阻断整批",
    "DUPLICATE_RATE": "同一线路报价重复，红级阻断该费率",
    "NON_NUMERIC_PRICE": "单价不是数字，已跳过该报价",
    "SURCHARGE_NOT_CONSUMED": "分项费用独立登记，本期不纳入总运费",
    "BOX_INNER_DIMS_MISSING": "缺箱内尺寸，已退化为标称容积×系数并标注",
    "EFFECTIVE_VOLUME_CONFLICT": "填报有效容积与系统重算值不一致（以重算值为准）",
    "FACTOR_OUT_OF_RANGE": "容积折减系数超出 0<系数≤1，红级阻断该箱型",
    "FATAL": "红级阻断",
    "WARN": "警告",
    "SKIP": "已跳过",
    "severity": "级别",
    "reason_code": "异常说明",
    "zone_id": "原始温区中文",
    "unit_id": "发运单元（第几票、哪个温区）",
    "supplier_id": "供应商名称（编码保留于括号）",
    "box_id": "箱型名称（编码保留于括号）",
    "group_id": "报价温区组",
    "project_id": "方案编号",
    "band_id": "体积档",
    "excluded": "未纳入清单",
    "rejects": "体积前置过滤下钻清单",
}

# 内部温区代码 → 中文原始温区（去除页面上的 zone_id 类代码）
ZONE_CN = {
    "Z_2_8": "2-8℃",
    "Z_15_25": "15~25℃",
    "Z_20_25": "20~25℃",
    "Z_20_30": "20~30℃",
    "Z_NEG25_15": "-25~-15℃",
    "Z_DRYICE": "干冰温区",
}

_SCRUB_KEYS = sorted(
    set(
        list(ANOMALY_CN.keys())
        + list(ZONE_CN.keys())
        + ["reason_code", "incomplete_reasons", "severity", "amount_status", "excluded", "rejects"]
    ),
    key=len,
    reverse=True,
)
# 残留的下划线英文标识符（如自检断言名里的字段名）一律隐藏，保证页面零代码。
_IDENT_RE = re.compile(r"\b[A-Za-z][A-Za-z0-9]*(?:_[A-Za-z0-9]+)+\b")


def scrub_internal_codes(text) -> str:
    """把文本里残留的内部代码替换为中文自然语言（展示层最后一道防线）。"""
    s = "" if text is None else str(text)
    for key in _SCRUB_KEYS:
        if key in s:
            s = s.replace(key, ANOMALY_CN.get(key) or ZONE_CN.get(key) or key)
    s = _IDENT_RE.sub("（内部标识已略去）", s)
    return s


LEVEL_CN = {"FATAL": "红级阻断", "WARN": "警告", "SKIP": "已跳过", "INFO": "提示"}


def level_cn(level) -> str:
    """级别 → 中文自然语言。"""
    return LEVEL_CN.get(str(level or "").strip().upper(), "警告")


# ===========================================================================
# 8. 模板示例行（PRD §5②；模板下载 = 中文表头 + 1 行示例）
# ===========================================================================
TEMPLATE_EXAMPLE = {
    "quotes": {
        "供应商编码": "S1",
        "供应商名称": "生生物流",
        "是否含税": "Y",
        "报价温区组编码": "G1",
        "组内业务温区": "2-8℃|15-25℃",
        "体积档编码": "V1",
        "体积档名称": "0-15L",
        "档位下限（L）": "0",
        "档位上限（L）": "15",
        "始发城市": "苏州",
        "目的城市": "北京",
        "单价（元/箱）": "240",
    },
    "geo": {
        "供应商编码": "S1",
        "箱型编码": "BX28",
        "箱型名称": "28L 保温箱",
        "标称容积（L）": "28",
        "箱内长度（mm）": "304",
        "箱内宽度（mm）": "304",
        "箱内高度（mm）": "304",
        "尺寸单位": "mm",
    },
    "pv": {
        "药物SAP编码": "CN05-IBI363010",
        "药物名称": "注射用重组蛋白A",
        "长度（mm）": "100",
        "宽度（mm）": "80",
        "高度（mm）": "60",
        "尺寸单位": "mm",
        "尺寸体积（L）": "0.48",
        "单件体积（L）": "0.48",
        "包装规格": "5支/盒",
        "最小包装单位": "盒",
    },
    "cap": {
        "供应商": "生生物流",
        "箱型编码": "BX28",
        "产品": "CN04-IBI363019",
        "最大装箱数量": "11",
        "最小包装单位": "盒/瓶/支",
    },
}
