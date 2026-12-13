import type { ThemeConfig } from 'antd';
export const workbenchTheme: ThemeConfig = {
  token: {
    colorPrimary: '#2f5597',
    colorInfo: '#2f5597',
    colorSuccess: '#16835a',
    colorError: '#c0392b',
    colorText: '#1d2939',
    colorBorder: '#d7e0eb',
    fontSize: 13,
    fontFamily: '"Microsoft YaHei", "PingFang SC", sans-serif',
    borderRadius: 6,
    controlHeight: 32,
  },
  components: {
    Table: {
      headerBg: '#f4f8fc',
      headerColor: '#52657e',
      rowHoverBg: '#f3f8ff',
      cellPaddingBlockSM: 6,
    },
    Form: { itemMarginBottom: 14, verticalLabelPadding: '0 0 4px' },
    Button: { primaryShadow: 'none' },
  },
};
