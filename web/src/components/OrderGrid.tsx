import { useCallback, useMemo } from "react";
import { AgGridReact } from "ag-grid-react";
import type { CellValueChangedEvent, ColDef } from "ag-grid-community";
import "ag-grid-community/styles/ag-grid.css";
import "ag-grid-community/styles/ag-theme-quartz.css";
import type { DatasetKindColumn } from "../api";

export default function OrderGrid({
  columns,
  rows,
  hidden,
  onChange,
}: {
  columns: DatasetKindColumn[];
  rows: Record<string, unknown>[];
  hidden: Set<string>;
  onChange: (rows: Record<string, unknown>[]) => void;
}) {
  const visible = useMemo(
    () => columns.filter((column) => !hidden.has(column.key)),
    [columns, hidden],
  );

  const rowData = useMemo(
    () =>
      rows.map((row, index) => ({
        ...row,
        __row: String(index + 1),
      })),
    [rows],
  );

  const columnDefs = useMemo<ColDef[]>(
    () => [
      {
        field: "__row",
        headerName: "#",
        width: 56,
        pinned: "left",
        editable: false,
        sortable: false,
        resizable: false,
        suppressMovable: true,
      },
      ...visible.map((column) => ({
        field: column.key,
        headerName: column.cn,
        headerTooltip: column.note,
        editable: true,
        minWidth: 140,
      })),
    ],
    [visible],
  );

  const gridHeight = Math.min(560, Math.max(260, 56 + rows.length * 40));

  const defaultColDef = useMemo<ColDef>(
    () => ({
      editable: true,
      sortable: false,
      filter: false,
      resizable: true,
      minWidth: 120,
    }),
    [],
  );

  const onCellValueChanged = useCallback(
    (event: CellValueChangedEvent) => {
      const field = event.colDef.field;
      if (!field || field === "__row") return;
      const index = Number(event.data.__row) - 1;
      if (Number.isNaN(index)) return;
      onChange(
        rows.map((row, rowIndex) =>
          rowIndex === index ? { ...row, [field]: event.newValue ?? "" } : row,
        ),
      );
    },
    [onChange, rows],
  );

  return (
    <div className="ag-theme-quartz order-grid" style={{ height: gridHeight }}>
      <AgGridReact
        rowData={rowData}
        columnDefs={columnDefs}
        defaultColDef={defaultColDef}
        getRowId={(params) => String(params.data.__row)}
        onCellValueChanged={onCellValueChanged}
        singleClickEdit
        stopEditingWhenCellsLoseFocus
        rowHeight={40}
        headerHeight={40}
        animateRows={false}
        suppressCellFocus={false}
      />
    </div>
  );
}
