import type { ThemeConfig } from 'antd';
export const workbenchTheme: ThemeConfig = {
  token: {
    colorPrimary: '#006ba6',
    colorInfo: '#006ba6',
    colorSuccess: '#16835a',
    colorError: '#c0392b',
    colorText: '#112d4e',
    colorBorder: '#c7d8e8',
    fontSize: 13,
    fontFamily: 'system-ui, "PingFang SC", "Microsoft YaHei", sans-serif',
    borderRadius: 6,
    controlHeight: 32,
  },
  components: {
    Modal: { titleFontSize: 18, titleLineHeight: 1.45 },
    Table: {
      headerBg: '#f5f9fd',
      headerColor: '#506680',
      rowHoverBg: '#f3f8ff',
      cellPaddingBlockSM: 6,
    },
    Form: { itemMarginBottom: 14, verticalLabelPadding: '0 0 4px' },
    Button: { primaryShadow: 'none' },
  },
};
