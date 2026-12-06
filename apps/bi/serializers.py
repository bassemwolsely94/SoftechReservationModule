"""Owner BI API serializers — validation of what the accountant may write (the backend owns the rules).

Money arrives as strings and is parsed with Decimal (DecimalField, 18 digits, 2 places); nothing is float."""
import re
from datetime import date
from decimal import Decimal, InvalidOperation

from rest_framework import serializers

from .models import BiLine, BranchHistory, TopUp

YEAR_MIN, YEAR_MAX = 2000, 2100
CODE_RE = re.compile(r'^[a-z][a-z0-9_]{1,39}$')
MONEY = {'max_digits': 18, 'decimal_places': 2}


def year_field(**kw):
    return serializers.IntegerField(min_value=YEAR_MIN, max_value=YEAR_MAX, **kw)


# ── lines ───────────────────────────────────────────────────────────────────────────────────────────

class BiLineSerializer(serializers.ModelSerializer):
    """New lines are balance-sheet lines only: an income-statement line, a total or a driver changes how
    the totals / drivers are computed (actuals.with_totals), which is code, not data. Existing lines may be
    relabelled / reordered; the code is immutable once any figure, top-up, actual or note uses it."""
    in_use = serializers.SerializerMethodField()

    class Meta:
        model = BiLine
        fields = ['id', 'code', 'kind', 'label_ar', 'label_en', 'order', 'is_total', 'bs_side', 'in_use']
        read_only_fields = ['id', 'in_use']
        extra_kwargs = {'label_en': {'required': False, 'allow_blank': True},
                        'order': {'required': False}, 'is_total': {'required': False},
                        'bs_side': {'required': False}}

    def get_in_use(self, obj):
        used = self.context.get('used_line_ids')
        if used is not None:
            return obj.pk in used
        return line_in_use(obj)

    def validate_code(self, v):
        v = (v or '').strip()
        if not CODE_RE.match(v):
            raise serializers.ValidationError('الكود: حروف إنجليزية صغيرة وأرقام و _ (2–40)')
        if self.instance is not None and v != self.instance.code:
            # income-statement lines, totals and drivers are referenced by code in the calculations
            # (actuals.with_totals, recon SALES, build_month drivers): renaming one would blank the grid
            if self.instance.kind != 'bs':
                raise serializers.ValidationError('لا يمكن تغيير كود بنود قائمة الدخل والمحركات — '
                                                  'the code of income-statement and driver lines cannot change')
            if line_in_use(self.instance):
                raise serializers.ValidationError('لا يمكن تغيير كود بند مستخدم في أرقام')
        return v

    def validate(self, attrs):
        inst = self.instance
        if inst is None:
            if attrs.get('kind') != 'bs':
                raise serializers.ValidationError({'kind': 'يمكن إضافة بنود الميزانية فقط — '
                                                           'بنود قائمة الدخل والمحركات تُحسب في النظام'})
            if attrs.get('is_total'):
                raise serializers.ValidationError({'is_total': 'لا يمكن إضافة بند إجمالي'})
            if attrs.get('bs_side') not in ('asset', 'liability', 'equity'):
                raise serializers.ValidationError({'bs_side': 'اختر الجانب: أصول / التزامات / حقوق ملكية'})
            if not attrs.get('label_en'):
                attrs['label_en'] = attrs['code']
            if attrs.get('order') is None:
                last = BiLine.objects.order_by('-order').values_list('order', flat=True).first() or 0
                attrs['order'] = last + 10
        else:
            for f in ('kind', 'is_total'):
                if f in attrs and attrs[f] != getattr(inst, f):
                    raise serializers.ValidationError({f: 'لا يمكن تغيير نوع البند'})
            if 'bs_side' in attrs and attrs['bs_side'] != inst.bs_side:
                if inst.kind != 'bs' or attrs['bs_side'] not in ('asset', 'liability', 'equity'):
                    raise serializers.ValidationError({'bs_side': 'جانب غير صالح'})
        if 'order' in attrs and BiLine.objects.filter(order=attrs['order']).exclude(
                pk=getattr(inst, 'pk', None)).exists():
            raise serializers.ValidationError({'order': 'الترتيب مستخدم لبند آخر'})
        return attrs


def line_in_use(line) -> bool:
    return (line.official_figures.exists() or line.top_ups.exists() or line.actuals.exists()
            or line.recon_notes.exists())


def used_line_ids() -> set:
    from .models import ActualMonth, OfficialFigure, ReconNote
    ids = set(OfficialFigure.objects.values_list('line_id', flat=True).distinct())
    ids |= set(TopUp.objects.values_list('line_id', flat=True).distinct())
    ids |= set(ActualMonth.objects.values_list('line_id', flat=True).distinct())
    ids |= set(ReconNote.objects.values_list('line_id', flat=True).distinct())
    return ids


# ── top-ups ─────────────────────────────────────────────────────────────────────────────────────────

class TopUpSerializer(serializers.ModelSerializer):
    """`line` is sent and returned as its CODE: a component income-statement line only (never a total)."""
    line = serializers.SlugRelatedField(slug_field='code', queryset=BiLine.objects.all())
    line_label = serializers.CharField(source='line.label_ar', read_only=True)
    year = year_field()
    month = serializers.IntegerField(min_value=1, max_value=12, allow_null=True, required=False)
    amount = serializers.DecimalField(**MONEY)
    fixed_split = serializers.JSONField(required=False)
    entered_by = serializers.SerializerMethodField()

    class Meta:
        model = TopUp
        fields = ['id', 'year', 'month', 'line', 'line_label', 'amount', 'rule', 'fixed_split', 'note',
                  'entered_by']
        read_only_fields = ['id', 'line_label', 'entered_by']
        extra_kwargs = {'note': {'required': False, 'allow_blank': True}}

    def get_entered_by(self, obj):
        return obj.entered_by.full_name if obj.entered_by_id else ''

    def validate_line(self, line):
        if line.kind != 'is' or line.is_total:
            raise serializers.ValidationError('اختر بنداً من قائمة الدخل (ليس إجمالياً)')
        return line

    def validate_fixed_split(self, v):
        if v in (None, '', {}):
            return {}
        if not isinstance(v, dict):
            raise serializers.ValidationError('التوزيع الثابت: فرع → مبلغ')
        from apps.branches.models import Branch
        out = {}
        for k, amount in v.items():
            if amount is None or str(amount).strip() == '':
                continue
            try:
                bid = int(k)
                d = Decimal(str(amount).strip())
            except (TypeError, ValueError, InvalidOperation):
                raise serializers.ValidationError('التوزيع الثابت: فرع → مبلغ')
            if not d.is_finite():
                raise serializers.ValidationError('مبلغ غير صالح')
            out[str(bid)] = str(d.quantize(Decimal('0.01')))
        known = set(Branch.objects.filter(pk__in=[int(k) for k in out]).values_list('pk', flat=True))
        if len(known) != len(out):
            raise serializers.ValidationError('فرع غير معروف في التوزيع الثابت')
        return out

    def validate(self, attrs):
        rule = attrs.get('rule', getattr(self.instance, 'rule', None))
        split = attrs.get('fixed_split', getattr(self.instance, 'fixed_split', None) or {})
        amount = attrs.get('amount', getattr(self.instance, 'amount', None))
        if rule == 'fixed':
            if (self.instance is not None and self.instance.rule == 'fixed' and 'amount' in attrs
                    and 'fixed_split' not in attrs
                    and Decimal(attrs['amount']).quantize(Decimal('0.01')) != Decimal(self.instance.amount)):
                # no automatic rescaling of money: the accountant re-enters the split with the new amount
                raise serializers.ValidationError({'amount': 'التوزيع الثابت: غيّر توزيع الفروع مع المبلغ — '
                                                             'fixed split: change the split together with the amount'})
            if not split:
                raise serializers.ValidationError({'fixed_split': 'أدخل مبلغ كل فرع للتوزيع الثابت'})
            total = sum((Decimal(v) for v in split.values()), Decimal('0.00'))
            if amount is not None and total != Decimal(amount).quantize(Decimal('0.01')):
                raise serializers.ValidationError({'fixed_split': f'مجموع التوزيع {total} لا يساوي المبلغ {amount}'})
        elif rule is not None:
            attrs['fixed_split'] = {}
        return attrs


def topup_snapshot(t: TopUp) -> dict:
    """The audit before/after of a top-up (strings, JSON-safe)."""
    return {'year': t.year, 'month': t.month, 'line': t.line.code, 'amount': str(Decimal(t.amount).quantize(
        Decimal('0.01'))), 'rule': t.rule, 'fixed_split': t.fixed_split or {}, 'note': t.note}


# ── branch history ─────────────────────────────────────────────────────────────────────────────────

class BranchHistorySerializer(serializers.ModelSerializer):
    branch_name = serializers.SerializerMethodField()
    branch_code = serializers.CharField(source='branch.softech_branch_id', read_only=True)

    class Meta:
        model = BranchHistory
        fields = ['id', 'branch', 'branch_name', 'branch_code', 'opened', 'closed', 'source']
        read_only_fields = ['id', 'branch', 'branch_name', 'branch_code', 'source']

    def get_branch_name(self, obj):
        return obj.branch.name_ar or obj.branch.name

    @staticmethod
    def _first(v, field):
        if v is not None and v.day != 1:
            raise serializers.ValidationError({field: 'التاريخ يجب أن يكون أول الشهر'})

    def validate(self, attrs):
        opened = attrs.get('opened', self.instance.opened if self.instance else None)
        closed = attrs.get('closed', self.instance.closed if self.instance else None)
        if 'opened' in attrs and attrs['opened'] is None:
            raise serializers.ValidationError({'opened': 'شهر الافتتاح مطلوب'})
        self._first(attrs.get('opened'), 'opened')
        self._first(attrs.get('closed'), 'closed')
        if opened and closed and closed < opened:
            raise serializers.ValidationError({'closed': 'الإغلاق قبل الافتتاح'})
        return attrs


def history_snapshot(h: BranchHistory) -> dict:
    return {'opened': h.opened.isoformat() if h.opened else None,
            'closed': h.closed.isoformat() if h.closed else None, 'source': h.source}


def affected_months(old: tuple, new: tuple, today: date) -> list[tuple[int, int]]:
    """Months whose live status differs between two (opened, closed) spans, up to this month."""
    days = [d for d in (*old, *new) if d is not None]
    if not days:
        return []
    y, m = min(days).year, min(days).month
    out = []

    def live(span, day):
        o, c = span
        return o is not None and o <= day and (c is None or c >= day)

    while (y, m) <= (today.year, today.month):
        day = date(y, m, 1)
        if live(old, day) != live(new, day):
            out.append((y, m))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


# ── S2: facilities, ratios (debt & cash) ───────────────────────────────────────────────────────────

class FacilityInputSerializer(serializers.Serializer):
    """The body of POST / PATCH facilities/: exactly debt.FACILITY_FIELDS, nothing else (an unknown key is a
    400, not silently ignored). Values stay raw (strings / numbers); the model's full_clean in
    debt.save_facility owns every rule and type check. A blank value of a nullable column becomes None."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from .debt import FACILITY_FIELDS
        from .models import Facility
        self._nullable = {f.name for f in Facility._meta.get_fields()
                          if f.name in FACILITY_FIELDS and getattr(f, 'null', False)}
        for name in FACILITY_FIELDS:
            self.fields[name] = serializers.CharField(required=False, allow_null=True, allow_blank=True)

    def to_internal_value(self, data):
        if not hasattr(data, 'keys'):
            raise serializers.ValidationError({'non_field_errors': ['الجسم يجب أن يكون كائناً']})
        unknown = sorted(set(data.keys()) - set(self.fields))
        if unknown:
            raise serializers.ValidationError({k: ['حقل غير معروف — unknown field'] for k in unknown})
        out = super().to_internal_value(data)
        return {k: (None if v in ('', None) and k in self._nullable else v) for k, v in out.items()}


def jsonable(x):
    """Decimals as strings, dates as ISO, a ratios.Ratio as {value, reason}; recursive. Money never floats."""
    from datetime import date as _date
    from decimal import Decimal as _D

    from .ratios import Ratio
    if isinstance(x, Ratio):
        return {'value': None if x.value is None else str(x.value), 'reason': x.reason}
    if isinstance(x, _D):
        return str(x)
    if isinstance(x, _date):
        return x.isoformat()
    if isinstance(x, dict):
        return {k: jsonable(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [jsonable(v) for v in x]
    return x


def facility_json(f, latest=None) -> dict:
    from .debt import FACILITY_FIELDS
    row = {'id': f.id}
    for name in FACILITY_FIELDS:
        row[name] = jsonable(getattr(f, name))
    row['kind_label'] = f.get_kind_display()
    row['updated_at'] = f.updated_at
    row['latest_month'] = None if latest is None else f'{latest.year}-{latest.month:02d}'
    row['latest_drawn_balance'] = None if latest is None else str(latest.drawn_balance)
    return row


def facility_month_json(m) -> dict:
    return {'id': m.id, 'year': m.year, 'month': m.month, 'drawn_balance': str(m.drawn_balance),
            'interest': str(m.interest), 'principal_paid': str(m.principal_paid), 'fees': str(m.fees),
            'source': m.source, 'note': m.note}


def facility_rate_json(r) -> dict:
    return {'id': r.id, 'effective_from': r.effective_from.isoformat(), 'reference_rate': str(r.reference_rate),
            'note': r.note}


def instalment_json(i) -> dict:
    return {'n': i.n, 'date': i.date.isoformat(), 'phase': i.phase, 'opening': str(i.opening),
            'principal': str(i.principal), 'interest': jsonable(i.interest), 'payment': jsonable(i.payment),
            'closing': str(i.closing), 'rate_pct': jsonable(i.rate_pct)}


def ratio_months_json(months) -> list:
    """ratios.year_rows()['months'] as JSON: Ratios as {value, reason}, Decimals as strings, and each breach
    with `value` = the exact quotient to 4 dp (what the covenant was compared on), not the 2 dp display."""
    out = []
    for m in months:
        row = jsonable({k: v for k, v in m.items() if k != 'breaches'})
        row['breaches'] = [{'facility': b['facility'], 'ratio': b['ratio'], 'value': str(b['value_exact']),
                            'limit': str(b['limit'])} for b in m['breaches']]
        out.append(row)
    return out
