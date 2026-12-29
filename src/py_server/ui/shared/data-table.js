/** 可搜索、可导出 UTF-8 BOM CSV 的通用数据表格。 */
import { escapeHtml } from "./format.js";

function csvCell(value) {
  const text = String(value ?? "");
  return /[",\r\n]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text;
}

function safeFilename(name) {
  return String(name || "export").replace(/[\\/:*?"<>|]/g, "_");
}

function valueOf(row, column) {
  if (typeof column.value === "function") return column.value(row);
  return row?.[column.key] ?? "";
}

export function renderDataTable(container, {
  columns,
  rows,
  filename = "export",
  searchPlaceholder = "搜索表格内容...",
  showToolbar = true,
  selectable = false,
  selectedIndex = -1,
  onSelect,
  emptyText = "暂无数据",
  maxVisibleRows = 0,
}) {
  if (!container) return;
  const sourceRows = Array.isArray(rows) ? rows : [];
  const indexedRows = sourceRows.map((row, index) => ({ row, index }));
  let filtered = indexedRows;

  container.innerHTML = `
    <div class="data-table-block">
      ${showToolbar ? `
        <div class="data-table-toolbar">
          <input type="search" placeholder="${escapeHtml(searchPlaceholder)}" aria-label="搜索表格">
          <div class="data-table-toolbar__actions">
            <span class="data-table-count"></span>
            <button class="btn small" type="button" data-role="csv-download">下载 CSV</button>
          </div>
        </div>` : ""}
      <div class="table-scroll"></div>
    </div>`;
  const search = container.querySelector('input[type="search"]');
  const count = container.querySelector(".data-table-count");
  const tableScroll = container.querySelector(".table-scroll");
  const downloadButton = container.querySelector('[data-role="csv-download"]');
  const visibleRowLimit = Math.max(0, Math.trunc(Number(maxVisibleRows) || 0));

  function syncVisibleRowLimit(rowCount) {
    const limited = visibleRowLimit > 0 && rowCount > visibleRowLimit;
    tableScroll.classList.toggle("table-scroll--limited", limited);
    if (!limited) {
      tableScroll.style.removeProperty("--table-visible-rows");
      tableScroll.removeAttribute("tabindex");
      tableScroll.removeAttribute("aria-label");
      return;
    }
    tableScroll.style.setProperty("--table-visible-rows", String(visibleRowLimit));
    tableScroll.tabIndex = 0;
    tableScroll.setAttribute("aria-label", `可纵向滚动，当前最多显示 ${visibleRowLimit} 行`);
  }

  function draw() {
    const query = String(search?.value || "").trim().toLowerCase();
    filtered = query
      ? indexedRows.filter(({ row }) => columns.some((column) => String(valueOf(row, column) ?? "").toLowerCase().includes(query)))
      : indexedRows;
    syncVisibleRowLimit(filtered.length);
    if (count) count.textContent = `${filtered.length} / ${sourceRows.length} 条`;
    if (!filtered.length) {
      tableScroll.innerHTML = `<div class="empty-state compact">${escapeHtml(emptyText)}</div>`;
      return;
    }
    tableScroll.innerHTML = `
      <table class="data-table ${selectable ? "data-table--selectable" : ""}">
        <thead><tr>${columns.map((column) => `<th>${escapeHtml(column.label)}</th>`).join("")}</tr></thead>
        <tbody>
          ${filtered.map(({ row, index }) => `
            <tr data-row-index="${index}" class="${index === selectedIndex ? "is-selected" : ""}" ${selectable ? 'tabindex="0" role="button" aria-selected="' + (index === selectedIndex) + '"' : ""}>
              ${columns.map((column) => {
                const value = valueOf(row, column);
                return `<td${column.className ? ` class="${column.className}"` : ""}>${escapeHtml(column.format ? column.format(value, row) : value)}</td>`;
              }).join("")}
            </tr>`).join("")}
        </tbody>
      </table>`;
    if (!selectable) return;
    tableScroll.querySelectorAll("tr[data-row-index]").forEach((tr) => {
      const index = Number(tr.dataset.rowIndex);
      const select = () => onSelect?.(index, sourceRows[index]);
      tr.addEventListener("click", select);
      tr.addEventListener("keydown", (event) => {
        if (!["Enter", " "].includes(event.key)) return;
        event.preventDefault();
        select();
      });
    });
  }

  function downloadCsv() {
    const lines = [
      columns.map((column) => csvCell(column.label)).join(","),
      ...filtered.map(({ row }) => columns.map((column) => {
        const value = valueOf(row, column);
        return csvCell(column.format ? column.format(value, row) : value);
      }).join(",")),
    ];
    const blob = new Blob([`\uFEFF${lines.join("\r\n")}`], { type: "text/csv;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `${safeFilename(filename)}.csv`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  search?.addEventListener("input", draw);
  downloadButton?.addEventListener("click", downloadCsv);
  draw();
}
