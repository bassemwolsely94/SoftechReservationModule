"""
export_kpi_sheet  (doc 16, Phase 7)
===================================
Export the owner's legacy-format monthly target workbook FROM the KPI board: the same
kpi_board.board_snapshot the /kpi-board screen shows (approved targets, actuals through the last
FULL day of data), as per-branch KPI rows + weighted scoring + chain totals + call-center +
management block. Read-only; never touches SOFTECH.

Usage:
  python manage.py export_kpi_sheet --year 2026 --month 10
  python manage.py export_kpi_sheet --year 2026 --month 9 \
        --recon "path/to/تارجت شهر سبتمبر2026.xlsx" --out sept_check.xlsx
"""
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = 'Export the legacy-format KPI target workbook (same numbers as the KPI board).'

    def add_arguments(self, parser):
        parser.add_argument('--year', type=int, required=True)
        parser.add_argument('--month', type=int, required=True)
        parser.add_argument('--out', help='output .xlsx path (default ./kpi_target_<Y>_<M>.xlsx)')
        parser.add_argument('--recon', action='append', default=[],
                            help='legacy xlsx path(s) for a reconciliation sheet (same month)')

    def handle(self, *args, **o):
        from apps.forecasting import kpi_board
        from apps.forecasting.kpi_export import build_target_workbook
        from core.export_safety import neutralise_formulas
        if not 1 <= o['month'] <= 12:
            raise CommandError('--month must be 1-12')
        out = o.get('out') or f"kpi_target_{o['year']}_{o['month']:02d}.xlsx"
        snap = kpi_board.board_snapshot(o['year'], o['month'])
        wb = build_target_workbook(snap, recon_legacy=o.get('recon') or None)
        # live target formulas stay; anything not plain arithmetic is written as text (R5)
        neutralise_formulas(wb, keep_safe_formulas=True).save(out)
        self.stdout.write(self.style.SUCCESS(
            f"Wrote {out}  (data through {snap['data_through']}; sheets: {', '.join(wb.sheetnames)})"))
