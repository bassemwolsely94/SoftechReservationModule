"""
apps/finance/views.py — Finance Intelligence Platform API views.

All views require IsAuthenticated.
Trigger endpoints (sync, discover) additionally require admin/pharmacist role.
"""

from core.stable_ordering import StableOrderingMixin
from decimal import Decimal

from django.db.models import Count, Q, Sum
from rest_framework import filters, generics, status
from apps.catalog.wildcard import WildcardSearchFilter, wq
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated

from core import branch_scope
from core.multi_filter import filter_in, multi_ids, multi_values
from core.permissions import deny_unless, matrix_permission
from core.threads import start_thread

FINANCE = matrix_permission('finance')        # every finance view checks the matrix (Batch 4, Z-3)
from rest_framework.response import Response

from . import loss_bridge
from .models import (
    Account,
    AccountBalance,
    ExpenseRecord,
    FinanceSchemaTable,
    FinanceSyncRun,
    FinancialPeriod,
    FinancialSnapshot,
    JournalEntry,
    TreasuryMovement,
)
from .serializers import (
    AccountBalanceSerializer,
    AccountSerializer,
    AccountTreeSerializer,
    ExpenseRecordSerializer,
    FinanceSchemaTableListSerializer,
    FinanceSchemaTableSerializer,
    FinanceSyncRunSerializer,
    FinancialPeriodSerializer,
    FinancialSnapshotKPISerializer,
    FinancialSnapshotSerializer,
    JournalEntryListSerializer,
    JournalEntrySerializer,
    TreasuryMovementSerializer,
)


# ── Permission helpers ────────────────────────────────────────────────────────

# Owner decision B-1 (2026-10-30): company-wide finance (consolidated snapshots, every branch's
# P&L) is for the all-branch roles — admin, quality manager and the HQ roles. A branch user with a
# finance grant (pharmacist) sees their own branch's rows only; branch-less (company) rows never.
def _fin(qs, request):
    ids = branch_scope.branch_ids(request.user)
    return qs if ids is None else qs.filter(branch_id__in=ids)


def _expense_filters(qs, p, sub_category=True):
    """category / sub_category / branch_id filters of the expense screens — each takes one value or
    several (?category=rent,salaries). Applied after _fin, so they only narrow the branch scope; a
    branch_id made only of junk matches nothing. sub_category keeps its contains-match, OR'ed."""
    qs = filter_in(qs, 'category', multi_values(p, 'category'))
    if sub_category:
        subs = multi_values(p, 'sub_category')
        if subs:
            cond = Q()
            for s in subs:
                cond |= wq(s, 'sub_category')
            qs = qs.filter(cond)
    if p.get('branch_id'):
        qs = filter_in(qs, 'branch_id', multi_ids(p, 'branch_id') or [0])
    return qs


def _company(request):
    return branch_scope.sees_everything(request.user)


def _is_admin_or_pharmacist(user) -> bool:
    try:
        return user.staff_profile.role in ('admin', 'pharmacist') or user.is_superuser
    except Exception:
        return user.is_staff or user.is_superuser


# ── Period helpers ────────────────────────────────────────────────────────────

def _latest_period() -> FinancialPeriod | None:
    return FinancialPeriod.objects.filter(period_type='month').order_by('-year', '-month').first()


def _period_from_params(request) -> FinancialPeriod | None:
    period_id = request.query_params.get('period_id')
    if period_id:
        return FinancialPeriod.objects.filter(pk=period_id).first()
    year  = request.query_params.get('year')
    month = request.query_params.get('month')
    if year and month:
        return FinancialPeriod.objects.filter(year=int(year), month=int(month)).first()
    return _latest_period()


# ══════════════════════════════════════════════════════════════════════════════
# DASHBOARD
# ══════════════════════════════════════════════════════════════════════════════

@api_view(['GET'])
@permission_classes([IsAuthenticated, FINANCE])
def finance_dashboard(request):
    """
    Consolidated financial dashboard.
    Returns KPIs for the requested period (default: latest).
    Query params: period_id | year + month | branch_id
    """
    period = _period_from_params(request)
    if not period:
        return Response({'detail': 'No financial data found. Run sync first.'}, status=404)

    branch_id = request.query_params.get('branch_id')

    # Consolidated (branch=None) snapshot
    qs = _fin(FinancialSnapshot.objects.filter(period=period), request)
    consolidated = qs.filter(branch__isnull=True).first()

    # All branch snapshots for this period
    branch_snapshots = qs.filter(branch__isnull=False)
    if branch_id:
        branch_snapshots = branch_snapshots.filter(branch_id=branch_id)
    if consolidated is None and not _company(request):
        consolidated = branch_snapshots.first()     # a branch user's headline = their branch

    # YTD monthly trend (current year); cost_basis per month — months not re-synced since FRD-1 are on
    # another basis (review I1), so their profit is blank and the screen labels them
    trend = []
    for s in (_fin(FinancialSnapshot.objects.filter(
            period__year=period.year,
            period__period_type='month',
            **({'branch__isnull': True} if _company(request) else {}),
        ), request).select_related('period').order_by('period__month')):
        on_cost = s.cost_basis == 'softech'
        trend.append({
            'period__label': s.period.label, 'period__month': s.period.month,
            'net_revenue': s.net_revenue, 'total_purchases': s.total_purchases,
            'gross_profit': s.gross_profit if on_cost else None,
            'net_profit': s.net_profit if on_cost else None,
            'cost_basis': s.cost_basis,
        })

    last_sync = FinanceSyncRun.objects.order_by('-started_at').first()

    snap = consolidated or FinancialSnapshot()
    on_cost = snap.cost_basis == 'softech'

    def cost(value):   # FRD-1: blank, never revenue − purchases or revenue − 0
        return value if on_cost else None

    return Response({
        'period_label':     period.label,
        'period_id':        period.pk,
        'net_revenue':      snap.net_revenue,
        'gross_revenue':    snap.gross_revenue,
        'returns_value':    snap.returns_value,
        'gross_profit':     cost(snap.gross_profit),
        'gross_margin_pct': cost(float(snap.gross_margin_pct)),
        'net_profit':       cost(snap.net_profit),
        'net_margin_pct':   cost(float(snap.net_margin_pct)),
        'total_purchases':  snap.total_purchases,
        'net_purchases':    snap.net_purchases,
        'total_expenses':   snap.total_expenses,
        'net_cash_flow':    snap.net_cash_flow,
        'inventory_value':  snap.inventory_value,
        'is_complete':      snap.complete,
        'cost_basis':       snap.cost_basis,
        'cost_basis_label': snap.cost_basis_label,
        'trend_mixed_basis': any(t['cost_basis'] != 'softech' for t in trend),
        'branch_snapshots': FinancialSnapshotKPISerializer(branch_snapshots, many=True).data,
        'monthly_trend':    trend,
        'last_sync':        FinanceSyncRunSerializer(last_sync).data if last_sync else None,
    })


# ══════════════════════════════════════════════════════════════════════════════
# PERIODS
# ══════════════════════════════════════════════════════════════════════════════

class FinancialPeriodListView(generics.ListAPIView):
    permission_classes  = [IsAuthenticated, FINANCE]
    serializer_class    = FinancialPeriodSerializer
    queryset            = FinancialPeriod.objects.all()
    filter_backends     = [filters.OrderingFilter]
    ordering_fields     = ['year', 'month']
    ordering            = ['-year', '-month']


# ══════════════════════════════════════════════════════════════════════════════
# CHART OF ACCOUNTS
# ══════════════════════════════════════════════════════════════════════════════

class AccountListView(StableOrderingMixin, generics.ListAPIView):
    permission_classes = [IsAuthenticated, FINANCE]
    serializer_class   = AccountSerializer
    filter_backends    = [WildcardSearchFilter, filters.OrderingFilter]
    search_fields      = ['code', 'name', 'name_ar', 'softech_code']
    ordering_fields    = ['code', 'name_ar', 'account_type', 'nature', 'level', 'is_leaf']
    ordering           = ['code']

    def get_queryset(self):
        qs = Account.objects.all()
        atype  = self.request.query_params.get('account_type')
        active = self.request.query_params.get('is_active')
        if atype:
            qs = qs.filter(account_type=atype)
        if active is not None:
            qs = qs.filter(is_active=active.lower() == 'true')
        return qs


@api_view(['GET'])
@permission_classes([IsAuthenticated, FINANCE])
def account_tree(request):
    """Return root accounts with their children nested (for small COA trees)."""
    roots = Account.objects.filter(parent__isnull=True, is_active=True).order_by('code')
    return Response(AccountTreeSerializer(roots, many=True).data)


# ══════════════════════════════════════════════════════════════════════════════
# FINANCIAL SNAPSHOTS
# ══════════════════════════════════════════════════════════════════════════════

class FinancialSnapshotListView(generics.ListAPIView):
    permission_classes = [IsAuthenticated, FINANCE]
    serializer_class   = FinancialSnapshotSerializer
    filter_backends    = [filters.OrderingFilter]
    ordering_fields    = ['period', 'net_revenue', 'gross_profit']
    ordering           = ['-period']

    def get_queryset(self):
        qs = _fin(FinancialSnapshot.objects.select_related('period', 'branch'), self.request)
        period_id = self.request.query_params.get('period_id')
        branch_id = self.request.query_params.get('branch_id')
        year      = self.request.query_params.get('year')
        if period_id:
            qs = qs.filter(period_id=period_id)
        if branch_id:
            qs = qs.filter(branch_id=branch_id)
        elif self.request.query_params.get('consolidated') == 'true':
            qs = qs.filter(branch__isnull=True)
        if year:
            qs = qs.filter(period__year=year)
        return qs


# ══════════════════════════════════════════════════════════════════════════════
# P&L STATEMENT
# ══════════════════════════════════════════════════════════════════════════════

@api_view(['GET'])
@permission_classes([IsAuthenticated, FINANCE])
def profit_and_loss(request):
    """
    Profit & Loss statement for a period.
    Returns a structured P&L with revenue, COGS, gross profit, expenses, net profit.
    Query params: period_id | year+month | branch_id
    """
    period = _period_from_params(request)
    if not period:
        return Response({'detail': 'Period not found.'}, status=404)

    branch_id = request.query_params.get('branch_id')
    snap_qs   = _fin(FinancialSnapshot.objects.filter(period=period), request)
    if branch_id:
        snap_qs = snap_qs.filter(branch_id=branch_id)
    elif _company(request):
        snap_qs = snap_qs.filter(branch__isnull=True)

    snap = snap_qs.first()
    if not snap:
        return Response({'detail': 'No snapshot for this period. Run sync first.'}, status=404)

    on_cost = snap.cost_basis == 'softech'

    def cost(value):   # FRD-1: blank, never revenue − purchases or revenue − 0
        return value if on_cost else None

    losses = None      # F4: stock losses under gross profit, same branch scope as the snapshot
    if period.period_type == 'month' and period.month:
        losses = loss_bridge.month_bridge(
            period.year, period.month, (snap.branch.softech_branch_id or '') if snap.branch else None,
            cost(snap.gross_profit), snap.net_revenue)

    return Response({
        'period':       period.label,
        'branch':       snap.branch.name if snap.branch else 'موحد',
        'revenue': {
            'gross_revenue':  snap.gross_revenue,
            'returns_value':  snap.returns_value,
            'net_revenue':    snap.net_revenue,
        },
        'cogs': {
            'total_purchases':        snap.total_purchases,
            'total_purchase_returns': snap.total_purchase_returns,
            'net_purchases':          snap.net_purchases,   # a memo line: not the cost of sales
            'cogs':                   cost(snap.cogs),      # SOFTECH cost of sales (FRD-1)
        },
        'gross_profit':    cost(snap.gross_profit),
        'gross_margin_pct': cost(float(snap.gross_margin_pct)),
        'losses':          losses,
        'expenses': {
            'payroll':    snap.payroll_expenses,
            'rent':       snap.rent_expenses,
            'utilities':  snap.utility_expenses,
            'other':      snap.other_expenses,
            'total':      snap.total_expenses,
        },
        'operating_profit':  cost(snap.operating_profit),
        'ebitda':            cost(snap.ebitda),
        'net_profit':        cost(snap.net_profit),
        'net_margin_pct':    cost(float(snap.net_margin_pct)),
        'is_complete':       snap.complete,
        'cost_basis':        snap.cost_basis,
        'cost_basis_label':  snap.cost_basis_label,
        'computed_at':       snap.computed_at,
    })


# ══════════════════════════════════════════════════════════════════════════════
# JOURNAL ENTRIES
# ══════════════════════════════════════════════════════════════════════════════

class JournalEntryListView(generics.ListAPIView):
    permission_classes = [IsAuthenticated, FINANCE]
    filter_backends    = [WildcardSearchFilter, filters.OrderingFilter]
    search_fields      = ['softech_number', 'description', 'reference']
    ordering_fields    = ['entry_date', 'total_debit']
    ordering           = ['-entry_date']

    def get_serializer_class(self):
        if self.request.query_params.get('detail') == 'true':
            return JournalEntrySerializer
        return JournalEntryListSerializer

    def get_queryset(self):
        qs = _fin(JournalEntry.objects.select_related('branch', 'period'), self.request)
        period_id  = self.request.query_params.get('period_id')
        entry_type = self.request.query_params.get('entry_type')
        branch_id  = self.request.query_params.get('branch_id')
        if period_id:
            qs = qs.filter(period_id=period_id)
        if entry_type:
            qs = qs.filter(entry_type=entry_type)
        if branch_id:
            qs = qs.filter(branch_id=branch_id)
        return qs


class JournalEntryDetailView(generics.RetrieveAPIView):
    permission_classes = [IsAuthenticated, FINANCE]
    serializer_class   = JournalEntrySerializer
    queryset           = JournalEntry.objects.prefetch_related('lines__account')

    def get_queryset(self):
        return _fin(super().get_queryset(), self.request)


# ══════════════════════════════════════════════════════════════════════════════
# ACCOUNT BALANCES  (Trial Balance)
# ══════════════════════════════════════════════════════════════════════════════

class AccountBalanceListView(generics.ListAPIView):
    permission_classes = [IsAuthenticated, FINANCE]
    serializer_class   = AccountBalanceSerializer
    filter_backends    = [filters.OrderingFilter]
    ordering_fields    = ['account__code', 'closing_balance']
    ordering           = ['account__code']

    def get_queryset(self):
        qs = _fin(AccountBalance.objects.select_related('account', 'period', 'branch'), self.request)
        period_id    = self.request.query_params.get('period_id')
        branch_id    = self.request.query_params.get('branch_id')
        account_type = self.request.query_params.get('account_type')
        if period_id:
            qs = qs.filter(period_id=period_id)
        if branch_id:
            qs = qs.filter(branch_id=branch_id)
        if account_type:
            qs = qs.filter(account__account_type=account_type)
        return qs


@api_view(['GET'])
@permission_classes([IsAuthenticated, FINANCE])
def trial_balance(request):
    """
    Trial balance for a period.
    Returns grouped totals by account_type.
    """
    period = _period_from_params(request)
    if not period:
        return Response({'detail': 'Period not found.'}, status=404)

    branch_id = request.query_params.get('branch_id')
    qs = _fin(AccountBalance.objects.filter(period=period).select_related('account', 'branch'), request)
    if branch_id:
        qs = qs.filter(branch_id=branch_id)

    rows = qs.values(
        'account__code', 'account__name_ar', 'account__account_type',
    ).annotate(
        total_debit     = Sum('total_debit'),
        total_credit    = Sum('total_credit'),
        closing_balance = Sum('closing_balance'),
    ).order_by('account__code')

    totals_debit  = sum(r['total_debit']     or 0 for r in rows)
    totals_credit = sum(r['total_credit']    or 0 for r in rows)

    return Response({
        'period':       period.label,
        'lines':        list(rows),
        'total_debit':  totals_debit,
        'total_credit': totals_credit,
        'is_balanced':  abs(totals_debit - totals_credit) < Decimal('0.01'),
    })


# ══════════════════════════════════════════════════════════════════════════════
# TREASURY / CASH FLOW
# ══════════════════════════════════════════════════════════════════════════════

class TreasuryMovementListView(generics.ListAPIView):
    permission_classes = [IsAuthenticated, FINANCE]
    serializer_class   = TreasuryMovementSerializer
    filter_backends    = [WildcardSearchFilter, filters.OrderingFilter]
    search_fields      = ['softech_number', 'party_name', 'party_code', 'reference']
    ordering_fields    = ['movement_date', 'amount']
    ordering           = ['-movement_date']

    def get_queryset(self):
        qs = _fin(TreasuryMovement.objects.select_related('branch', 'period'), self.request)
        period_id      = self.request.query_params.get('period_id')
        direction      = self.request.query_params.get('direction')
        payment_method = self.request.query_params.get('payment_method')
        branch_id      = self.request.query_params.get('branch_id')
        if period_id:
            qs = qs.filter(period_id=period_id)
        if direction:
            qs = qs.filter(direction=direction)
        if payment_method:
            qs = qs.filter(payment_method=payment_method)
        if branch_id:
            qs = qs.filter(branch_id=branch_id)
        return qs


@api_view(['GET'])
@permission_classes([IsAuthenticated, FINANCE])
def cash_flow_summary(request):
    """
    Direct cash flow summary for a period.
    Returns inflow, outflow, net by payment method.
    """
    period = _period_from_params(request)
    if not period:
        return Response({'detail': 'Period not found.'}, status=404)

    if _company(request):
        snap = FinancialSnapshot.objects.filter(period=period, branch__isnull=True).first()
    else:
        snap = _fin(FinancialSnapshot.objects.filter(period=period), request).first()

    by_method = list(
        _fin(TreasuryMovement.objects.filter(period=period), request)
        .values('direction', 'payment_method')
        .annotate(total=Sum('amount'))
        .order_by('payment_method', 'direction')
    )

    return Response({
        'period':        period.label,
        'cash_inflow':   snap.cash_inflow   if snap else 0,
        'cash_outflow':  snap.cash_outflow  if snap else 0,
        'net_cash_flow': snap.net_cash_flow if snap else 0,
        'by_method':     by_method,
    })


# ══════════════════════════════════════════════════════════════════════════════
# EXPENSES
# ══════════════════════════════════════════════════════════════════════════════

class ExpenseRecordListView(StableOrderingMixin, generics.ListAPIView):
    permission_classes = [IsAuthenticated, FINANCE]
    serializer_class   = ExpenseRecordSerializer
    filter_backends    = [WildcardSearchFilter, filters.OrderingFilter]
    search_fields      = ['softech_ref', 'description', 'vendor', 'reference']
    ordering_fields    = ['expense_date', 'category', 'sub_category', 'description', 'cost_center', 'branch__name', 'amount']
    ordering           = ['-expense_date']

    def get_queryset(self):
        qs = _fin(ExpenseRecord.objects.select_related('branch', 'period'), self.request)
        p  = self.request.query_params

        period_id    = p.get('period_id')
        year         = p.get('year')
        month        = p.get('month')
        date_from    = p.get('date_from')   # YYYY-MM-DD free-range start
        date_to      = p.get('date_to')     # YYYY-MM-DD free-range end

        # Period filtering — prefer free date range when supplied
        if date_from:
            qs = qs.filter(expense_date__gte=date_from)
        if date_to:
            qs = qs.filter(expense_date__lte=date_to)
        if not (date_from or date_to):
            # Fall back to period/year+month
            if period_id:
                qs = qs.filter(period_id=period_id)
            elif year and month:
                qs = qs.filter(
                    period__year=int(year),
                    period__month=int(month),
                )
            elif year:
                qs = qs.filter(period__year=int(year))

        return _expense_filters(qs, p)   # category / sub_category / branch: one or several


@api_view(['GET'])
@permission_classes([IsAuthenticated, FINANCE])
def expense_breakdown(request):
    """
    Expense breakdown by category for a period.
    """
    period = _period_from_params(request)
    if not period:
        return Response({'detail': 'Period not found.'}, status=404)

    p         = request.query_params
    date_from = p.get('date_from')
    date_to   = p.get('date_to')

    # Build the base queryset — use free date range when supplied
    if date_from or date_to:
        qs = ExpenseRecord.objects.all()
        if date_from:
            qs = qs.filter(expense_date__gte=date_from)
        if date_to:
            qs = qs.filter(expense_date__lte=date_to)
        period_label = f"{date_from or '?'} — {date_to or '?'}"
    else:
        qs = ExpenseRecord.objects.filter(period=period)
        period_label = period.label

    qs = _expense_filters(_fin(qs, request), p, sub_category=False)

    by_category = list(
        qs.values('category')
          .annotate(total=Sum('amount'), count=Count('id'))
          .order_by('-total')
    )
    total = sum(r['total'] or 0 for r in by_category)

    by_sub_category = list(
        qs.exclude(sub_category='')
          .values('sub_category', 'category')
          .annotate(total=Sum('amount'), count=Count('id'))
          .order_by('-total')[:50]
    )

    return Response({
        'period':           period_label,
        'total':            total,
        'by_category':      by_category,
        'by_sub_category':  by_sub_category,
    })


@api_view(['GET'])
@permission_classes([IsAuthenticated, FINANCE])
def expense_subcategories(request):
    """
    Return distinct sub_category values with totals.
    Accepts the same period / date-range / category / branch_id params as the list view.
    Used to populate the subcategory filter dropdown.
    """
    p         = request.query_params
    date_from = p.get('date_from')
    date_to   = p.get('date_to')
    year      = p.get('year')
    month     = p.get('month')
    period_id = p.get('period_id')

    if date_from or date_to:
        qs = ExpenseRecord.objects.all()
        if date_from:
            qs = qs.filter(expense_date__gte=date_from)
        if date_to:
            qs = qs.filter(expense_date__lte=date_to)
    else:
        period = _period_from_params(request)
        if period:
            qs = ExpenseRecord.objects.filter(period=period)
        elif year and month:
            qs = ExpenseRecord.objects.filter(
                period__year=int(year), period__month=int(month)
            )
        elif year:
            qs = ExpenseRecord.objects.filter(period__year=int(year))
        else:
            qs = ExpenseRecord.objects.all()

    qs = _expense_filters(_fin(qs, request), p, sub_category=False)

    result = list(
        qs.exclude(sub_category='')
          .values('sub_category', 'category')
          .annotate(total=Sum('amount'), count=Count('id'))
          .order_by('-total')
    )
    return Response(result)


# ══════════════════════════════════════════════════════════════════════════════
# SCHEMA DISCOVERY
# ══════════════════════════════════════════════════════════════════════════════

class FinanceSchemaTableListView(generics.ListAPIView):
    permission_classes = [IsAuthenticated, FINANCE]
    serializer_class   = FinanceSchemaTableListSerializer
    filter_backends    = [WildcardSearchFilter, filters.OrderingFilter]
    search_fields      = ['table_name', 'inferred_purpose', 'category']
    ordering_fields    = ['table_name', 'row_count', 'category']
    ordering           = ['category', 'table_name']

    def get_queryset(self):
        qs = FinanceSchemaTable.objects.all()
        confirmed = self.request.query_params.get('is_confirmed')
        enabled   = self.request.query_params.get('sync_enabled')
        qs = filter_in(qs, 'category', multi_values(self.request.query_params, 'category'))  # one or several
        if confirmed is not None:
            qs = qs.filter(is_confirmed=confirmed.lower() == 'true')
        if enabled is not None:
            qs = qs.filter(sync_enabled=enabled.lower() == 'true')
        return qs


class FinanceSchemaTableDetailView(generics.RetrieveUpdateAPIView):
    permission_classes = [IsAuthenticated, FINANCE]
    serializer_class   = FinanceSchemaTableSerializer
    queryset           = FinanceSchemaTable.objects.all()

    def update(self, request, *args, **kwargs):
        if not _is_admin_or_pharmacist(request.user):
            return Response({'detail': 'Not authorized.'}, status=403)
        return super().update(request, *args, **kwargs)


# ══════════════════════════════════════════════════════════════════════════════
# SYNC TRIGGERS
# ══════════════════════════════════════════════════════════════════════════════

@api_view(['POST'])
@permission_classes([IsAuthenticated, FINANCE])
def trigger_discover(request):
    """
    Phase 0 — trigger schema discovery in a background thread.
    Requires finance edit (Z-2).
    """
    denied = deny_unless(request, 'finance', 'edit')
    if denied:
        return denied

    from apps.finance.management.commands.discover_finance_schema import Command

    def _run():
        cmd = Command()
        cmd.stdout = type('S', (), {'write': lambda s, x, **k: None, 'flush': lambda s: None})()
        cmd.stderr = cmd.stdout
        cmd.style  = type('S', (), {
            'HTTP_INFO': str, 'WARNING': str, 'SUCCESS': str, 'ERROR': str
        })()
        try:
            cmd.handle(table=None, min_score=3, dry_run=False)
        except Exception:
            pass

    start_thread(_run)

    return Response({'detail': 'Schema discovery started in background.'}, status=202)


@api_view(['POST'])
@permission_classes([IsAuthenticated, FINANCE])
def trigger_sync(request):
    """
    Phase 9 — trigger financial sync for a period.
    Body (optional): { "year": 2024, "month": 3 } or { "months": 6 }
    Requires finance edit (Z-2).
    """
    denied = deny_unless(request, 'finance', 'edit')
    if denied:
        return denied

    import datetime
    from apps.finance.engine.sync_engine import FinanceSyncEngine
    from django.utils import timezone

    body  = request.data or {}
    today = datetime.date.today()

    months_back = int(body.get('months', 0))
    if months_back > 0:
        pairs = []
        cur = today
        for _ in range(months_back):
            pairs.append((cur.year, cur.month))
            if cur.month == 1:
                cur = cur.replace(year=cur.year - 1, month=12)
            else:
                cur = cur.replace(month=cur.month - 1)
        pairs.reverse()
    else:
        year  = int(body.get('year',  today.year))
        month = int(body.get('month', today.month))
        pairs = [(year, month)]

    sync_run = FinanceSyncRun.objects.create(
        sync_type='incremental',
        status='running',
        started_at=timezone.now(),
        triggered_by=str(request.user),
    )

    def _run():
        for yr, mo in pairs:
            try:
                FinanceSyncEngine(year=yr, month=mo, sync_run=sync_run).run()
            except Exception:
                pass

    start_thread(_run)

    return Response({
        'detail':    f'Sync started for {len(pairs)} period(s).',
        'sync_run':  sync_run.pk,
        'periods':   [f'{yr}-{mo:02d}' for yr, mo in pairs],
    }, status=202)


# ══════════════════════════════════════════════════════════════════════════════
# SYNC RUN HISTORY
# ══════════════════════════════════════════════════════════════════════════════

class FinanceSyncRunListView(generics.ListAPIView):
    permission_classes = [IsAuthenticated, FINANCE]
    serializer_class   = FinanceSyncRunSerializer
    filter_backends    = [filters.OrderingFilter]
    ordering           = ['-started_at']

    def get_queryset(self):
        return FinanceSyncRun.objects.order_by('-started_at')

    def filter_queryset(self, queryset):
        # Slice AFTER ordering — a sliced queryset can't be re-ordered (TypeError).
        return super().filter_queryset(queryset)[:50]
