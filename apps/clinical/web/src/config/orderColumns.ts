import type { OrderRow } from '@/services/api';
export type OrderColumn = {
  key: keyof OrderRow;
  label: string;
};

export const ORDER_COLUMNS: readonly OrderColumn[] = [
  { key: 'submitter', label: '提交人' },
  { key: 'plan_id', label: '方案编号' },
  { key: 'center_id', label: '中心编号' },
  { key: 'logistics_review', label: '物流部审核修改项' },
  { key: 'center_sap', label: '收货中心SAP编号' },
  { key: 'drug_name', label: '药物名称' },
  { key: 'drug_sap', label: '药物SAP编码' },
  { key: 'zone_raw', label: '运输温区' },
  { key: 'unit', label: '最小包装单位' },
  { key: 'qty', label: '数量' },
  { key: 'package_batch', label: '指定包装批次' },
  { key: 'irt_order', label: 'IRT系统订单号' },
  { key: 'arrival_time', label: '到货时间' },
  { key: 'special_requirement', label: '特殊要求' },
  { key: 'hospital_city', label: '医院所在城市' },
  { key: 'hospital_name', label: '医院名称' },
  { key: 'hospital_address', label: '医院地址' },
  { key: 'receiver', label: '第一收货人' },
  { key: 'receiver_phone', label: '第一收货人电话' },
  { key: 'backup_receiver', label: 'Backup收货人' },
  { key: 'backup_contact', label: 'Backup联系方式' },
  { key: 'attachment', label: '申请单附件' },
  { key: 'serial_requirement', label: '是否要求编码连号' },
  { key: 'expiry_requirement', label: '药物效期要求' },
  { key: 'submit_time', label: '提交时间' },
  { key: 'update_time', label: '更新时间' },
  { key: 'creator', label: '创建人' },
  { key: 'creator_dept', label: '创建人.部门' },
  { key: 'creator_dept_tree', label: '创建人.部门树' },
  { key: 'creator_manager', label: '创建人.直属上级' },
  { key: 'creator_title', label: '创建人.职位' },
  { key: 'creator_email', label: '创建人.邮箱' },
  { key: 'updater', label: '更新人' },
  { key: 'unique_value', label: '唯一值' },
  { key: 'parent_record', label: '父记录' },
] as const;

export const orderFields = ['plan_id', 'center_id', 'center_sap'] as const;
type OrderIdentity = Pick<OrderRow, (typeof orderFields)[number]>;
export const reservedInOrderId = /[|/#]/;

export function orderParts(row: OrderIdentity) {
  return orderFields.map((key) => row[key].trim());
}

export function orderKey(row: OrderIdentity): string {
  const parts = orderParts(row);
  // Invalid drafts must remain distinct while the operator corrects their identifiers.
  return parts.some((value) => reservedInOrderId.test(value))
    ? '#' + JSON.stringify(parts)
    : parts.join('|');
}
