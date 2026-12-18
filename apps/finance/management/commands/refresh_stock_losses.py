"""
refresh_stock_losses — rebuild the monthly stock losses shown under gross profit (apps/finance/loss_bridge.py).

  python manage.py refresh_stock_losses             # every whole month the stock-ledger mirror holds
  python manage.py refresh_stock_losses --days 45   # only the months touched by the last 45 days

Reads and writes our own database only (never SOFTECH). The scheduler runs it after each stock-ledger sync.
"""
import datetime as _dt

from django.core.management.base import BaseCommand
from django.utils import timezone


class Command(BaseCommand):
    help = 'Rebuild the monthly stock losses (170/70, 150/50, 160, 120) from the stock-ledger mirror.'

    def add_arguments(self, parser):
        parser.add_argument('--days', type=int, default=None, help='Only months touched by the last N days.')

    def handle(self, *args, **opts):
        from apps.finance.loss_bridge import refresh
        since = None if opts['days'] is None else timezone.localdate() - _dt.timedelta(days=opts['days'])
        months = refresh(since=since)
        self.stdout.write(f"Months written: {', '.join(months) or 'none (the stock-ledger mirror is empty)'}")
