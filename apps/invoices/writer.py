"""
apps/invoices/writer.py

Transactional writeback of a confirmed supplier invoice into SOFTECH as a FINAL
purchase document — stktransm + stktrans, doccode 10 (purchase) / 120 (return to
supplier). Modeled byte-for-byte on the proven apps/pos_orders/writer.py:
inline-literal INSERTs (parameterized INSERTs silently don't land on this ASE),
one statement per cursor, native serial allocation (read counter +1; the insert
trigger bumps it), verify-readback, idempotency tag in vf2, real BEGIN/COMMIT/ROLLBACK.

Behaviour & field mapping fully reverse-engineered in:
    docs/architecture/SOFTECH_SUPPLIER_INVOICE_WRITEBACK.md

⚠️ SAFETY — GATED, NO PROD WRITE BY DEFAULT ⚠️
Every entry point is guarded by settings.INVOICE_WRITER_ENABLED (default False). With
the gate OFF, push_final() only PREPARES + returns the dry-run plan (the exact SQL it
WOULD run) — nothing is sent to SOFTECH. Unlike the POS pending writer, the purchase
writer targets the FINAL tables, whose (vendor-protected) insert triggers do stock
receive + weighted-avg-cost recompute + supplier-balance — so the live path MUST be
validated on SOFTECH_TEST_HOST first. Use probe_invoice() (real inserts, always
ROLLBACK) to rehearse with zero residue and observe the counter/trigger behaviour.
"""
import logging
import re
import uuid
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings
from config.writers import writer_allowed
from django.utils import timezone

from . import pricing
from .models import SupplierInvoice

logger = logging.getLogger('elrezeiky.invoices')


class WriterDisabled(RuntimeError):
    """Raised if a real SOFTECH write is attempted while the gate is off."""


def writer_enabled():
    return writer_allowed('INVOICE_WRITER_ENABLED')


def _write_charset():
    return getattr(settings, 'INVOICE_WRITE_CHARSET', 'cp1256') or None


def _default_usercode(invoice):
    return (getattr(settings, 'INVOICE_DEFAULT_USERCODE', '') or '1')


def softech_token(invoice):
    """Idempotency marker written into the header's stktransm.vf2 (varchar(15), checked live
    2026-12-14) — 'INV<pk>'. Native purchase/return saves never write vf2 (captured native DML,
    docs/architecture/SOFTECH_PURCHASE_SAVE_DML.md; the same holds for 125s, doc 42 §10), so the
    tag can only be ours. '' for an unsaved stand-in (no pk → no tag, no tag guard)."""
    pk = getattr(invoice, 'pk', None)
    if not isinstance(pk, int) or pk <= 0:
        return ''
    tok = f'INV{pk}'
    return tok if len(tok) <= 15 else ''


def lookup_tag(conn, invoice) -> list:
    """READ-ONLY: docnumbers of the SOFTECH documents carrying this invoice's INV<pk> tag, scoped to
    (branchcode, doccode) — docnumbers are per-(branch, doctype) sequences. [] when there is no tag.
    Run on the writer's own connection (default isolation: committed rows only, never a dirty read)."""
    tok = softech_token(invoice)
    if not tok:
        return []
    cur = conn.cursor()
    try:
        cur.execute("SELECT docnumber FROM stktransm WHERE branchcode = ? AND doccode = ? AND vf2 = ?",
                    [invoice.softech_branchcode, invoice.softech_doccode, tok])
        rows = cur.fetchall()
    finally:
        cur.close()
    if not isinstance(rows, (list, tuple)):
        rows = []
    out = []
    for r in rows:
        try:
            out.append(int(r[0]))
        except (TypeError, ValueError, IndexError):
            continue
    return sorted(set(out))


def _attempt_tagged(invoice) -> bool:
    """Whether this invoice's last write attempt carried the INV<pk> tag (stamped in erp_readback
    just before the batch is sent). An attempt from before D-07 has no stamp: SOFTECH may hold its
    document WITHOUT a tag, so only the old supplier-number check can find it."""
    rb = getattr(invoice, 'erp_readback', None)
    if not isinstance(rb, dict):
        return False
    att = rb.get('attempt')
    return isinstance(att, dict) and bool(softech_token(invoice)) and att.get('tag') == softech_token(invoice)


def _legacy_unknown(invoice) -> bool:
    """A previous push ended with outcome unknown AND was sent before the tag existed."""
    return (str(getattr(invoice, 'erp_error', '') or '').startswith(TIMEOUT_UNKNOWN)
            and not _attempt_tagged(invoice))


_UNREACHABLE_HINTS = ('connection timed out', 'connection refused', 'jz006', 'jz0',
                      'ioexception', 'connectexception', 'no route to host',
                      'network is unreachable', 'unknownhost', 'socket')


def _is_unreachable(exc):
    # N4: a gate/read-only refusal is never "unreachable" (a queued invoice is retried later).
    from config.sybase import SoftechAccessDenied, SoftechReadOnlyError
    if isinstance(exc, (SoftechAccessDenied, SoftechReadOnlyError)):
        return False
    msg = str(exc).lower()
    return any(h in msg for h in _UNREACHABLE_HINTS)


# ── 1. COMPUTE — line + header money fields (pure, via pricing.py) ──────────────
def compute(invoice: SupplierInvoice):
    """Return (computed_lines, header) where computed_lines aligns 1:1 with
    invoice.lines.all() (only lines with a matched item + qty>0 are written)."""
    from . import grid as grid_mod
    computed = []
    lines = []
    all_lines = list(invoice.lines.select_related('item').all())
    # PharmaOverseas-style vendors fold the distributor margin into the posted cost;
    # RAMCO-style keep it display-only. Decided once per invoice (flag or auto-detect).
    fold = grid_mod.invoice_folds_margin(invoice, all_lines)
    for line in all_lines:
        if not line.item_id or float(line.quantity or 0) <= 0:
            continue
        # Corrected engine (pre-tax discount base) + FOC: a bonus line expands to a
        # paid entry and a free entry (qty=bonus, cost 0) — written as two stktrans lines.
        for entry in grid_mod.computed_entries(line, fold_margin=fold):
            entry['_line'] = line
            computed.append(entry)
            lines.append(entry)
    header = pricing.compute_header(lines)
    return computed, header


def _parse_expiry(s):
    """InvoiceLine.expiry_date → a date or None.

    Prefers a normalized 'YYYY-MM-DD' (what ocr.normalize_expiry emits), but also
    accepts the RAW printed forms ('08.2027', '08/2027', 'Aug 2027', '31/08/2027')
    that the legacy pipe OCR path stores un-normalized. Used by BOTH the writer
    (batch expiry it sends to SOFTECH) and validations (the expiry_required check),
    so they must agree — otherwise a captured expiry is falsely reported missing
    here AND silently written as NULL to SOFTECH."""
    if not s:
        return None
    if isinstance(s, date):
        return s
    for fmt in ('%Y-%m-%d', '%Y/%m/%d'):
        try:
            return datetime.strptime(str(s)[:10], fmt).date()
        except (ValueError, TypeError):
            continue
    # Fallback: delegate to the same normalizer the structured OCR uses.
    from .ocr import normalize_expiry
    iso = normalize_expiry(str(s))
    if iso:
        try:
            return datetime.strptime(iso[:10], '%Y-%m-%d').date()
        except (ValueError, TypeError):
            pass
    return None


def _docnumber2(invoice):
    """Supplier's printed invoice no → stktransm.docnumber2 (decimal). Digits only;
    0 when the supplier number is non-numeric (kept verbatim in our PG record)."""
    raw = ''.join(ch for ch in str(invoice.invoice_number or '') if ch.isdigit())
    return int(raw) if raw else 0


def _our_invoice_signature(invoice):
    """(total, {softech_id,…}, item_count, invoice_date) for duplicate matching.
    total = the real posted grand total (tax + folded margin), else the OCR-declared."""
    from . import grid as grid_mod
    lines = list(invoice.lines.select_related('item').all())
    codes = {str(l.item.softech_id).strip() for l in lines
             if l.item_id and getattr(l.item, 'softech_id', None)}
    count = len([l for l in lines if l.item_id and float(l.quantity or 0) > 0])
    total = 0.0
    try:
        fold = grid_mod.invoice_folds_margin(invoice, lines)
        total = float(grid_mod.tax_summary(lines, fold_margin=fold).get('total_final') or 0)
    except Exception:
        pass
    total = total or float(invoice.declared_total or 0)
    return total, codes, count, _parse_expiry(invoice.invoice_date) if isinstance(invoice.invoice_date, str) else invoice.invoice_date


def _score_candidate(cand, our_total, our_codes, our_count, our_date, our_dn2):
    """Score a SOFTECH stktransm header (+ its itemcodes) as a possible prior entry of
    this invoice, 0..1, combining every available factor. Returns (score, factors)."""
    import datetime as _dt
    factors, score = [], 0.0
    # supplier invoice number (strongest single signal)
    cdn2 = str(cand.get('docnumber2') or '').strip()
    cdn2_digits = ''.join(ch for ch in cdn2 if ch.isdigit())
    our_digits = ''.join(ch for ch in str(our_dn2 or '') if ch.isdigit())
    if our_digits and cdn2_digits:
        if cdn2_digits == our_digits:
            score += 0.40; factors.append('رقم الفاتورة مطابق تماماً')
        elif our_digits in cdn2_digits or cdn2_digits in our_digits:
            score += 0.22; factors.append('رقم الفاتورة شبه مطابق')
    # total value
    cval = float(cand.get('docvalue') or 0)
    if our_total and cval:
        diff = abs(cval - our_total) / our_total
        if diff <= 0.005:
            score += 0.26; factors.append(f'الإجمالي مطابق ({cval:.2f})')
        elif diff <= 0.02:
            score += 0.18; factors.append(f'الإجمالي قريب جداً ({cval:.2f})')
        elif diff <= 0.05:
            score += 0.08; factors.append(f'الإجمالي قريب ({cval:.2f})')
    # item overlap + count (fetched into cand by the caller)
    cand_codes = cand.get('_item_codes')
    if cand_codes is not None and our_codes:
        overlap = len(our_codes & set(cand_codes)) / max(1, len(our_codes))
        if overlap >= 0.9:
            score += 0.22; factors.append(f'الأصناف مطابقة ({int(overlap*100)}%)')
        elif overlap >= 0.6:
            score += 0.13; factors.append(f'معظم الأصناف مطابقة ({int(overlap*100)}%)')
        elif overlap >= 0.3:
            score += 0.05; factors.append(f'بعض الأصناف مطابقة ({int(overlap*100)}%)')
        if our_count and len(cand_codes) and abs(len(cand_codes) - our_count) <= 1:
            score += 0.06; factors.append('عدد الأصناف متقارب')
    # date proximity (invoice date vs doc date; and the SOFTECH save date nearby)
    def _d(v):
        if isinstance(v, str):
            try: return _dt.date.fromisoformat(v[:10])
            except ValueError: return None
        return v.date() if isinstance(v, _dt.datetime) else v
    cdate = _d(cand.get('docdate'))
    if our_date and cdate:
        days = abs((cdate - our_date).days)
        if days == 0:
            score += 0.08; factors.append('نفس تاريخ الفاتورة')
        elif days <= 3:
            score += 0.05; factors.append(f'تاريخ قريب ({days} يوم)')
        elif days <= 10:
            score += 0.02
    return min(1.0, round(score, 3)), factors


def find_posted_document(invoice):
    """READ-ONLY: the SOFTECH docnumber this invoice was already posted as, or None.
    First our INV<pk> tag (vf2, D-07); the checks below only for an attempt sent before the tag existed.
    Purchase: supplier + doccode 10 + printed number (the native dup guard). Return: a
    return of the same original by the same supplier dated on/after this invoice's last
    change. Raises when SOFTECH can't be reached (the caller must not guess)."""
    from config.sybase import get_branch_connection
    host = branch_host(invoice)
    if not host:
        raise ValueError('No branch db_host and no SYBASE_HOST fallback configured.')
    conn = get_branch_connection(host, invoice.branch.db_port or 5000, invoice.branch.db_name or 'SOFTECHDB9',
                                 charset=_write_charset())
    try:
        # D-07: our own INV<pk> tag first — exact, whatever the supplier number looks like.
        tagged = lookup_tag(conn, invoice)
        if tagged:
            return tagged[-1]
        if _attempt_tagged(invoice):
            return None          # the last attempt was tagged and the tag is not there → nothing landed
        supp = invoice.vendor.softech_personcode
        if invoice.doc_kind == 'return':
            row = _q1(conn, "SELECT max(docnumber) FROM stktransm WHERE branchcode=? AND doccode='120' "
                            "AND patientpayment=? AND cust_branch_code=? AND docdate >= ?",
                      [invoice.softech_branchcode, Decimal(int(invoice.return_of_docnumber or 0)), supp,
                       invoice.updated_at.date().isoformat()])
        else:
            dn2 = _docnumber2(invoice)
            if not dn2:
                return None
            row = _q1(conn, "SELECT docnumber FROM stktransm WHERE cust_branch_code=? AND doccode=? "
                            "AND docnumber2=?", [supp, invoice.softech_doccode, Decimal(dn2)])
        return int(row[0]) if row and row[0] is not None else None
    finally:
        conn.close()


def same_kind(invoice) -> dict:
    """A return shares its purchase's supplier invoice number, so duplicates are only
    looked for among the same kind of document — and, for a return, the same original."""
    if invoice.doc_kind == 'return':
        return {'doc_kind': 'return', 'return_of_docnumber': invoice.return_of_docnumber}
    return {'doc_kind': invoice.doc_kind}


def check_duplicates(invoice) -> dict:
    """THOROUGH pre-save duplicate check surfaced on the post / «فحص التكرار» button:
    has this supplier invoice already been entered — in OUR module (another
    SupplierInvoice, same vendor + printed number) or in SOFTECH itself? Read-only.

    Beyond the exact (cust_branch_code + doccode + docnumber2) match, it scans the
    supplier's recent SOFTECH purchase headers in a date window and scores each by
    MULTIPLE factors — supplier invoice number (exact/partial), grand total, item
    overlap, item count, invoice-date and save-date proximity — so a re-entry is
    caught even when the OCR'd invoice number differs. Returns {is_duplicate,
    likely_duplicate, pg_duplicates, softech_match, candidates:[{score,factors,…}],
    checked_softech, softech_error?}."""
    from .models import SupplierInvoice
    out = {'is_duplicate': False, 'likely_duplicate': False, 'pg_duplicates': [],
           'softech_match': None, 'candidates': [], 'checked_softech': False}

    # ── our module: another invoice, same vendor + printed invoice number ──
    if invoice.vendor_id and (invoice.invoice_number or '').strip():
        qs = (SupplierInvoice.objects
              .filter(vendor_id=invoice.vendor_id, invoice_number=invoice.invoice_number)
              .exclude(pk=invoice.pk)
              .filter(status__in=['confirmed', 'queued', 'pushing', 'finalized'])
              .filter(**same_kind(invoice))
              .order_by('-created_at'))
        for d in qs[:5]:
            out['pg_duplicates'].append({
                'id': d.pk, 'status': d.status,
                'softech_docnumber': int(d.softech_docnumber) if d.softech_docnumber else None,
                'created_at': d.created_at.isoformat(),
            })

    dn2 = _docnumber2(invoice)
    if invoice.doc_kind == 'purchase' and invoice.vendor and invoice.vendor.softech_personcode:
        try:
            host = branch_host(invoice)
            if host:
                from config.sybase import get_branch_connection
                conn = get_branch_connection(host, invoice.branch.db_port or 5000,
                                             invoice.branch.db_name or 'SOFTECHDB9',
                                             charset=_write_charset())
                try:
                    out['checked_softech'] = True
                    pc, dc = invoice.vendor.softech_personcode, invoice.softech_doccode
                    # exact supplier-number match (high confidence). Bind docnumber2 as
                    # Decimal — big supplier numbers (>2^31) overflow a Java int bind.
                    if dn2:
                        row = _q1(conn, "SELECT docnumber, docdate, docvalue FROM stktransm "
                                        "WHERE cust_branch_code=? AND doccode=? AND docnumber2=?",
                                  [pc, dc, Decimal(dn2)])
                        if row:
                            out['softech_match'] = {'docnumber': int(row[0]),
                                                    'docdate': _jsonify(row[1]),
                                                    'docvalue': _jsonify(row[2])}
                    # multi-factor candidate scan over the supplier's recent headers
                    out['candidates'] = _softech_candidates(conn, invoice, pc, dc, dn2)
                finally:
                    conn.close()
        except Exception as e:
            out['softech_error'] = str(e)[:200]

    best = max((c['score'] for c in out['candidates']), default=0.0)
    out['is_duplicate'] = bool(out['pg_duplicates'] or out['softech_match'] or best >= 0.75)
    out['likely_duplicate'] = out['is_duplicate'] or best >= 0.5
    return out


def scan_invoice_duplicates(invoice) -> dict:
    """Run the thorough duplicate check and CACHE a compact summary on the invoice
    (dup_check + dup_checked_at) so the invoice list can flag re-entries without a
    per-row SOFTECH round-trip. Best-effort: never raises. Returns the summary."""
    from django.utils import timezone
    summary = {'is_duplicate': False, 'likely_duplicate': False, 'best_score': 0.0,
               'softech_docnumber': None, 'candidates': 0, 'checked_softech': False}
    try:
        r = check_duplicates(invoice)
        best = max((c['score'] for c in r.get('candidates', [])), default=0.0)
        summary = {
            'is_duplicate':      bool(r.get('is_duplicate')),
            'likely_duplicate':  bool(r.get('likely_duplicate')),
            'best_score':        round(best, 3),
            'softech_docnumber': (r.get('softech_match') or {}).get('docnumber'),
            'candidates':        len(r.get('candidates', [])),
            'checked_softech':   bool(r.get('checked_softech')),
        }
    except Exception as e:
        summary['error'] = str(e)[:200]
    try:
        invoice.dup_check = summary
        invoice.dup_checked_at = timezone.now()
        invoice.save(update_fields=['dup_check', 'dup_checked_at'])
    except Exception:
        pass
    return summary


def _softech_candidates(conn, invoice, personcode, doccode, dn2) -> list:
    """Ranked multi-factor duplicate candidates from the supplier's recent SOFTECH
    purchase headers (read-only). Scores headers, fetches itemcodes for the top few,
    re-scores with item overlap, returns the strongest (score ≥ 0.3)."""
    import datetime as _dt
    our_total, our_codes, our_count, our_date = _our_invoice_signature(invoice)
    # date window: around the invoice date when known, else the last ~120 days
    if our_date:
        lo, hi = our_date - _dt.timedelta(days=60), our_date + _dt.timedelta(days=60)
    else:
        hi = _dt.date.today(); lo = hi - _dt.timedelta(days=120)
    cur = conn.cursor()
    try:
        cur.execute("SET ROWCOUNT 200 SELECT docnumber, docnumber2, docdate, docwritedate, "
                    "docvalue, usercode FROM stktransm WHERE cust_branch_code=? AND doccode=? "
                    "AND docdate BETWEEN ? AND ? ORDER BY docdate DESC",
                    [personcode, doccode, lo.isoformat(), hi.isoformat()])
        cols = [d[0] for d in cur.description]
        heads = [{c: _jsonify(v) for c, v in zip(cols, r)} for r in cur.fetchall()]
    finally:
        cur.close()
    # preliminary score (no items yet), keep top 8 for the line fetch
    scored = []
    for h in heads:
        s, _f = _score_candidate(h, our_total, our_codes, our_count, our_date, dn2)
        scored.append((s, h))
    scored.sort(key=lambda t: t[0], reverse=True)
    out = []
    for _s, h in scored[:8]:
        codes = []
        try:
            lc = conn.cursor()
            lc.execute("SELECT itemcode FROM stktrans WHERE branchcode=? AND doccode=? AND docnumber=?",
                       [str(invoice.softech_branchcode or invoice.store_code or '100'), doccode, h['docnumber']])
            codes = [str(r[0]).strip() for r in lc.fetchall()]
            lc.close()
        except Exception:
            pass
        h['_item_codes'] = codes
        score, factors = _score_candidate(h, our_total, our_codes, our_count, our_date, dn2)
        if score < 0.3:
            continue
        out.append({
            'docnumber': int(h['docnumber']), 'docnumber2': h.get('docnumber2'),
            'docdate': h.get('docdate'), 'save_date': h.get('docwritedate'),
            'docvalue': h.get('docvalue'), 'usercode': h.get('usercode'),
            'item_count': len(codes), 'score': score, 'factors': factors,
        })
    out.sort(key=lambda c: c['score'], reverse=True)
    return out[:5]


_RECON_THRESHOLD = 0.02   # flag a pairwise total difference above 2%


def reconcile_three_way(invoice) -> dict:
    """Three-way financial reconciliation for the review workbench:
      A = OCR-declared invoice total (read from the scan)
      B = reconstructed total (Σ our captured lines, after discount)
      C = SOFTECH-posted total (stktransm.docvalue for this supplier invoice)

    Returns the three values + pairwise comparisons + flags. NOTE: C was entered
    by a human in SOFTECH and MAY ITSELF BE WRONG — so this surfaces all three for
    judgement rather than treating any one as ground truth. Read-only."""
    ocr_total = float(invoice.declared_total or 0) or None
    recon_total = round(float(invoice.total_after_discount or 0), 3) or None
    softech_total = None
    checked_softech = False
    err = None

    dn2 = _docnumber2(invoice)
    if dn2 and invoice.doc_kind == 'purchase' and invoice.vendor and invoice.vendor.softech_personcode:
        try:
            host = branch_host(invoice)
            if host:
                from config.sybase import get_branch_connection
                conn = get_branch_connection(host, invoice.branch.db_port or 5000,
                                             invoice.branch.db_name or 'SOFTECHDB9',
                                             charset=_write_charset())
                try:
                    row = _q1(conn, "SELECT docvalue FROM stktransm WHERE cust_branch_code=? "
                                    "AND doccode=? AND docnumber2=?",
                              [invoice.vendor.softech_personcode, invoice.softech_doccode, Decimal(dn2)])
                    checked_softech = True
                    if row and row[0] is not None:
                        softech_total = round(float(row[0]), 3)
                finally:
                    conn.close()
        except Exception as e:
            err = str(e)[:200]

    def _cmp(a, b):
        if not a or not b:
            return None
        return {'a': a, 'b': b, 'delta': round(b - a, 3),
                'pct': round(abs(b - a) / a, 4) if a else None}

    comparisons = {
        'recon_vs_ocr':     _cmp(ocr_total, recon_total),
        'recon_vs_softech': _cmp(softech_total, recon_total),
        'softech_vs_ocr':   _cmp(ocr_total, softech_total),
    }
    flags = []
    labels = {
        'recon_vs_ocr':     'إجمالي أسطرنا يختلف عن الإجمالي المقروء من الفاتورة',
        'recon_vs_softech': 'إجمالي أسطرنا يختلف عن الإجمالي المُسجَّل في SOFTECH',
        'softech_vs_ocr':   'الإجمالي في SOFTECH يختلف عن الإجمالي المطبوع على الفاتورة (قد يكون خطأ إدخال بشري)',
    }
    for key, c in comparisons.items():
        if c and c['pct'] is not None and c['pct'] > _RECON_THRESHOLD:
            flags.append({'type': key, 'pct': c['pct'], 'delta': c['delta'],
                          'severity': 'error' if c['pct'] > 0.10 else 'warning',
                          'message': f"{labels[key]} — بنسبة {c['pct']:.0%}"})

    return {'ocr_total': ocr_total, 'reconstructed_total': recon_total,
            'softech_total': softech_total, 'checked_softech': checked_softech,
            'comparisons': comparisons, 'flags': flags, 'error': err}


# ── 2. BUILD PLAN — exact column→value maps + SQL (no SOFTECH contact) ──────────
def _line_extra_for(line_extra, c) -> dict:
    """line_extra is either one dict for every line (gift coupons) or a function of the computed
    entry returning that line's native values (replacement buy-backs: tax-0 form of VAT items)."""
    if callable(line_extra):
        return line_extra(c) or {}
    return line_extra or {}


def build_plan(invoice: SupplierInvoice, *, usercode=None, header_extra=None, line_extra=None):
    computed, header = compute(invoice)
    if not computed:
        raise ValueError('لا توجد أسطر مطابقة (صنف + كمية) لترحيلها.')
    if not invoice.vendor or not invoice.vendor.softech_personcode:
        raise ValueError('المورد غير مربوط بكود SOFTECH (VendorProfile.softech_personcode).')

    personcode = invoice.vendor.softech_personcode
    branch = invoice.softech_branchcode or (invoice.branch.softech_branch_id if invoice.branch_id else '')
    store  = invoice.store_code or branch
    doccode = invoice.softech_doccode

    supplier_name = invoice.vendor.name if invoice.vendor else ''
    # Faithful to what _run_write_batch actually sends (32-col header + our vf2 tag): docwritedate set,
    # NO trans_time/newcostprice; docvalue1/2/3=0; ptclassif resolved live at push.
    hdr = {
        'branchcode': branch, 'doccode': doccode, 'docnumber': '<next>',
        'docdate': '<today>', 'storecode': store, 'supp_main_code': '00',
        'docwritedate': (str(invoice.invoice_date) if invoice.invoice_date else '<today>'),
        'cashiercode': usercode or _default_usercode(invoice),
        'docnumber2': _docnumber2(invoice), 'docvalue': header['doc_value'],
        'cust_branch_code': personcode, 'supplier_name': supplier_name, 'cust_branch_store': store,
        'origintaxp': 0, 'custdiscp': 0, 'specialdiscp': 0,
        'docvaluepay': 0, 'fatstatuscode': '10', 'ptcode': '20',
        'ptclassifcode': '<from personsdata at push>', 'docvaluereturn': 0,
        'fatcurrentstatus': '15', 'cust_professional': '0', 'saleprice_extrap': 0,
        'usercode': usercode or _default_usercode(invoice),
        'patientpayment': 0, 'docvalue1': 0, 'docvalue2': 0, 'docvalue3': 0,
        'bcurrency': 1, 'docvaluebc': header['doc_value'], 'docvaluepaybc': 0, 'bcrate': 1,
        'origdoc': 0, **_tag_col(invoice),
    }
    hdr.update(header_extra or {})
    lines = []
    for idx, c in enumerate(computed, start=1):
        ln = c['_line']
        row = {
            'branchcode': branch, 'doccode': doccode, 'docnumber': '<next>',
            'docdate': '<today>', 'storecode': store,
            'itemcode': ln.item.softech_id, 'item_name': (ln.item.name if ln.item else ''),
            'transqty': float(c.get('qty', ln.quantity)), 'transprice': c['transprice'],
            'newqty': '<computed live at push>',   # trigger validates; = stkbal ± qty (cumulative)
            'itemexpirydate': (str(_parse_expiry(ln.expiry_date)) if _parse_expiry(ln.expiry_date) else None),
            'itemsaleprice': c['itemsaleprice'], 'itemsalestax': c['itemsalestax'],
            'itemsaleprice_tax': c['itemsaleprice_tax'], 'pharmacydiscp': c['pharmacydiscp'],
            'additionaldiscp': c['additionaldiscp'], 'transprice_total': c['transprice_total'],
            'origintaxp': c['origintaxp'],
            'custdiscp': (0 if invoice.doc_kind == 'return' else NATIVE_PURCHASE_CUSTDISCP),
            'specialdiscp': c.get('specialdiscp', 0), 'saleprice_extrap': 0.0,
            'bonusqty': (0 if invoice.doc_kind == 'return' else float(c.get('bonus_value') or 0)),
            'dblitemflag': idx, 'storecode2': '0', 'suppliercode': personcode,
            'personcode': personcode, 'usercode': usercode or _default_usercode(invoice),
            'retqty': 0, 'promtype': 1,
        }
        if invoice.doc_kind == 'return':
            row['r_docnumber'] = int(invoice.return_of_docnumber or 0)
            row['r_doccode']   = '10'
        elif (ln.batch_number or '').strip():
            row['item_partno'] = ln.batch_number.strip()
        extra = _line_extra_for(line_extra, c)
        row.update(extra)
        if invoice.doc_kind != 'return':
            _finish_purchase_line(row, c, extra)
        lines.append(row)
    if invoice.doc_kind != 'return':
        hdr.update(_native_purchase_totals(lines))
        hdr.update(header_extra or {})        # a document type's own header values still win

    counter = invoice.softech_counter_column
    notes = [
        'الرصيد بعد الاستلام (newqty) وسعر التكلفة المرجّح يحسبهما SOFTECH آلياً عند الترحيل.',
        'يتم تخصيص رقم المستند (docnumber) لحظة الترحيل من عدّاد الفرع.',
        ('نوع المستند: شراء من مورد (doccode 10).' if doccode == '10'
         else 'نوع المستند: مرتجع إلى مورد (doccode 120).'),
    ]
    return {'header': hdr, 'lines': lines, 'notes': notes, 'doc_value': hdr.get('docvalue', header['doc_value']),
            'doc_kind': invoice.doc_kind, 'doccode': doccode, 'counter': counter,
            'branchcode': branch, 'supplier_name': supplier_name,
            'supplier_code': personcode, 'invoice_number': invoice.invoice_number or ''}


# ── low-level helpers (identical discipline to pos_orders/writer.py) ────────────
class _Raw:
    def __init__(self, sql):
        self.sql = sql


def _docnum(v):
    """docnumber may be a real number or a _Raw SQL variable (e.g. '@dn')."""
    return v if isinstance(v, _Raw) else int(v)


_TODAY_MIDNIGHT = _Raw("convert(datetime, convert(char(8), getdate(), 112))")
_NOW = _Raw("getdate()")


def _exec(conn, sql, params=None):
    cur = conn.cursor()
    try:
        cur.execute(sql, params or [])
    finally:
        cur.close()


def _q1(conn, sql, params=None):
    cur = conn.cursor()
    try:
        cur.execute(sql, params or [])
        return cur.fetchone()
    finally:
        cur.close()


def _jsonify(v):
    """Make a Sybase cell JSON-safe (datetime → ISO, Decimal → float)."""
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    if isinstance(v, Decimal):
        return float(v)
    return v


def _one_dict(conn, sql, params=None):
    """SELECT one row as an ordered {column: value} dict (JSON-safe values)."""
    cur = conn.cursor()
    try:
        cur.execute(sql, params or [])
        cols = [d[0] for d in cur.description]
        r = cur.fetchone()
        return {c: _jsonify(v) for c, v in zip(cols, r)} if r else None
    finally:
        cur.close()


def _all_dicts(conn, sql, params=None):
    cur = conn.cursor()
    try:
        cur.execute(sql, params or [])
        cols = [d[0] for d in cur.description]
        return [{c: _jsonify(v) for c, v in zip(cols, row)} for row in cur.fetchall()]
    finally:
        cur.close()


def branch_host(invoice):
    """Write target host: the branch's own server, else HQ (SYBASE_HOST) for the
    HQ branch whose db_host is conventionally left blank."""
    host = (invoice.branch.db_host if invoice.branch_id else '') or getattr(settings, 'SYBASE_HOST', '')
    return host


# Audit PUR-2: numbers go to SOFTECH as fixed-point text at the column's own scale, never as str(float)
# (float noise such as 0.30000000000000004, or 1e-05, into numeric(12,5) fails under numeric truncation).
# Scales are the column definitions in recovered/schema/schema_ddl.sql: quantities 5 dp, money 4 dp,
# the narrower columns (percent 2 dp, itemsaleprice 3 dp) at their own scale. Rounded half-up, as
# writer_125 does (doc 42 §7).
_QTY, _MONEY = 5, 4
_COL_SCALE = {
    'stktrans': {
        'docnumber': 0, 'transqty': _QTY, 'transprice': _MONEY, 'newqty': _QTY, 'newcostprice': _MONEY,
        'itemsaleprice': 3, 'itemsalestax': _MONEY, 'itemsaleprice_tax': _MONEY, 'pharmacydiscp': _MONEY,
        'additionaldiscp': 2, 'transprice_total': _MONEY, 'origintaxp': 2, 'custdiscp': 2, 'specialdiscp': 2,
        'bonusqty': _QTY, 'r_docnumber': 0, 'saleprice_extrap': 2, 's_docnumber': 0, 'retqty': _QTY,
        'rcostprice': _MONEY, 'vf3': 0,
    },
    'stktransm': {
        'docnumber': 0, 'docnumber2': 0, 'docvalue': _MONEY, 'origintaxp': 2, 'custdiscp': 2, 'specialdiscp': 2,
        'docvaluepay': _MONEY, 'docvaluereturn': _MONEY, 'saleprice_extrap': 2, 'patientpayment': _MONEY,
        'docvalue1': _MONEY, 'docvalue2': _MONEY, 'docvalue3': _MONEY, 'personnewbal': 2, 'docvaluebc': _MONEY,
        'docvaluepaybc': _MONEY, 'bcrate': _MONEY,
    },
    'itemssuppliers': {
        'pharmacydiscp': _MONEY, 'additionaldiscp': 2, 'specialdiscp': 2, 'itemsaleprice': 3,
        'itemcostprice': _MONEY, 'itemsalestax': _MONEY, 'itemsalestaxp': 2,
    },
    'personsdata': {'personcredit': _MONEY, 'persondebit': _MONEY},
}


# PUR-2 and PUR-3 change the live purchase batch, so each has its own switch (final review I-3), default
# OFF: with both off the batch text is exactly the pre-audit one (str(float) literals, last-@@error rule).
FIXED_LITERALS_FLAG = 'PURCHASE_FIXED_LITERALS_ENABLED'
STRICT_BATCH_ERROR_FLAG = 'PURCHASE_STRICT_BATCH_ERROR_ENABLED'


def fixed_literals_enabled() -> bool:
    return writer_allowed(FIXED_LITERALS_FLAG)


def strict_batch_error_enabled() -> bool:
    return writer_allowed(STRICT_BATCH_ERROR_FLAG)


def _fixed(val, dp: int) -> str:
    """A number as fixed-point SQL text, `dp` decimals, half-up (never exponent notation)."""
    d = val if isinstance(val, Decimal) else Decimal(val) if isinstance(val, int) else Decimal(repr(float(val)))
    return format(d.quantize(Decimal(1).scaleb(-dp), rounding=ROUND_HALF_UP), 'f')


def _num(val, dp: int) -> str:
    """A number for an UPDATE: column-scale fixed point with PUR-2 on, else the pre-audit str(float)."""
    return _fixed(val, dp) if fixed_literals_enabled() else str(float(val))


def _sql_literal(val, scale=None):
    if isinstance(val, _Raw):
        return val.sql
    if val is None:
        return 'NULL'
    if isinstance(val, bool):
        return '1' if val else '0'
    if isinstance(val, (int, float, Decimal)) and not fixed_literals_enabled():
        return str(val) if isinstance(val, int) else str(float(val))      # pre-audit text (switch off)
    if isinstance(val, int) and scale is None:
        return str(val)
    if isinstance(val, (int, float, Decimal)):
        if scale is not None:
            return _fixed(val, scale)
        d = val if isinstance(val, Decimal) else Decimal(repr(float(val)))
        return format(d, 'f')                      # exact fixed-point text, no float noise added
    return "'" + str(val).replace("'", "''") + "'"


def _row_literals(table, row: dict) -> list:
    scales = _COL_SCALE.get(table, {})
    return [_sql_literal(row[c], scales.get(c)) for c in row]


def _exec_insert(conn, table, row: dict):
    cols = list(row.keys())
    vals = _row_literals(table, row)
    _exec(conn, f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join(vals)})")


def read_supplier(conn, personcode):
    """READ-ONLY: the supplier's classification (ptclassifcode) from personsdata
    (ptcode='20'). Returns {'ptclassifcode': str|None}. ptclassifcode varies per
    supplier — must come from the master, never hardcoded (spec §6)."""
    row = _q1(conn, "SELECT ptclassifcode FROM personsdata WHERE personcode=? AND ptcode='20'",
              [str(personcode)])
    return {'ptclassifcode': (str(row[0]).strip() if row and row[0] is not None else None)}


def _return_reason_code():
    try:
        return int(getattr(settings, 'INVOICE_RETURN_REASON_CODE', '4') or 4)
    except (TypeError, ValueError):
        return 4


def _supplier_doc_date(invoice):
    """stktransm.docwritedate = «تاريخ مستند المورد», the date PRINTED on the supplier
    invoice (hand entry 66178: 2026-10-29 while docdate = receipt day 2026-10-31).
    Falls back to today when the invoice date wasn't read."""
    d = invoice.invoice_date
    if isinstance(d, str):
        d = _parse_expiry(d)
    return _Raw(f"convert(datetime, '{d:%Y-%m-%d} 00:00:00')") if d else _TODAY_MIDNIGHT


def _header_row(invoice, header, docnumber, ptclassifcode, usercode):
    """Exact native header. PURCHASE = 32 cols (sets docwritedate). RETURN (doccode 120) =
    31 cols (NO docwritedate; patientpayment = original purchase docnumber; docnumber2 =
    return-reason code). See docs/architecture/SOFTECH_PURCHASE_SAVE_DML.md."""
    branch = invoice.softech_branchcode
    store  = invoice.store_code or branch
    personcode = invoice.vendor.softech_personcode
    dv = float(header['doc_value'])
    if invoice.doc_kind == 'return':
        return {
            'branchcode': branch, 'doccode': invoice.softech_doccode, 'docnumber': _docnum(docnumber),
            'docdate': _TODAY_MIDNIGHT, 'specialdiscp': 0.0, 'origintaxp': 0.0, 'storecode': store,
            'fatstatuscode': '10', 'ptcode': '20', 'ptclassifcode': ptclassifcode,
            'fatcurrentstatus': '15', 'custdiscp': 0.0, 'usercode': usercode,
            'cust_branch_store': store, 'cust_professional': '0', 'saleprice_extrap': 0.0,
            'docvalue': dv, 'docvaluepay': 0.0, 'docvaluereturn': 0.0,
            'patientpayment': float(int(invoice.return_of_docnumber or 0)),   # ← original purchase docnumber
            'docvalue1': 0.0, 'docvalue2': 0.0, 'docvalue3': 0.0, 'bcurrency': 1,
            'docvaluebc': dv, 'docvaluepaybc': 0.0, 'bcrate': 1.0, 'supp_main_code': '00',
            'cust_branch_code': personcode, 'origdoc': 0,
            'docnumber2': _return_reason_code(),                              # ← return-reason code
            **_tag_col(invoice),
        }
    return {
        'branchcode': branch, 'doccode': invoice.softech_doccode, 'docnumber': _docnum(docnumber),
        'docdate': _TODAY_MIDNIGHT, 'specialdiscp': 0.0, 'origintaxp': 0.0, 'storecode': store,
        'fatstatuscode': '10', 'ptcode': '20', 'ptclassifcode': ptclassifcode,
        'fatcurrentstatus': '15', 'docwritedate': _supplier_doc_date(invoice), 'custdiscp': 0.0,
        'cashiercode': usercode,                       # «مسئول الشراء» = the posting user (66178)
        'usercode': usercode, 'cust_branch_store': store, 'cust_professional': '0',
        'saleprice_extrap': 0.0, 'docvalue': dv, 'docvaluepay': 0.0, 'docvaluereturn': 0.0,
        'patientpayment': 0.0, 'docvalue1': 0.0, 'docvalue2': 0.0, 'docvalue3': 0.0,
        'bcurrency': 1, 'docvaluebc': dv, 'docvaluepaybc': 0.0, 'bcrate': 1.0,
        'supp_main_code': '00', 'cust_branch_code': personcode, 'origdoc': 0,
        'docnumber2': _docnumber2(invoice),
        **_tag_col(invoice),
    }


def _tag_col(invoice) -> dict:
    """The header's vf2 idempotency tag (D-07) — {} for an unsaved stand-in (no pk)."""
    tok = softech_token(invoice)
    return {'vf2': tok} if tok else {}


# The native «مشتريات من الموردين» screen sends custdiscp = 1.0 on purchase lines (862 of 871
# lines on branch 130 in 60 days; 0.0 only on other entry paths). A rollback probe on 2026-10-26
# showed no trigger sets it, so we send it ourselves to match hand-entered purchases.
# Returns keep 0.0 (native return value not verified).
NATIVE_PURCHASE_CUSTDISCP = 1.0


# «الضريبة من التكلفة» on taxed purchase lines — owner decision 2026-10-31: VAT is part of
# the item cost (box ticked), as in the hand entry of invoice 224 (doc 100/10/66178).
VAT_IN_COST = True
# per-line overrides that already fix the money columns (coupons, replacement buy-backs):
# the native re-rounding below must not touch such a line
_PRICED_BY_EXTRA = {'itemsalestax', 'itemsaleprice_tax', 'pharmacydiscp', 'transprice', 'transprice_total'}


def _r4(v) -> float:
    return float(Decimal(str(v)).quantize(Decimal('0.0001'), rounding=ROUND_HALF_UP))


def _finish_purchase_line(row: dict, c: dict, extra: dict) -> dict:
    """Settle a PURCHASE line the way the native «مشتريات من الموردين» screen stores it,
    AFTER any per-line override. Decoded 2026-10-31 by diffing our doc 66177 against the
    hand entry of the same invoice (66178) and docs 66176/66175/66173/65966:

      • the screen rounds خصم أساسي to 4 places and derives the cost FROM it:
          Pb = public / (1 + rate)                         (4 places)
          d1 = 1 − net / (Pb·(1−d2)(1−d3))                 (4 places)
          net' = Pb·(1−d1)(1−d2)(1−d3)                     (4 places)
          itemsalestax = net' × rate                       (4 places)
      • taxed line, box ticked (VAT_IN_COST): transprice = net' × (1 + rate),
        storecode2 = '1' (the box), saleprice_extrap = rate %; total = transprice × qty.
      • untaxed / box unticked: transprice = net', storecode2 = '0'.
    e.g. SWEETAL: Pb 114.0351, d1 19.9983, net 91.2300 → transprice 104.0022, tax 12.7722.
    """
    if extra.keys() & _PRICED_BY_EXTRA:
        # the override owns the money columns; only the VAT % follows its tax
        if 'saleprice_extrap' not in extra:
            row['saleprice_extrap'] = (round(float(c.get('vat_pct') or 0), 2)
                                       if float(row.get('itemsalestax') or 0) > 0 else 0.0)
        return row
    P = float(row.get('itemsaleprice') or 0)
    rate = round(float(c.get('vat_pct') or 0), 2) if float(row.get('itemsalestax') or 0) > 0 else 0.0
    d2 = float(row.get('additionaldiscp') or 0)
    d3 = float(row.get('specialdiscp') or 0)
    qty = float(row.get('transqty') or 0)
    net = float(row.get('transprice') or 0)
    Pb = _r4(P / (1 + rate / 100.0)) if rate else float(row.get('itemsaleprice_tax') or P)
    denom = Pb * (1 - d2 / 100.0) * (1 - d3 / 100.0)
    if denom > 0 and net > 0:
        d1 = _r4((1 - net / denom) * 100.0)
        net = denom * (1 - d1 / 100.0)          # unrounded: SofTech rounds only the stored values
        row['pharmacydiscp'] = d1
    row['itemsaleprice_tax'] = Pb
    tax = _r4(net * rate / 100.0) if rate else 0.0
    in_cost = bool(rate) and VAT_IN_COST
    row['itemsalestax'] = tax
    row['transprice'] = _r4(net * (1 + rate / 100.0)) if in_cost else _r4(net)
    row['transprice_total'] = _r4(row['transprice'] * qty)
    if 'storecode2' not in extra:                # an override's own value wins
        row['storecode2'] = '1' if in_cost else '0'
    if 'saleprice_extrap' not in extra:
        row['saleprice_extrap'] = rate
    return row


def _native_purchase_totals(line_rows: list) -> dict:
    """Header money columns of a native purchase, from the FINAL line rows:
      docvalue3 = Σ itemsalestax × transqty over lines whose VAT is OUTSIDE the cost
                  (storecode2 ≠ '1')                  («خارج التكلفة»)
      docvalue  = Σ transprice_total + docvalue3      (what the supplier is owed)
      docvalue1 = Σ bonusqty                          (value of free goods; not in docvalue)
    Verified: 66178 (VAT in cost) → 4234.68, docvalue3 0; 66176 (outside) → 1293.18 + 93.34
    = 1386.51; 66173 → 10830.92 + 693.74 = 11524.66, docvalue1 56.2."""
    lines = sum(float(r.get('transprice_total') or 0) for r in line_rows)
    tax = sum(float(r.get('itemsalestax') or 0) * float(r.get('transqty') or 0)
              for r in line_rows if str(r.get('storecode2', '0')).strip() != '1')
    bonus = sum(float(r.get('bonusqty') or 0) for r in line_rows)
    dv = round(lines + tax, 2)
    return {'docvalue': dv, 'docvaluebc': dv, 'docvalue3': round(tax, 2), 'docvalue1': round(bonus, 2)}


def _line_row(invoice, c, docnumber, usercode, newqty, dblitemflag=1, *, newcostprice=None, r_docdate=None):
    """Exact native line. PURCHASE = 28 cols, `newcostprice` OMITTED (the trigger computes
    weighted-avg cost). RETURN = 32 cols, INCLUDES `newcostprice` (from the original
    purchase) + `r_docnumber`/`r_docdate`/`r_doccode='10'` linkage. `newqty` is the resulting
    running balance (stkbal ± transqty). `dblitemflag` = 1-based line number (unique-index
    component). See docs/architecture/SOFTECH_PURCHASE_SAVE_DML.md."""
    ln = c['_line']
    branch = invoice.softech_branchcode
    store  = invoice.store_code or branch
    personcode = invoice.vendor.softech_personcode
    exp = _parse_expiry(ln.expiry_date)
    exp_lit = (_Raw(f"convert(datetime, '{exp:%Y-%m-%d} 00:00:00')") if exp else None)
    if invoice.doc_kind == 'return':
        rdd = r_docdate if isinstance(r_docdate, _Raw) else _Raw("convert(datetime, '1900-01-01')")
        return {
            'branchcode': branch, 'doccode': invoice.softech_doccode, 'docnumber': _docnum(docnumber),
            'docdate': _TODAY_MIDNIGHT, 'storecode': store,
            'itemsalestax': float(c['itemsalestax']), 'itemsaleprice_tax': float(c['itemsaleprice_tax']),
            'pharmacydiscp': float(c['pharmacydiscp']), 'additionaldiscp': float(c['additionaldiscp']),
            'itemexpirydate': exp_lit, 'transprice': float(c['transprice']),
            'newcostprice': float(newcostprice if newcostprice is not None else c['transprice']),
            'transprice_total': float(c['transprice_total']), 'origintaxp': float(c['origintaxp']),
            'custdiscp': 0.0, 'specialdiscp': float(c.get('specialdiscp', 0.0)),
            'saleprice_extrap': 0.0, 'usercode': usercode,
            'bonusqty': 0.0, 'dblitemflag': int(dblitemflag), 'storecode2': '0',
            'r_docnumber': int(invoice.return_of_docnumber or 0), 'r_docdate': rdd,
            'transqty': float(c.get('qty', ln.quantity)), 'newqty': float(newqty), 'retqty': 0.0,
            'itemcode': str(ln.item.softech_id), 'suppliercode': personcode, 'personcode': personcode,
            'itemsaleprice': float(c['itemsaleprice']), 'r_doccode': '10', 'promtype': 1,
        }
    row = {
        'branchcode': branch, 'doccode': invoice.softech_doccode, 'docnumber': _docnum(docnumber),
        'docdate': _TODAY_MIDNIGHT, 'storecode': store, 'itemcode': str(ln.item.softech_id),
        'itemsalestax': float(c['itemsalestax']), 'itemsaleprice_tax': float(c['itemsaleprice_tax']),
        'pharmacydiscp': float(c['pharmacydiscp']), 'additionaldiscp': float(c['additionaldiscp']),
        'itemexpirydate': exp_lit,
        'transprice': float(c['transprice']), 'transprice_total': float(c['transprice_total']),
        'origintaxp': float(c['origintaxp']), 'custdiscp': NATIVE_PURCHASE_CUSTDISCP,
        'specialdiscp': float(c.get('specialdiscp', 0.0)),
        'saleprice_extrap': 0.0, 'usercode': usercode,
        'bonusqty': float(c.get('bonus_value') or 0.0), 'dblitemflag': int(dblitemflag),
        'storecode2': '0', 'transqty': float(c.get('qty', ln.quantity)), 'newqty': float(newqty),
        'retqty': 0.0, 'suppliercode': personcode, 'personcode': personcode,
        'itemsaleprice': float(c['itemsaleprice']), 'promtype': 1,
    }
    # The batch / lot (or gift-coupon serial) typed in the screen's serial column lands in
    # stktrans.item_partno (confirmed on coupon docs 100/10/63944–63945).
    batch = (ln.batch_number or '').strip()
    if batch:
        row['item_partno'] = batch
    return row


def _read_original_purchase(conn, branch, docnumber):
    """For a RETURN: read the original purchase's docdate (→ r_docdate) and per-item
    newcostprice (weighted-avg cost at receipt) from its stktrans (doccode 10) lines."""
    row = _q1(conn, "SELECT docdate FROM stktransm WHERE branchcode=? AND doccode='10' AND docnumber=?",
              [branch, int(docnumber)])
    docdate = row[0] if row else None
    costs = {}
    cur = conn.cursor()
    try:
        cur.execute("SELECT itemcode, newcostprice FROM stktrans "
                    "WHERE branchcode=? AND doccode='10' AND docnumber=?", [branch, int(docnumber)])
        for r in cur.fetchall():
            costs[str(r[0]).strip()] = float(r[1]) if r[1] is not None else 0.0
    finally:
        cur.close()
    rdd = _Raw(f"convert(datetime, '{docdate:%Y-%m-%d} 00:00:00')") if docdate else _Raw("convert(datetime, '1900-01-01')")
    return costs, rdd, (docdate is not None)


# A native return («Select From Original Purchases») copies these columns of the original
# purchase line verbatim — verified on 5 hand-entered HQ returns (11319–11323, 2026-10-31);
# only the quantity (and so the line total) is the returned one.
RETURN_COPY = ('transprice', 'pharmacydiscp', 'additionaldiscp', 'specialdiscp', 'itemsalestax',
               'itemsaleprice', 'itemsaleprice_tax', 'origintaxp', 'storecode2', 'saleprice_extrap',
               'custdiscp', 'newcostprice', 'bonusqty')


def _read_original_lines(conn, branch, docnumber) -> dict:
    """{itemcode: [original stktrans rows in line order]} of the purchase being returned."""
    cur = conn.cursor()
    try:
        cur.execute("SELECT * FROM stktrans WHERE branchcode=? AND doccode='10' AND docnumber=? "
                    "ORDER BY dblitemflag", [branch, int(docnumber)])
        cols = [d[0] for d in cur.description]
        out = {}
        for r in cur.fetchall():
            row = dict(zip(cols, r))
            out.setdefault(str(row['itemcode']).strip(), []).append(row)
        return out
    finally:
        cur.close()


def _take_original(orig_lines: dict, code: str, is_bonus: bool):
    """The original line a return entry reverses: the free (cost 0) line for a bonus entry,
    else the first paid line of that item not used yet. None when the item isn't there."""
    rows = orig_lines.get(code) or []
    for i, r in enumerate(rows):
        free = float(r.get('transprice') or 0) == 0
        if free == bool(is_bonus):
            return rows.pop(i)
    return None


def _mirror_original(row: dict, orig: dict, qty: float) -> dict:
    """Return line = the original purchase line, with the returned quantity."""
    for k in RETURN_COPY:
        if k in orig and orig[k] is not None:
            row[k] = float(orig[k]) if isinstance(orig[k], (int, float, Decimal)) else str(orig[k]).strip()
    exp = orig.get('itemexpirydate')
    row['itemexpirydate'] = _Raw(f"convert(datetime, '{exp:%Y-%m-%d} 00:00:00')") if exp else None
    if (orig.get('item_partno') or '').strip():
        row['item_partno'] = str(orig['item_partno']).strip()
    else:
        row.pop('item_partno', None)
    row['transprice_total'] = _r4(float(row['transprice']) * qty)
    return row


# Statement guard inside the document batch (audit PUR-3): a statement runs only while no earlier one
# failed and the transaction is still open — a trigger or lock timeout that rolled the transaction back
# must never let the rest of the batch run unchained (each statement then commits on its own).
_LIVE = '@err = 0 and @@trancount > 0'
_ACC_ERR = 'select @err = @err + abs(@@error)'

# The itemssuppliers price columns a later purchase fills when they are NULL (audit PUR-8): a link made by
# inject_mapping (supplier_items.py) carries none of them, and the native insert below is skipped for it.
_LINK_PRICE_COLS = ('pharmacydiscp', 'additionaldiscp', 'specialdiscp', 'itemsaleprice', 'itemcostprice',
                    'itemsalestax', 'itemsalestaxp')
LINK_FILL_FLAG = 'PURCHASE_ITEMSSUPPLIERS_FILL_ENABLED'


def link_fill_enabled() -> bool:
    return writer_allowed(LINK_FILL_FLAG)


def _day_filter(col, d):
    """`col` on the same calendar day as d (a date/datetime), or '' when d is unknown."""
    if not isinstance(d, (date, datetime)):
        return ''
    return f" and convert(char(8), {col}, 112) = '{d:%Y%m%d}'"


def _native_after_save(invoice, hdr_row: dict, line_rows: list, ret_marks: list, branch, *,
                       orig_docdate=None, orig_store=None) -> tuple:
    """What the native «مشتريات من الموردين» / «مرتجعات إلى الموردين» screens do right after
    inserting the document, in the same transaction — captured from purchase 66179 and return
    11325 (docs/architecture/softech_native_save_sql_66179_11325.txt, 2026-10-31):

      purchase: personsdata.personcredit += docvalue;
                itemssuppliers row inserted for every item not yet linked to the supplier
                (discounts, public price, pre-tax cost, VAT per unit and %)
      return:   personcredit -= docvalue;
                original header docvaluereturn += the return's docvalue (11325: 264.00 → 263.999);
                original line retqty += returned qty (matched by dblitemflag)

    Returns (sql, expected): each counted statement adds its @@rowcount to @after, so the
    batch commits only when every one hit exactly the rows it should. Every statement also adds
    abs(@@error) to @err and runs only while `@err = 0 and @@trancount > 0` (audit PUR-3).

    Return: the original's UPDATEs are also filtered on its docdate (day) and storecode when known
    (audit PUR-6) — ret_marks items are (dblitemflag, itemcode, qty[, line storecode])."""
    supp = _sql_literal(invoice.vendor.softech_personcode)
    dv = _num(hdr_row.get('docvalue') or 0, _MONEY)
    strict = strict_batch_error_enabled()
    stmts, expected = [], 0

    def add(sql, rows=1):
        nonlocal expected
        if strict:
            stmts.append(f"if {_LIVE} {sql}\nselect @after = @after + @@rowcount, @err = @err + abs(@@error)")
        else:
            stmts.append(f"{sql}\nselect @after = @after + @@rowcount")
        expected += rows

    if invoice.doc_kind == 'return':
        add(f"update personsdata set personcredit = personcredit - {dv} where personcode = {supp}")
        orig = int(invoice.return_of_docnumber or 0)
        if orig:
            day = _day_filter('docdate', orig_docdate)
            hstore = f" and storecode = {_sql_literal(str(orig_store).strip())}" if orig_store else ''
            # = the return's own total, so a return of a header without VAT outside the cost
            # (e.g. 66177) never marks more returned than the purchase is worth
            add(f"update stktransm set docvaluereturn = docvaluereturn + {dv} where branchcode = "
                f"{_sql_literal(branch)} and doccode = '10' and docnumber = {orig} and cust_branch_code = {supp}"
                f"{day}{hstore}")
            for mark in ret_marks:
                dbl, code, qty = mark[0], mark[1], mark[2]
                lstore = mark[3] if len(mark) > 3 and mark[3] else orig_store
                lfilter = f" and storecode = {_sql_literal(str(lstore).strip())}" if lstore else ''
                add(f"update stktrans set retqty = retqty + {_num(qty, _QTY)} where branchcode = "
                    f"{_sql_literal(branch)} and doccode = '10' and docnumber = {orig} and itemcode = "
                    f"{_sql_literal(code)} and dblitemflag = {int(dbl)}{day}{lfilter}")
        return '\n'.join(stmts), expected

    add(f"update personsdata set personcredit = personcredit + {dv} where personcode = {supp}")
    fill = link_fill_enabled()
    seen = set()
    for r in line_rows:
        code = str(r.get('itemcode') or '').strip()
        if not code or code in seen or float(r.get('transprice') or 0) <= 0:
            continue                                  # one link per item, from a paid line
        seen.add(code)
        rate = float(r.get('saleprice_extrap') or 0)
        cost = float(r['transprice'])
        if str(r.get('storecode2', '0')).strip() == '1' and rate:
            cost = _r4(cost / (1 + rate / 100.0))     # the link keeps the pre-tax cost
        sc = _COL_SCALE['itemssuppliers']
        vals = {'pharmacydiscp': r.get('pharmacydiscp') or 0, 'additionaldiscp': r.get('additionaldiscp') or 0,
                'specialdiscp': r.get('specialdiscp') or 0, 'itemsaleprice': r.get('itemsaleprice') or 0,
                'itemcostprice': cost, 'itemsalestax': r.get('itemsalestax') or 0, 'itemsalestaxp': rate}
        lit = {k: _sql_literal(float(v), sc[k]) for k, v in vals.items()}
        key = f"itemcode = {_sql_literal(code)} and suppcode = {supp}"
        live = f"{_LIVE} and " if strict else ''
        sql = (f"if {live}not exists (select 1 from itemssuppliers where {key})\n"
               f"  insert into itemssuppliers (itemcode, suppcode, suppitemcode, itemsort, main_supp, modif_lastupdate,"
               f" pharmacydiscp, additionaldiscp, specialdiscp, itemsaleprice, itemcostprice, itemsalestax, itemsalestaxp)"
               f" values ({_sql_literal(code)}, {supp}, '', 0, '0', getdate(), {lit['pharmacydiscp']},"
               f" {lit['additionaldiscp']}, {lit['specialdiscp']},"
               f" {lit['itemsaleprice']}, {lit['itemcostprice']}, {lit['itemsalestax']}, {lit['itemsalestaxp']})")
        if fill:
            # PUR-8 (switch PURCHASE_ITEMSSUPPLIERS_FILL_ENABLED, default OFF): a link that exists without
            # prices gets this purchase's values in its NULL columns only — a set value is never changed
            sets = ', '.join(f"{c} = isnull({c}, {lit[c]})" for c in _LINK_PRICE_COLS)
            nulls = ' or '.join(f"{c} is null" for c in _LINK_PRICE_COLS)
            sql += (f"\nelse{' if ' + _LIVE if strict else ''}\n  update itemssuppliers set {sets}, modif_lastupdate = getdate()"
                    f" where {key} and ({nulls})")
        stmts.append(f"{sql}\n{_ACC_ERR}" if strict else sql)
    return '\n'.join(stmts), expected


def read_stock_for_invoice(invoice) -> dict:
    """Best-effort live stock (stkbal.nowqty) for every matched item on the invoice,
    at the branch/store the invoice will be saved to — for the grid's رصيد حالي
    column. Returns {softech_id: nowqty}; empty when SOFTECH is unreachable (the
    grid then falls back to the catalog mirror). Read-only."""
    codes = [str(l.item.softech_id) for l in invoice.lines.select_related('item').all()
             if l.item_id and l.item.softech_id]
    if not codes:
        return {}
    branch = invoice.softech_branchcode or (invoice.branch.softech_branch_id if invoice.branch_id else '')
    store  = invoice.store_code or branch
    try:
        host = branch_host(invoice)
        if not host:
            return {}
        from config.sybase import get_branch_connection
        conn = get_branch_connection(host, invoice.branch.db_port or 5000,
                                     invoice.branch.db_name or 'SOFTECHDB9', charset=_write_charset())
        try:
            return read_stkbal(conn, branch, store, codes)
        finally:
            conn.close()
    except Exception as e:
        logger.warning('read_stock_for_invoice failed for %s: %s', invoice.pk, e)
        return {}


def read_stkbal(conn, branch, store, itemcodes):
    """READ current stock balance per item (stkbal.nowqty) — needed to compute the
    running `newqty` sp_expirytrans expects. Missing row → 0 (new item at this store)."""
    out = {}
    for code in dict.fromkeys(str(x).strip() for x in itemcodes if str(x).strip()):
        row = _q1(conn, "SELECT nowqty FROM stkbal WHERE branchcode=? AND storecode=? AND itemcode=?",
                  [branch, store, code])
        out[code] = float(row[0]) if row and row[0] is not None else 0.0
    return out


def _guarded(stmt: str, strict: bool) -> str:
    """PUR-3 on: the statement runs only while nothing failed and the tran is open, and adds its @@error."""
    return f"if {_LIVE} {stmt}\n{_ACC_ERR}" if strict else stmt


# ── UNCHAINED-mode single-batch writer (the fix) ────────────────────────────────
# The native client runs in UNCHAINED transaction mode with explicit begin/commit
# tran. jConnect setAutoCommit(false) = CHAINED mode, under which SofTech's
# sp_expirytrans (called by tr_stktrans) hits its error path → err 2732. So we run
# the whole document as ONE batch, in autocommit(=unchained) mode, with explicit
# begin tran … (verify) … commit/rollback tran, exactly like the client.
def _insert_sql(table, row: dict):
    cols = list(row.keys())
    vals = _row_literals(table, row)
    return f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join(vals)})"


def _run_batch_lastrow(jst, batch):
    """Execute a multi-statement batch on a raw java Statement; return the LAST
    result set's first row (list of Java objects) — our trailing status SELECT."""
    has_rs = jst.execute(batch)
    last = None
    while True:
        if has_rs:
            rs = jst.getResultSet()
            if rs is not None:
                cnt = rs.getMetaData().getColumnCount()
                if rs.next():
                    last = [rs.getObject(i) for i in range(1, cnt + 1)]
                rs.close()
        elif jst.getUpdateCount() == -1:
            break
        has_rs = jst.getMoreResults()
    return last


def _run_batch_sets(jst, batch):
    """Execute a multi-statement batch; return EVERY result set as {'cols', 'rows'}
    (values via getString — used by the rollback probe to read back what it inserted)."""
    sets = []
    has_rs = jst.execute(batch)
    while True:
        if has_rs:
            rs = jst.getResultSet()
            if rs is not None:
                meta = rs.getMetaData()
                cnt = meta.getColumnCount()
                cols = [str(meta.getColumnName(i)) for i in range(1, cnt + 1)]
                rows = []
                while rs.next():
                    rows.append([None if rs.getString(i) is None else str(rs.getString(i)).strip()
                                 for i in range(1, cnt + 1)])
                rs.close()
                sets.append({'cols': cols, 'rows': rows})
        elif jst.getUpdateCount() == -1:
            break
        has_rs = jst.getMoreResults()
    return sets


def _run_write_batch(conn, invoice, computed, header, ptclassifcode, usercode, nowqty, *, do_commit,
                     header_extra=None, line_extra=None, capture=False):
    """One unchained batch: allocate docnumber (HOLDLOCK read+1), INSERT header +
    lines, UPDATE the supplier counter, verify (header present + all lines present),
    then COMMIT (do_commit and verified) or ROLLBACK. Returns a result dict.

    header_extra / line_extra: exact native values a specific document type needs on top
    of the generic template (e.g. gift coupons — apps/vouchers/coupon_push.py).
    capture: also SELECT the inserted header + lines BEFORE commit/rollback, returned as
    full_header / full_lines (the rollback probe uses it to diff against a real doc)."""
    branch  = invoice.softech_branchcode
    counter = invoice.softech_counter_column
    doccode = invoice.softech_doccode
    is_return = invoice.doc_kind == 'return'
    n = len(computed)
    bc = _sql_literal(branch)
    strict = strict_batch_error_enabled()          # PUR-3 (switch PURCHASE_STRICT_BATCH_ERROR_ENABLED)

    # RETURN: link to the original purchase — pull its per-item cost + docdate (r_docdate).
    orig_cost, r_docdate, orig_lines, orig_vat_outside = {}, None, {}, 0.0
    orig_docdate, orig_store = None, None
    if is_return and invoice.return_of_docnumber:
        orig_cost, r_docdate, orig_found = _read_original_purchase(conn, branch, invoice.return_of_docnumber)
        if not orig_found:
            return {'ok': False, 'err': -1, 'docnumber': None, 'lines_found': 0,
                    'lines_expected': n, 'error': f'الفاتورة الأصلية {invoice.return_of_docnumber} غير موجودة في SOFTECH'}
        orig_lines = _read_original_lines(conn, branch, invoice.return_of_docnumber)
        ohdr = _q1(conn, "SELECT docvalue3, docdate, storecode FROM stktransm WHERE branchcode=? AND doccode='10' "
                         "AND docnumber=?", [branch, int(invoice.return_of_docnumber)])
        orig_vat_outside = float(ohdr[0] or 0) if ohdr else 0.0
        if ohdr and len(ohdr) >= 3:                      # PUR-6: the original's own day and store
            orig_docdate = ohdr[1]
            orig_store = str(ohdr[2]).strip() if ohdr[2] is not None else None

    line_stmts, line_rows = [], []
    ret_marks = []           # (original dblitemflag, itemcode, qty) — the original lines a return reverses
    newqtys = {}
    running = dict(nowqty)   # per-item running balance, accumulates across lines
    for idx, c in enumerate(computed, start=1):
        code = str(c['_line'].item.softech_id).strip()
        qty  = float(c.get('qty', c['_line'].quantity or 0))   # per-entry (FOC paid vs free)
        running[code] = running.get(code, 0.0) + (-qty if is_return else qty)
        nq = running[code]
        newqtys[code] = nq
        # dblitemflag = 1-based line number (unique-index component for repeated items)
        line_row = _line_row(invoice, c, _Raw('@dn'), usercode, nq, idx,
                             newcostprice=orig_cost.get(code), r_docdate=r_docdate)
        if is_return and invoice.return_of_docnumber:
            orig = _take_original(orig_lines, code, c.get('is_bonus'))
            if orig is None:
                return {'ok': False, 'err': -1, 'docnumber': None, 'lines_found': 0, 'lines_expected': n,
                        'error': f'الصنف {code} غير موجود في الفاتورة الأصلية {invoice.return_of_docnumber}'}
            _mirror_original(line_row, orig, qty)
            ret_marks.append((int(orig['dblitemflag']), code, qty,
                              (str(orig.get('storecode')).strip() if orig.get('storecode') is not None else None)))
        extra = _line_extra_for(line_extra, c)
        line_row.update(extra)
        if not is_return:
            _finish_purchase_line(line_row, c, extra)
        line_rows.append(line_row)
        line_stmts.append(_guarded(_insert_sql('stktrans', line_row), strict))
    # header totals come from the FINAL line rows (after per-line overrides)
    hdr_row = _header_row(invoice, header, _Raw('@dn'), ptclassifcode, usercode)
    totals = _native_purchase_totals(line_rows)
    if is_return and invoice.return_of_docnumber and not orig_vat_outside and totals['docvalue3']:
        # the original's header counts no VAT outside the cost (VAT in cost, or posted
        # before 2026-10-31 without it — e.g. 66177): the return mirrors that header
        dv = round(totals['docvalue'] - totals['docvalue3'], 2)
        totals.update({'docvalue': dv, 'docvaluebc': dv, 'docvalue3': 0.0})
    hdr_row.update(totals)
    hdr_row.update(header_extra or {})
    inserts = '\n'.join([_guarded(_insert_sql('stktransm', hdr_row), strict)] + line_stmts)
    after_sql, after_expected = _native_after_save(invoice, hdr_row, line_rows, ret_marks, branch,
                                                   orig_docdate=orig_docdate, orig_store=orig_store)
    final = 'commit tran' if do_commit else 'rollback tran'
    capture_sql = ''
    if capture:
        capture_sql = (f"select personcredit, persondebit from personsdata where personcode="
                       f"{_sql_literal(invoice.vendor.softech_personcode)}\n"
                       f"select * from stktransm where branchcode={bc} and doccode='{doccode}' and docnumber=@dn\n"
                       f"select * from stktrans where branchcode={bc} and doccode='{doccode}' and docnumber=@dn "
                       f"order by dblitemflag\n")

    # D-07 in-batch tag guard: right after the counter holdlock (which serialises two pushes of one
    # branch), look for a document already carrying this invoice's INV<pk> tag. Found → no insert,
    # rollback, and the status row reports it (`existing`) so the caller adopts it instead of posting.
    # No tag (unsaved stand-in) → tok_lit is '' and the guard's «tok_lit <> ''» keeps it from ever matching
    # (a bare «vf2 = NULL» could match every untagged row under ASE's non-ANSI null comparison).
    # The guard sits in both batches below (PUR-3 strict and the pre-audit one).
    tok = hdr_row.get('vf2') or ''
    tok_lit = _sql_literal(str(tok))
    # Audit PUR-3: @err sums abs(@@error) of EVERY statement (a duplicate-key header used to be lost behind
    # the last line's 0), each statement runs only while @err = 0 and the transaction is open, and the
    # verdict (@ok) is taken BEFORE commit — after it @@trancount is 0 — and needs @err = 0 and an open tran.
    # Behind PURCHASE_STRICT_BATCH_ERROR_ENABLED (default OFF = the pre-audit batch below).
    if strict:
        ok_expr = (f"@err = 0 and @@trancount > 0 and @hdr = 1 and @lines = {n} and @after = {after_expected} "
                   f"and @exn = 0")
        batch = f"""
set chained off
declare @dn numeric(9,0), @lines int, @hdr int, @err int, @after int, @ok int, @exn int, @ex numeric(9,0)
select @err = 0, @after = 0, @ok = 0, @hdr = 0, @lines = 0, @exn = 0
begin tran
select @dn = {counter} + 1 from lastdocnumbers holdlock where branchcode = {bc}
select @err = @err + abs(@@error)
select @exn = count(*), @ex = max(docnumber) from stktransm where branchcode = {bc} and doccode = '{doccode}' and vf2 = {tok_lit} and {tok_lit} <> ''
select @err = @err + abs(@@error)
if @exn = 0
begin
{inserts}
{after_sql}
if {_LIVE} update lastdocnumbers set {counter} = @dn where branchcode = {bc}
{_ACC_ERR}
select @hdr = count(*) from stktransm where branchcode={bc} and doccode='{doccode}' and docnumber=@dn
select @lines = count(*) from stktrans where branchcode={bc} and doccode='{doccode}' and docnumber=@dn
end
{capture_sql}select @ok = case when {ok_expr} then 1 else 0 end
if @ok = 1 {final}
else if @@trancount > 0 rollback tran
select @dn as docnumber, @hdr as hdr, @lines as lines, isnull(@err,0) as err, @ok as verified,
       isnull(@ex, 0) as existing, isnull(@exn, 0) as existing_count
"""
    else:
        # the pre-audit batch (main 570190d0) plus the D-07 tag guard: @err is the last insert's @@error
        # and the commit rests on the row counts only
        batch = f"""
set chained off
declare @dn numeric(9,0), @lines int, @hdr int, @err int, @after int, @exn int, @ex numeric(9,0)
begin tran
select @dn = {counter} + 1 from lastdocnumbers holdlock where branchcode = {bc}
select @exn = count(*), @ex = max(docnumber) from stktransm where branchcode = {bc} and doccode = '{doccode}' and vf2 = {tok_lit} and {tok_lit} <> ''
select @hdr = 0, @lines = 0, @after = 0, @err = 0
if @exn = 0
begin
{inserts}
select @err = @@error
select @after = 0
{after_sql}
update lastdocnumbers set {counter} = @dn where branchcode = {bc}
select @hdr = count(*) from stktransm where branchcode={bc} and doccode='{doccode}' and docnumber=@dn
select @lines = count(*) from stktrans where branchcode={bc} and doccode='{doccode}' and docnumber=@dn
end
{capture_sql}if @hdr = 1 and @lines = {n} and @after = {after_expected} and @exn = 0 {final}
else rollback tran
select @dn as docnumber, @hdr as hdr, @lines as lines, isnull(@err,0) as err,
       case when @hdr=1 and @lines={n} and @after={after_expected} and @exn=0 then 1 else 0 end as verified,
       isnull(@ex, 0) as existing, isnull(@exn, 0) as existing_count
"""
    from config.sybase import apply_write_batch_timeout
    jst = conn._conn.createStatement()
    apply_write_batch_timeout(jst)                       # S-2: a stalled link can't hold the push
    full_header, full_lines, full_balance = None, [], None
    try:
        if capture:
            sets = _run_batch_sets(jst, batch)
            row = sets[-1]['rows'][0] if sets and sets[-1]['rows'] else None
            if len(sets) >= 4 and sets[-4]['rows']:
                full_balance = dict(zip(sets[-4]['cols'], sets[-4]['rows'][0]))
            if len(sets) >= 3:
                h, ls = sets[-3], sets[-2]
                full_header = dict(zip(h['cols'], h['rows'][0])) if h['rows'] else None
                full_lines = [dict(zip(ls['cols'], r)) for r in ls['rows']]
        else:
            row = _run_batch_lastrow(jst, batch)
    finally:
        try:
            jst.close()
        except Exception:
            pass

    def _i(v, d=0):
        try:
            return int(str(v))
        except Exception:
            return d
    docnumber = _i(row[0]) if row else 0
    hdr_found = _i(row[1]) if row else 0
    lines_found = _i(row[2]) if row else 0
    err = _i(row[3], -1) if row else -1
    verified = _i(row[4]) if row else 0
    existing = _i(row[5]) if row and len(row) > 5 else 0
    existing_count = _i(row[6]) if row and len(row) > 6 else 0
    ok = bool(verified == 1)
    res = {'ok': ok, 'docnumber': docnumber, 'counter_column': counter,
           'hdr_found': hdr_found, 'lines_found': lines_found, 'lines_expected': n,
           'err': err, 'committed': bool(do_commit and ok), 'newqtys': newqtys,
           'tag': tok, 'existing': existing, 'existing_count': existing_count}
    if capture:
        res['full_header'] = full_header
        res['full_lines'] = full_lines
        res['supplier_balance_in_tran'] = full_balance
        # what we SENT, as SQL literals — the rollback probe diffs every column against the read-back
        res['sent_header'] = {k: _sql_literal(v) for k, v in hdr_row.items()}
        res['sent_lines'] = [{k: _sql_literal(v) for k, v in r.items()} for r in line_rows]
    return res


# erp_error prefix: the last push timed out mid-batch, so SOFTECH may hold the document (S-2)
TIMEOUT_UNKNOWN = 'timeout-unknown: '
DUPLICATE_MISMATCH = 'duplicate-mismatch: '


# erp_error prefix: SOFTECH's own trigger refused the document (audit PUR-4) — nothing was saved
SOFTECH_REFUSED = 'softech-refused: '
# raiserror numbers of the stock triggers (recovered decrypted/trigger_tr_stktrans.sql: 21100–21240, every
# one right after `rollback transaction`) and the return values sp_expirytrans hands to `raiserror @ret_value`
# after its own rollback (decrypted/proc_sp_expirytrans.sql: 22100–22160). Each one means the transaction was
# rolled back on the server: a definite failure, never «outcome unknown».
_REFUSAL_RANGES = ((21100, 21240), (22100, 22160))
_REFUSAL_TEXT = {
    21225: 'الرصيد سيصبح سالباً والفرع لا يسمح بالرصيد السالب',
    21220: 'تعذّر حساب الرصيد أو التكلفة الجديدة للصنف',
}
# text fallback only for an error NUMBER the driver printed (never any 5-digit figure, e.g. a docnumber)
_REFUSAL_NUM = re.compile(r'(?:\bmsg|\berror(?:\s*code)?|\braiserror)\s*[:=#]?\s*(2[12]\d{3})(?!\d)', re.I)


def _in_refusal_range(code) -> bool:
    try:
        code = int(code)
    except (TypeError, ValueError):
        return False
    return any(lo <= code <= hi for lo, hi in _REFUSAL_RANGES)


def softech_refusal_code(exc):
    """The SOFTECH trigger refusal number carried by a driver error (SQLException.getErrorCode, its
    chained exceptions, or «error 21225» / «Msg 21225» in its text), else None. A timeout or dropped
    link is never a refusal: its outcome stays unknown."""
    from config.sybase import is_timeout_error
    if is_timeout_error(exc):
        return None
    seen, e = 0, exc
    while e is not None and seen < 10:
        seen += 1
        try:
            code = e.getErrorCode()
        except Exception:
            code = None
        if _in_refusal_range(code):
            return int(code)
        try:
            e = e.getNextException()
        except Exception:
            e = None
    for m in _REFUSAL_NUM.finditer(str(exc)):
        if _in_refusal_range(m.group(1)):
            return int(m.group(1))
    return None


def refusal_message(code) -> str:
    detail = _REFUSAL_TEXT.get(int(code), 'رفض SOFTECH المستند')
    return f'رفض SOFTECH حفظ المستند (رقم {int(code)}): {detail} — لم يُحفظ شيء.'


def _branch_allows_negative(conn, branch) -> bool:
    """branches.negbal = 1 — what tr_stktrans reads before refusing a negative balance (raiserror 21225)."""
    row = _q1(conn, "SELECT negbal FROM branches WHERE branchcode=?", [branch])
    try:
        return bool(row) and row[0] is not None and int(row[0]) == 1
    except (TypeError, ValueError):
        return False


def return_stock_shortfall(computed, nowqty) -> list:
    """Items a return would take below zero: [(itemcode, nowqty, qty)]. tr_stktrans (block 4.2) computes
    round(nowqty - transqty, 5), treats |x| < 0.0001 as zero and refuses anything below that (21225)."""
    need = {}
    for c in computed:
        code = str(c['_line'].item.softech_id).strip()
        need[code] = need.get(code, Decimal('0')) + Decimal(str(c.get('qty', c['_line'].quantity or 0)))
    short = []
    for code, q in need.items():
        have = Decimal(str(nowqty.get(code, 0) or 0))
        if (have - q).quantize(Decimal('0.00001'), rounding=ROUND_HALF_UP) <= Decimal('-0.0001'):
            short.append((code, float(have), float(q)))
    return short


def _same_document(invoice, softech_docvalue) -> bool:
    """Whether a SOFTECH purchase found by supplier number is really this invoice: totals within 2 %
    (the band _score_candidate calls «قريب جداً»). Unknown on either side → trust the number, as before."""
    try:
        ours = float(_our_invoice_signature(invoice)[0] or 0)
        theirs = float(softech_docvalue or 0)
    except Exception:
        return True
    if not ours or not theirs:
        return True
    return abs(theirs - ours) / ours <= 0.02


def _adopt(invoice, docnumber: int, how: str) -> dict:
    """Record an existing SOFTECH document as this invoice's posting (nothing is written to SOFTECH).
    `how`: 'tag' / 'tag-in-batch' (our INV<pk> vf2 tag — exact) or 'legacy-supplier-number' (an attempt
    from before the tag; supplier number + total within 2 %)."""
    rb = invoice.erp_readback if isinstance(getattr(invoice, 'erp_readback', None), dict) else {}
    invoice.softech_docnumber = int(docnumber)
    invoice.status = 'finalized'
    invoice.erp_error = ''
    invoice.erp_readback = {**rb, 'adopted': {'docnumber': int(docnumber), 'by': how,
                                              'at': timezone.now().isoformat()}}
    invoice.save(update_fields=['softech_docnumber', 'status', 'erp_error', 'erp_readback', 'updated_at'])
    logger.warning('[invoices] invoice=%s ADOPTED existing SOFTECH docnumber %s (%s) — not re-posted',
                   invoice.pk, docnumber, how)
    return {'mode': 'idempotent', 'wrote_to_softech': False, 'already_finalized': True,
            'invoice_id': invoice.pk, 'docnumber': int(docnumber), 'adopted_by': how}


def _release_claim(invoice, message: str) -> None:
    """Undo the 'pushing' claim without writing anything (the next push may run again)."""
    invoice.status = 'push_failed'
    invoice.erp_error = message[:1000]
    invoice.save(update_fields=['status', 'erp_error', 'updated_at'])


# ── 3. PUSH — guarded; dry-run plan unless gate on + dry_run=False ─────────────
def push_final(invoice: SupplierInvoice, *, dry_run=True, force=False, usercode=None,
               header_extra=None, line_extra=None):
    """
    Prepare + build the plan. With INVOICE_WRITER_ENABLED off (current state) this
    NEVER writes to SOFTECH — returns the dry-run plan only.

    Live path (gate on, dry_run=False, OFF-PEAK): validate (SofTech save-time rules) →
    one Sybase transaction on the branch DB — allocate serial, INSERT stktransm +
    stktrans, verify-readback, COMMIT; rollback + push_failed on any mismatch.
    Validation errors refuse the push; warnings refuse unless force=True.
    """
    if invoice.softech_docnumber and invoice.status == 'finalized':
        return {'mode': 'idempotent', 'wrote_to_softech': False, 'already_finalized': True,
                'invoice_id': invoice.pk, 'docnumber': int(invoice.softech_docnumber)}
    # After an unknown outcome, a TAGGED attempt (D-07) is always safe to retry: the INV<pk> lookup below
    # finds the document whatever the supplier number looks like. An attempt sent before the tag existed
    # can only be found by SOFTECH's supplier + invoice-number check, i.e. a purchase whose supplier number
    # has digits; returns and number-less purchases from then wait for a manual check (audit S-3).
    if (_legacy_unknown(invoice)
            and (invoice.doc_kind != 'purchase' or not _docnumber2(invoice)) and not force):
        return {'mode': 'timeout_unknown', 'wrote_to_softech': False, 'ok': False, 'blocked': True,
                'invoice_id': invoice.pk,
                'detail': 'انقطع الاتصال أثناء الترحيل السابق وقد يكون المستند محفوظاً في SOFTECH — '
                          'راجع SOFTECH أولاً، ثم أعد الترحيل مع «تجاوز التحذيرات» لو لم يُحفظ.'}
    if invoice.status == 'pushing':
        raise ValueError('الفاتورة قيد الترحيل بالفعل.')

    plan = build_plan(invoice, usercode=usercode, header_extra=header_extra, line_extra=line_extra)

    if not writer_enabled() or dry_run:
        logger.info('[invoices] DRY-RUN push invoice=%s (writer_enabled=%s) — no SOFTECH write',
                    invoice.pk, writer_enabled())
        return {'mode': 'dry_run', 'wrote_to_softech': False, 'invoice_id': invoice.pk, 'plan': plan}

    # ── VALIDATE (SofTech save-time rules) before any write ─────────────────────
    from . import validations
    v = validations.validate_invoice(invoice, live=True)
    if v['errors'] or (v['warnings'] and not force):
        invoice.erp_error = ('؛ '.join(e['message'] for e in v['errors'])[:1000]
                             if v['errors'] else 'توجد تحذيرات تتطلب التأكيد قبل الترحيل')
        invoice.save(update_fields=['erp_error', 'updated_at'])
        logger.info('[invoices] invoice=%s push BLOCKED by validation (errors=%d warnings=%d force=%s)',
                    invoice.pk, len(v['errors']), len(v['warnings']), force)
        return {'mode': 'validation_blocked', 'wrote_to_softech': False, 'ok': False,
                'blocked': True, 'invoice_id': invoice.pk, 'validation': v}

    # ── LIVE COMMIT (gated; run OFF-PEAK; TEST-INSTANCE-validated) ──────────────
    host = branch_host(invoice)
    if not host:
        raise ValueError('No branch db_host and no SYBASE_HOST fallback configured.')
    from config.sybase import get_branch_connection

    computed, header = compute(invoice)
    usercode = usercode or _default_usercode(invoice)
    branch = invoice.softech_branchcode
    store  = invoice.store_code or branch
    if not invoice.client_token:
        invoice.client_token = uuid.uuid4()
    # One conditional UPDATE: only the request that moves it into 'pushing' may write.
    # A second click / user / retry that read the same status gets 0 rows and stops.
    from django.utils import timezone as _tz
    model = type(invoice)
    if hasattr(model, 'objects'):
        flipped = (model.objects.filter(pk=invoice.pk)
                   .exclude(status__in=('pushing', 'finalized'))
                   .update(status='pushing', client_token=invoice.client_token, updated_at=_tz.now()))
        if not flipped:
            raise ValueError('الفاتورة قيد الترحيل أو رُحّلت بالفعل من طلب آخر — حدّث الصفحة.')
    else:                      # a stand-in object (tests / replays) — nothing to race against
        invoice.save(update_fields=['status', 'client_token', 'updated_at'])
    invoice.status = 'pushing'

    conn = None
    batch_sent = False
    try:
        conn = get_branch_connection(host, invoice.branch.db_port or 5000,
                                     invoice.branch.db_name or 'SOFTECHDB9', charset=_write_charset())
        # Audit PUR-1: the connected server must BE this branch's own database. On another one (e.g. HQ via
        # the blank-db_host fallback) SOFTECH's triggers credit the supplier themselves (double with ours)
        # and skip the expiry lots.
        from config.sybase import node_identity_error
        wrong_node = node_identity_error(conn, branch)
        if wrong_node:
            _release_claim(invoice, wrong_node)
            return {'mode': 'wrong_node', 'wrote_to_softech': False, 'ok': False, 'blocked': True,
                    'invoice_id': invoice.pk, 'detail': wrong_node}
        # ── D-07 idempotency: our INV<pk> tag (stktransm.vf2), scoped to branch + doccode ──
        tagged = lookup_tag(conn, invoice)
        if len(tagged) > 1:
            _release_claim(invoice, f'{DUPLICATE_MISMATCH}the tag {softech_token(invoice)} is on SOFTECH documents '
                                    f'{tagged} — check before posting')
            return {'mode': 'duplicate_mismatch', 'wrote_to_softech': False, 'ok': False, 'blocked': True,
                    'invoice_id': invoice.pk, 'docnumbers': tagged,
                    'detail': 'علامة هذه الفاتورة موجودة على أكثر من مستند في SOFTECH — راجع قبل الترحيل.'}
        if tagged:
            return _adopt(invoice, tagged[0], 'tag')

        # Legacy fallback — SofTech's own dup guard: same supplier + doccode + printed invoice no.
        # Only meaningful for PURCHASES (docnumber2 = supplier invoice no; returns write the reason code).
        # A SOFTECH document with our supplier number but WITHOUT our tag is adopted only when this
        # invoice's earlier attempt went out before the tag existed (it would be untagged) and the totals
        # agree within 2 %. Otherwise it is someone else's entry (a hand entry, or another number with the
        # same digits): never adopted, never posted over — a person checks (audit S-3).
        dn2 = _docnumber2(invoice)
        if dn2 and invoice.doc_kind == 'purchase':
            dup = _q1(conn, "SELECT docnumber, docvalue FROM stktransm WHERE cust_branch_code=? AND doccode=? "
                            "AND docnumber2=?",
                      # Decimal, not int: supplier numbers above 2^31 (PharmaOverseas
                      # 8823747203) overflow a Java int bind — the push failed here.
                      [invoice.vendor.softech_personcode, invoice.softech_doccode, Decimal(dn2)])
            if dup and _legacy_unknown(invoice) and _same_document(invoice, dup[1] if len(dup) > 1 else None):
                return _adopt(invoice, int(dup[0]), 'legacy-supplier-number')
            if dup:
                _release_claim(invoice, f'{DUPLICATE_MISMATCH}SOFTECH document {int(dup[0])} has the same supplier '
                                        f'number (total {dup[1] if len(dup) > 1 else "?"}) but not this '
                                        f'invoice\'s tag — check before posting')
                return {'mode': 'duplicate_mismatch', 'wrote_to_softech': False, 'ok': False, 'blocked': True,
                        'invoice_id': invoice.pk, 'docnumber': int(dup[0]),
                        'detail': 'رقم فاتورة المورد موجود على مستند آخر في SOFTECH لم يُرحَّل من هذه الفاتورة — '
                                  'راجع قبل الترحيل.'}

        nowqty = read_stkbal(conn, branch, store, [c['_line'].item.softech_id for c in computed])
        if invoice.doc_kind == 'return':
            # Audit PUR-4: a return that would leave negative stock is refused by tr_stktrans (21225) unless
            # the branch allows it — say so now instead of sending a batch SOFTECH will roll back.
            short = return_stock_shortfall(computed, nowqty)
            if short and not _branch_allows_negative(conn, branch):
                listed = '، '.join(f'{code} (الرصيد {have:g} والمرتجع {q:g})' for code, have, q in short[:10])
                detail = f'الرصيد الحالي لا يكفي للمرتجع: {listed} — لم يُرسل شيء إلى SOFTECH.'
                _release_claim(invoice, detail)
                return {'mode': 'stock_short', 'wrote_to_softech': False, 'ok': False, 'blocked': True,
                        'invoice_id': invoice.pk, 'detail': detail,
                        'short': [{'itemcode': c, 'nowqty': h, 'qty': q} for c, h, q in short]}
        ptclassifcode = read_supplier(conn, invoice.vendor.softech_personcode)['ptclassifcode']
        # UNCHAINED single-batch write: begin tran → inserts → verify → commit/rollback.
        # Stamp the attempt BEFORE sending: if the reply is lost, the retry knows this attempt was tagged
        # and the INV<pk> lookup alone decides (no supplier-number guess).
        tok = softech_token(invoice)
        if tok:
            rb = invoice.erp_readback if isinstance(getattr(invoice, 'erp_readback', None), dict) else {}
            invoice.erp_readback = {**rb, 'attempt': {'tag': tok, 'at': timezone.now().isoformat()}}
            invoice.save(update_fields=['erp_readback', 'updated_at'])
        batch_sent = True        # from here on, an error may come after SOFTECH committed (S-4)
        w = _run_write_batch(conn, invoice, computed, header, ptclassifcode, usercode, nowqty, do_commit=True,
                             header_extra=header_extra, line_extra=line_extra)
        if w.get('existing'):
            # the in-batch guard found our tag (a concurrent / lost-reply attempt committed): nothing was
            # inserted, the batch rolled back — adopt that document
            return _adopt(invoice, int(w['existing']), 'tag-in-batch')
        if not (w['ok'] and w['committed']):
            invoice.status = 'push_failed'
            invoice.erp_error = f'verify/commit failed: {w}'
            invoice.save(update_fields=['status', 'erp_error', 'updated_at'])
            return {'mode': 'commit', 'wrote_to_softech': False, 'ok': False,
                    'invoice_id': invoice.pk, 'readback': w}
    except Exception as exc:
        if conn is None and _is_unreachable(exc):
            invoice.status = 'queued'
            invoice.erp_error = f'branch unreachable, queued: {exc}'
            invoice.save(update_fields=['status', 'erp_error', 'updated_at'])
            return {'mode': 'queued', 'wrote_to_softech': False, 'ok': False,
                    'queued': True, 'invoice_id': invoice.pk}
        from config.sybase import is_timeout_error
        refused = softech_refusal_code(exc) if batch_sent else None
        if refused is not None:
            # Audit PUR-4: SOFTECH's trigger rolled the transaction back and said why — a definite failure.
            # Not TIMEOUT_UNKNOWN: that would block a return until someone checked SOFTECH by hand.
            invoice.status = 'push_failed'
            invoice.erp_error = f'{SOFTECH_REFUSED}{refused}: {exc}'[:1000]
            invoice.save(update_fields=['status', 'erp_error', 'updated_at'])
            logger.warning('[invoices] invoice=%s refused by SOFTECH trigger (%s) — nothing saved', invoice.pk, refused)
            return {'mode': 'softech_refused', 'wrote_to_softech': False, 'ok': False, 'blocked': True,
                    'invoice_id': invoice.pk, 'refusal_code': refused, 'detail': refusal_message(refused)}
        invoice.status = 'push_failed'
        invoice.erp_error = str(exc)
        if conn is not None and (batch_sent or is_timeout_error(exc)):
            # The batch may have committed before the link dropped — whatever the driver's error text
            # (JZ006 connection reset, socket closed, …: full audit S-4). The attempt was stamped with its
            # INV<pk> tag before sending, so the retry's tag lookup finds the document if it landed (D-07).
            invoice.erp_error = f'{TIMEOUT_UNKNOWN}{exc}'
        invoice.save(update_fields=['status', 'erp_error', 'updated_at'])
        logger.error('[invoices] invoice=%s push EXCEPTION (rolled back): %s', invoice.pk, exc)
        raise
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass

    invoice.softech_docnumber = w['docnumber']
    invoice.softech_docdate   = timezone.localdate()   # Cairo date, as SOFTECH getdate() (audit S-13)
    invoice.status            = 'finalized'
    invoice.erp_executed_at   = timezone.now()
    invoice.erp_payload       = plan
    invoice.erp_readback      = w
    invoice.erp_error         = ''
    invoice.save()
    logger.info('[invoices] invoice=%s FINALIZED → softech docnumber=%s', invoice.pk, w['docnumber'])
    return {'mode': 'commit', 'wrote_to_softech': True, 'ok': True,
            'invoice_id': invoice.pk, 'docnumber': w['docnumber'], 'readback': w}


# ── 3b. ROLLBACK PROBE — real inserts on the target DB, then ALWAYS rollback ───
def probe_invoice(invoice: SupplierInvoice, *, confirm=False, usercode=None, header_extra=None,
                  line_extra=None, capture=True):
    """
    Execute the real serial allocation + stktransm/stktrans INSERTs + verify-readback
    on the invoice's BRANCH DB, then ALWAYS roll back — zero residue. Reveals the
    exact NOT-NULL behaviour AND whether the insert trigger bumps the supplier
    counter (readback.trigger_bumped_counter). Requires confirm=True.
    """
    if not confirm:
        raise ValueError('probe_invoice requires confirm=True (executes real DML, then rolls back).')
    # Real INSERTs on SOFTECH (production triggers fire, locks are held until the rollback):
    # only where the environment deliberately allows rehearsals. Covers every caller —
    # invoice «probe», coupon «batch-probe», clone_purchase.
    if not getattr(settings, 'SOFTECH_PROBES_ENABLED', False):
        raise ValueError('اختبارات الإدخال مع التراجع على SOFTECH معطّلة '
                         '(SOFTECH_PROBES_ENABLED=False) — شغّلها عمداً عند الحاجة فقط.')
    host = branch_host(invoice)
    if not host:
        raise ValueError('No branch db_host and no SYBASE_HOST fallback configured.')
    computed, header = compute(invoice)
    if not computed:
        raise ValueError('لا توجد أسطر مطابقة لترحيلها.')
    if not invoice.vendor or not invoice.vendor.softech_personcode:
        raise ValueError('المورد غير مربوط بكود SOFTECH.')

    from config.sybase import get_branch_connection
    usercode = usercode or _default_usercode(invoice)
    branch = invoice.softech_branchcode
    store  = invoice.store_code or branch
    res = {'mode': 'rollback_probe', 'committed': False, 'ok': False, 'branchcode': branch}
    conn = get_branch_connection(host, invoice.branch.db_port or 5000,
                                 invoice.branch.db_name or 'SOFTECHDB9', charset=_write_charset())
    try:
        nowqty = read_stkbal(conn, branch, store, [c['_line'].item.softech_id for c in computed])
        ptclassifcode = read_supplier(conn, invoice.vendor.softech_personcode)['ptclassifcode']
        # UNCHAINED single-batch write with do_commit=False → always rolls back.
        w = _run_write_batch(conn, invoice, computed, header, ptclassifcode, usercode, nowqty, do_commit=False,
                             header_extra=header_extra, line_extra=line_extra, capture=capture)
        res['readback'] = w
        res['ok'] = w['ok']
        res['allocated_docnumber'] = w.get('docnumber')
        res['rolled_back'] = True
        logger.info('[invoices] PROBE ok=%s invoice=%s docnumber=%s lines=%s/%s err=%s — ROLLED BACK',
                    w['ok'], invoice.pk, w.get('docnumber'), w.get('lines_found'),
                    w.get('lines_expected'), w.get('err'))
    except Exception as exc:
        res['error'] = str(exc)
        logger.warning('[invoices] PROBE error invoice=%s: %s', invoice.pk, exc)
    finally:
        try:
            conn.close()
        except Exception:
            pass
    return res


# ── 4. RECONCILE — read-only verify a pushed doc still exists in SOFTECH ─────────
def reconcile(invoice: SupplierInvoice) -> dict:
    """
    READ-ONLY: read back the finalized purchase/return document from SOFTECH by its
    (branchcode, doccode, docnumber) and report:
      - present:  the stktransm header still exists (not deleted),
      - docvalue: its current header value (to spot post-edit),
      - lines:    line count,
      - returned: for a purchase, whether a return-to-supplier (doccode 120) references it.
    Never writes to SOFTECH. Stamps invoice.erp_readback['reconciled_at'] and, if the
    doc has vanished, flips status→push_failed with a note so the list surfaces it.
    """
    if invoice.status != 'finalized' or not invoice.softech_docnumber:
        raise ValueError('الفاتورة غير مُرحّلة إلى SOFTECH.')
    host = branch_host(invoice)
    if not host:
        raise ValueError('No branch db_host and no SYBASE_HOST fallback configured.')
    from config.sybase import get_branch_connection

    bc = invoice.softech_branchcode
    dc = invoice.softech_doccode
    dn = int(invoice.softech_docnumber)
    conn = get_branch_connection(host, invoice.branch.db_port or 5000,
                                 invoice.branch.db_name or 'SOFTECHDB9', charset=_write_charset())
    try:
        hdr = _q1(conn, "SELECT docvalue, docdate FROM stktransm "
                        "WHERE branchcode=? AND doccode=? AND docnumber=?", [bc, dc, dn])
        present = hdr is not None
        nlines = 0
        returned = False
        if present:
            nlines = int(_q1(conn, "SELECT COUNT(*) FROM stktrans "
                                   "WHERE branchcode=? AND doccode=? AND docnumber=?", [bc, dc, dn])[0])
            if invoice.doc_kind == 'purchase':
                r = _q1(conn, "SELECT COUNT(*) FROM stktrans "
                              "WHERE branchcode=? AND doccode='120' AND r_docnumber=?", [bc, dn])
                returned = bool(r and int(r[0]) > 0)
        result = {
            'present': present, 'docnumber': dn, 'doccode': dc, 'branchcode': bc,
            'docvalue': (float(hdr[0]) if present and hdr[0] is not None else None),
            'lines': nlines, 'returned': returned,
        }
    finally:
        try:
            conn.close()
        except Exception:
            pass

    # Persist the reconcile outcome on the invoice audit.
    rb = dict(invoice.erp_readback or {})
    rb['reconcile'] = {**result, 'at': timezone.now().isoformat()}
    invoice.erp_readback = rb
    if not present:
        invoice.status = 'push_failed'
        invoice.erp_error = f'المستند {dn} لم يعد موجوداً في SOFTECH (حُذف؟) — أعد الترحيل.'
        invoice.save(update_fields=['erp_readback', 'status', 'erp_error', 'updated_at'])
    else:
        invoice.save(update_fields=['erp_readback', 'updated_at'])
    return result
