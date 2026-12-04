# «في ملفات الشراء» flag on /supply exports (short design)

Status: owner approved 2026-12-04.

## Intent

Buyers order from the purchasing engine's order files: the demand pivot, and the advanced (Croston)
supplier order sheet. Items also show up in the exports of «التوريد والمعدلات» (/supply). Without a
marker, the same item can be ordered twice, or an item that is on no order file can be missed. Every
/supply export gets a column saying whether the item is already requested on a recent order file.

## Goals

- Every item-level Excel export on /supply shows whether the item was requested (positive gap) on a
  pivot or Croston file downloaded in the last N days. N defaults to 7, and purchasing can change it.
- The column shows which file, its date and the quantity requested on it.

## Non-goals

- No change to any engine number, gap or the order files themselves.
- No change to the P-31 receipt check's behaviour. It keeps reading pivot sheets only.
- No SOFTECH access.

## Approaches

- **Chosen: record what was downloaded and look it up at export time.**
  - Pivot downloads are already recorded (`PivotSheetSnapshot`, P-31). The Croston order sheet starts
    being recorded the same way.
  - This matches "already on the file buyers ordered from".
- **Rejected: recompute the engine's gap at export time.** It shows what should be ordered, not what
  is already on an order file.
- **Rejected: upload the purchasing Excel to /supply each time.** Manual and easy to forget.

## Design

- **Recording:**
  - `PivotSheetSnapshot` gains `sheet`: `pivot` (the default, so existing rows stay pivot) or
    `croston`.
  - `advanced_pivot_export` (the «طلب الموردين» sheet) records one snapshot per download: the items
    with total boxes > 0, with `total_gap` = total boxes and the item's supplier code.
  - It uses the same `record_snapshot` (same-day dedup per sheet type). A recording failure never
    breaks the download.
  - The receipt check filters `sheet='pivot'`.
- **Setting:** `SystemSetting` key `order_file_flag_days`, default 7, minimum 1.
- **Lookup:** for a list of item codes, the newest snapshot of either sheet type in the window whose
  lines hold the code. It runs one query, whatever the number of codes.
- **Columns** (header text exact):
  - «في ملفات الشراء (آخر N يوم)», with the value one of:
    - «مطلوب — بيفوت DD/MM (qty)»
    - «مطلوب — كروستون DD/MM (qty)»
    - «غير موجود — يحتاج طلب منفصل»
  - «تاريخ آخر ملف»: a date cell, empty when the item is on no file.
- **Placement:** right after code and name in row-built exports. At the end of the item sheet for
  formula-driven workbooks («تجميعي» in the ISR fulfilment workbook), so no formula's column letters
  move.
- **Notes:** each export's «الشرح» / notes sheet gets one line on the columns. If an export has no
  notes sheet, the header gets a cell comment instead.
- **Exports covered:**
  - rates push;
  - ISR transfer pairs;
  - distribution preview;
  - distribution plan;
  - ISR fulfilment workbook (also the WhatsApp analysis);
  - availability inbox;
  - supplier comparison;
  - purchase prices;
  - bought dearer;
  - missing bonus;
  - out here;
  - supply cases;
  - order list;
  - supplier-code report (if its rows are items).

## Known limit

Croston files downloaded before release were never recorded. The flag is reliable for Croston one
window (N days) after release.

## Left to the builder

The exact insertion point in each export, keeping its existing freeze panes, filters and the
«بيانات الصنف» block intact.
