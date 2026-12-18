from . import T

# grid wave 2 (2026-12-17): movable columns — same wording as purchasing._COLUMN_DRAG_TIP
_COLUMN_DRAG_TIP = T(
    'اسحب عنوان أي عمود في الجدول لمكان تاني (أو Alt+← / Alt+→ من الكيبورد) — الترتيب بيتحفظ ليك انت بس، و«استعادة الترتيب» يرجّعه للأصل. ملفات Excel بتفضل بترتيبها الثابت.',
    'Drag any column header in a table to a new place (or Alt+← / Alt+→ on the keyboard) — the order is saved for you only, and «استعادة الترتيب» puts it back. Excel files keep their fixed order.')

MODULE = {
    'key': 'stock_audit', 'group': 'inventory', 'icon': '🔎',
    'brief': T('فحوص تلقائية على كل حركة مخزون في SOFTECH تطلّع الحركات اللي محتاجة مراجعة.',
               'Automatic checks on every SOFTECH stock movement that bring up the ones needing review.'),
    'title': T('تدقيق حركات المخزون', 'Stock transactions audit'),
    'summary': T(
        'فحوص ثابتة تعمل تلقائياً على كل حركات المخزون في SOFTECH (بيع، مرتجع، شراء، تحويل، تسوية) لكل الفروع، '
        'وتحل محل ملف Power Query القديم. كل ساعتين تُقرأ آخر 3 أيام من SOFTECH (قراءة فقط) ثم تعمل الفحوص: '
        'البيع بأقل من التكلفة (بعد خصم الضريبة من السعر)، المستندات المتطابقة المكررة، اختلاف سعر نفس الصنف داخل '
        'فاتورة واحدة، تذبذب تكلفة الشراء من نفس المورد، تسويات الجرد والهالك الكبيرة أو المتكررة، التسوية التي لا '
        'تطابق نتيجة الجرد، النفاد المتكرر للأدوية، المرتجعات بدون فاتورة أو أكثر من المباع، والإدخال خارج مواعيد الفرع. كل ملاحظة تذكر الفرع والصنف والمستند والموظف والقيمة، '
        'وتمر بمراجعة: مفتوحة ← تمت المراجعة / تجاهل / تصعيد. الحدود (النسب والمبالغ) يضبطها المدير والجودة للسلسلة كلها '
        'ولأي فرع على حدة. النظام لا يكتب في SOFTECH أبداً.',
        'Fixed checks that run automatically on every SOFTECH stock movement (sale, return, purchase, transfer, '
        'adjustment) in every branch, replacing the old Power Query workbook. Every two hours the last 3 days are read '
        'from SOFTECH (read only), then the checks run: sales below cost (VAT removed from the price first), identical '
        'duplicate documents, two prices for one item on the same invoice, purchase cost swings from the same supplier, '
        'large or repeated count and write-off adjustments, adjustments that do not match the count result, frequent '
        'stock-outs of medicines, returns with no invoice or above what was sold, and entries outside branch hours. Each finding names the branch, item, document, employee and value, and goes through review: '
        'open → reviewed / dismissed / escalated. The thresholds (percentages and amounts) are set by admin and quality '
        'for the whole chain and for any single branch. The system never writes to SOFTECH.'),
    'workflows': [{
        'key': 'finding',
        'title': T('دورة مراجعة الملاحظة', 'Finding review life cycle'),
        'model': 'stock_audit.StockAuditFinding', 'field': 'status',
        'transitions': 'apps.stock_audit.models.StockAuditFinding.TRANSITIONS',
        'intro': T('إعادة تشغيل الفحوص لا تغيّر حالة المراجعة. الملاحظة المتجاهلة تُفتح تلقائياً فقط إذا زادت قيمتها أكثر من 50%. '
                   'إغلاق جرد «📋 مهمة + جرد مستهدف» بأصناف كلها مطابقة ينقلها إلى «تمت المراجعة».',
                   'Re-running the checks never changes a review status. A dismissed finding reopens by itself only if its value grows by more than 50%. '
                   'Closing a "📋 Task + targeted count" count where every item matched moves it to "Reviewed".'),
        'states': [
            {'key': 'open', 'label': T('مفتوح', 'Open'),
             'desc': T('ملاحظة جديدة لم يراجعها أحد بعد.', 'A new finding nobody has reviewed yet.'),
             'next': ['reviewed', 'dismissed', 'escalated']},
            {'key': 'escalated', 'label': T('تم التصعيد', 'Escalated'),
             'desc': T('تحتاج قراراً أعلى أو تحقيقاً (مع سبب مكتوب).', 'Needs a higher decision or an investigation (with a written reason).'),
             'next': ['reviewed', 'dismissed']},
            {'key': 'reviewed', 'label': T('تمت المراجعة', 'Reviewed'),
             'desc': T('رُوجعت واتُّخذ ما يلزم. يمكن إعادة فتحها مع سبب.', 'Checked and handled. It can be reopened with a reason.'),
             'next': ['open']},
            {'key': 'dismissed', 'label': T('تم التجاهل', 'Dismissed'),
             'desc': T('ليست مشكلة (مثلاً تعاقد معروف) — مع سبب مكتوب.', 'Not a problem (for example a known contract) — with a written reason.'),
             'next': ['open']},
        ],
    }],
    'journeys': [
        {'key': 'daily_review', 'shell': 'desktop',
         'title': T('مراجعة يومية لملاحظات المخزون', 'Daily review of stock findings'),
         'summary': T('من الملخص إلى الملاحظة، ثم المراجعة والتصدير.', 'From the summary to the finding, then review and export.'),
         'steps': [
            {'screen': 'stock_audit.main', 'target': 'stock-audit-main-cards', 'perm': 'stock_audit',
             'label': T('📊 ملخص', '📊 Summary'),
             'text': T('ابدأ بالبطاقات: عدد الملاحظات المفتوحة والحرجة وقيمتها لكل فحص.',
                       'Start with the cards: open and critical findings and their value per check.')},
            {'screen': 'stock_audit.main', 'target': 'stock-audit-main-matrix', 'perm': 'stock_audit',
             'label': T('الفرع × الفحص', 'Branch × check'),
             'text': T('اضغط أي رقم لتفتح ملاحظات هذا الفحص في هذا الفرع.', 'Click any number to open that check’s findings for that branch.')},
            {'screen': 'stock_audit.main', 'target': 'stock-audit-main-grid', 'perm': 'stock_audit',
             'label': T('قائمة الملاحظات', 'Findings list'),
             'text': T('اضغط السطر (أو Enter) لترى الرسالة والسطور الأصلية من SOFTECH.', 'Click the row (or Enter) to see the message and the original SOFTECH lines.')},
            {'screen': 'stock_audit.main', 'target': 'stock-audit-main-review', 'perm': 'stock_audit',
             'label': T('✔ تمت المراجعة', '✔ Reviewed'),
             'text': T('سجّل قرارك على الملاحظة. التجاهل والتصعيد يحتاجان ملاحظة مكتوبة.', 'Record your decision. Dismiss and escalate need a written note.'),
             'open_hint': T('افتح أي ملاحظة من القائمة.', 'Open any finding from the list.')},
            {'screen': 'stock_audit.main', 'target': 'stock-audit-main-export', 'perm': 'stock_audit',
             'label': T('⬇️ تصدير Excel', '⬇️ Export Excel'),
             'text': T('ينزّل الملاحظات بالفلاتر الحالية للمتابعة مع الفرع.', 'Downloads the findings with the current filters to follow up with the branch.')},
         ]},
    ],
    'flows': [
        {
            'key': 'overview',
            'title': T('جولة في تدقيق حركات المخزون', 'A tour of the stock transactions audit'),
            'summary': T('النظام بيفحص حركات المخزون كل يوم ويطلّع الملاحظات؛ إنت بتراجعها وتقفلها.',
                         'The system checks stock movements every day and raises findings; you review and close them.'),
            'roles': ['admin', 'supervisor', 'quality_manager'],
            'steps': [
                {'target': 'nav-stock-audit', 'nav': '/stock-audit',
                 'text': T('«المخزون» ← «تدقيق حركات المخزون».', '"Inventory" → "Stock transactions audit".'),
                 'more': T('الشاشة دي بتقرا حركات المخزون من SOFTECH وبتطبّق عليها فحوص ثابتة (بيع تحت التكلفة، تكرار، تسويات، بعد مواعيد العمل…).\n'
                           '• قراءة بس: مفيش أي حاجة بتتكتب في SOFTECH من هنا.',
                           'This screen reads stock movements from SOFTECH and applies fixed checks to them (sales below cost, duplicates, adjustments, after-hours entries…).\n'
                           '• Read-only: nothing is written to SOFTECH from here.')},
                {'target': 'stock-audit-main-filters', 'route': '/stock-audit',
                 'text': T('اختار الفترة، وعلّم فرعاً أو أكثر وحالة أو أكثر.', 'Choose the period and tick one or more branches and statuses.'),
                 'more': T('ابدأ بحالتي «مفتوح» و«تم التصعيد» (المعلّمين من الأول) عشان تشوف الملاحظات اللي لسه محدش راجعها.\n'
                           '• مدير الفرع بيشوف فرعه بس.',
                           'Start with the "Open" and "Escalated" statuses (ticked by default) to see findings nobody has reviewed yet.\n'
                           '• A branch manager sees their own branch only.')},
                {'target': 'stock-audit-main-cards', 'route': '/stock-audit',
                 'text': T('بطاقة لكل فحص بعدد ملاحظاته.', 'One card per check with its number of findings.'),
                 'more': T('دوس على بطاقة عشان تفلتر القايمة على الفحص ده بس.\n'
                           '• وجدول «الفرع × الفحص» تحتها بيوريك أنهي فرع فيه أكتر ملاحظات.',
                           'Click a card to filter the list to that check only.\n'
                           '• The "Branch × check" table below shows which branch has the most findings.')},
                {'target': 'stock-audit-main-grid', 'route': '/stock-audit',
                 'text': T('قائمة الملاحظات: الصنف والمستند والمبلغ والسبب.', 'The findings list: item, document, amount and reason.'),
                 'more': T('كل سطر ملاحظة واحدة بالمستند بتاعها في SOFTECH، عشان ترجع له وتتأكد.\n'
                           '• الأسهم والمسافة وEnter بيشتغلوا في الجدول للاختيار السريع.',
                           'Each row is one finding with its SOFTECH document, so you can look it up and confirm.\n'
                           '• Arrow keys, Space and Enter work in the grid for quick selection.')},
                {'target': 'stock-audit-main-review', 'route': '/stock-audit',
                 'text': T('راجع أو تجاهل أو صعّد.', 'Review, dismiss or escalate.'),
                 'more': T('«تمت المراجعة» لما الحركة سليمة أو اتصلحت، «تجاهل» لما الفحص مش منطبق، و«تصعيد» لما محتاجة مدير.\n'
                           '• كل قرار بيتسجّل باسمك ووقته.',
                           '"Reviewed" when the movement is fine or was corrected, "Dismiss" when the check does not apply, and "Escalate" when a manager is needed.\n'
                           '• Every decision is recorded with your name and the time.')},
                {'target': 'stock-audit-main-export', 'route': '/stock-audit',
                 'text': T('صدّر الملاحظات لـ Excel.', 'Export the findings to Excel.'),
                 'more': T('الملف بيطلع بنفس الفلاتر اللي إنت مختارها، بأسماء الفروع كاملة.\n'
                           '• مفيد للاجتماع الأسبوعي مع مديري الفروع.',
                           'The file follows the filters you have chosen, with full branch names.\n'
                           '• Useful for the weekly meeting with branch managers.')},
            ],
        },
    ],
}

SCREENS = [
    {
        'key': 'stock_audit.main',
        'routes': ['/stock-audit'],
        'title': T('تدقيق حركات المخزون', 'Stock transactions audit'),
        'summary': T('ملاحظات تسعة فحوص ثابتة على حركات SOFTECH، مع المراجعة والحدود وصلاحيات مديري الفروع.',
                     'Findings from nine fixed checks on SOFTECH movements, with review, thresholds and branch-manager access.'),
        'audience': T('الإدارة والمشرفون والجودة لكل الفروع، ومديرو الفروع المسموح لهم بالاسم لفروعهم فقط.',
                      'Admin, supervisors and quality for every branch, and named branch managers for their own branches only.'),
        'tabs': [
            {'key': 'summary', 'title': T('📊 ملخص', '📊 Summary'),
             'body': T('لكل فحص: الملاحظات المفتوحة والحرجة وقيمتها، والإجمالي مقارنة بالفترة السابقة بنفس الطول. '
                       'تحتها جدول الفروع × الفحوص — اضغط أي رقم لتفتح الملاحظات مفلترة.',
                       'For each check: open and critical findings and their value, and the total against the previous period of the same length. '
                       'Below it, a branches × checks table — click any number to open the findings already filtered.')},
            {'key': 'sales', 'title': T('🧾 المبيعات والأسعار', '🧾 Sales & prices'),
             'body': T('الفحص 1 بيع بأقل من التكلفة: سعر البيع بعد خصم الضريبة أقل من تكلفة الصنف بنسبة وقيمة أكبر من الحد '
                       '(عملاء الهدايا المجانية والتعاقدات مستبعدون). الفحص 2 مستندات متطابقة: مستندان لنفس العميل بنفس الأصناف '
                       'والكميات والأسعار خلال 20 دقيقة، إلا إذا رُدّت إحداهما بمرتجع. الفحص 3 سعران مختلفان لنفس الصنف في فاتورة واحدة. '
                       'الفحص 4 تكلفة شراء الصنف من نفس المورد تغيّرت أكثر من 20% عن آخر شراء خلال 90 يوماً (سطور البونص '
                       'المجاني وموردو بدل الروشتة مستبعدون).',
                       'Check 1, sales below cost: the sale price net of VAT is below the item cost by more than the threshold percentage and amount '
                       '(free-pack and contract customers are excluded). Check 2, identical documents: two documents for the same customer with the same '
                       'items, quantities and prices within 20 minutes, unless one was returned. Check 3: two prices for the same item on one invoice. '
                       'Check 4: the purchase cost of an item from the same supplier moved more than 20% from its last purchase within '
                       '90 days (free-goods lines and the prescription-replacement suppliers are excluded).')},
            {'key': 'adjustments', 'title': T('⚖️ تسويات المخزون', '⚖️ Stock adjustments'),
             'body': T('الفحص 5: أي فائض أو عجز جرد أو صرف هالك بقيمة 500 ج.م أو أكثر بالتكلفة، أو 3 تسويات أو أكثر لنفس الصنف '
                       'خلال 30 يوماً. الفحص 11: فائض أو عجز أُدخل خلال 48 ساعة من جرد شمل الصنف ولا يساوي فرق الجرد '
                       '(إدخال فرق الجرد نفسه طبيعي). تحتها ترتيب كل المستخدمين بعدد وقيمة تسوياتهم في الفترة (بدون حد).',
                       'Check 5: any count surplus, deficit or write-off worth 500 EGP or more at cost, or 3 or more adjustments of the same item '
                       'within 30 days. Check 11: a surplus or deficit entered within 48 hours of a count that covered the item and not equal '
                       'to the counted difference (posting the counted difference itself is normal). Below it, every user ranked by the '
                       'number and value of their adjustments in the period (no threshold).')},
            {'key': 'availability', 'title': T('📦 توافر المخزون', '📦 Stock availability'),
             'body': T('الفحص 6: دواء وصل رصيده صفر 3 مرات أو أكثر خلال 30 يوماً ومعدل بيعه شهرياً 1 أو أكثر — إشارة لتعديل '
                       'حد الطلب أو التوريد. الفائض (الفحص 7) موجود في لوحة المخزون، تبويب «📦 الفائض».',
                       'Check 6: a medicine whose stock hit zero 3 or more times in 30 days and sells 1 or more a month — a sign '
                       'to adjust the reorder level or supply. Overstock (check 7) is on the inventory dashboard, "📦 Overstock" tab.')},
            {'key': 'returns', 'title': T('↩️ المرتجعات', '↩️ Returns'),
             'body': T('الفحص 10: مرتجع بدون رقم فاتورة بيع، أو لصنف غير موجود في الفاتورة المذكورة، أو مرتجع أكثر من المباع '
                       'في الفاتورة (محسوب على كل المرتجعات السابقة عليها — حرج). الفواتير الأقدم من سنة لا تُفحص.',
                       'Check 10: a return with no sale invoice number, or for an item not on the stated invoice, or more returned than '
                       'sold on that invoice (counting every earlier return on it — critical). Invoices older than a year are not checked.')},
            {'key': 'timing', 'title': T('🕘 مواعيد الإدخال', '🕘 Entry times'),
             'body': T('الفحص 9: مستند أُدخل خارج مواعيد عمل فرعه بأكثر من 30 دقيقة (ملاحظة واحدة لكل مستند؛ تنبيه بعد ساعتين). '
                       'المواعيد تُضبط لكل فرع من الإعدادات ← الفروع، ويمكن أن تنطبق فترة على مستندات معينة فقط '
                       '(مثل الكول سنتر في الرئيسي حتى منتصف الليل). الفروع التي تعمل 24 ساعة لا تُفحص.',
                       'Check 9: a document entered more than 30 minutes outside its branch\'s working hours (one finding per document; '
                       'a warning after two hours). Hours are set per branch in Settings → branches, and a window can apply to some '
                       'document types only (like the HQ call center until midnight). Branches open 24 hours are not checked.')},
            {'key': 'discount_policy', 'title': T('💸 خصم فوق السياسة (غير معتمد)', '💸 Discount above policy (unvalidated)'),
             'body': T('الفحص 12 للمراجعة فقط: سطور بيع خصم العميل فيها أعلى من المسموح، والمسموح = الأعلى من سقف خصم الصنف '
                       'وخصم فئة العميل للقناة (يتسجل في الإعدادات زي 30:12) وخصم العميل نفسه. التعاقدات (10) والتبرعات (16) '
                       'والتعويضات (17) مستبعدة. الأرقام بتتحسب مباشرة ومش بتتحفظ، ومكتوب عليها «غير معتمد» لحد ما المالية تراجع '
                       '20 عينة في SOFTECH؛ الفحص نفسه متوقف لحد ما الإدارة تشغّله. مفيش أي تغيير في الخصومات.',
                       'Check 12, for review only: sale lines whose customer discount is above what is allowed, where allowed = the highest of '
                       'the item discount ceiling, the customer-class discount for the channel (set in settings like 30:12) and the customer\'s own '
                       'discount. Contracts (10), donations (16) and compensations (17) are excluded. The numbers are computed live, not stored, '
                       'and marked "unvalidated" until finance checks 20 samples in SOFTECH; the check itself stays off until management switches '
                       'it on. No discount is changed.')},
            {'key': 'settings', 'title': T('⚙️ الإعدادات', '⚙️ Settings'),
             'body': T('حدود كل فحص للسلسلة كلها، وحدود خاصة لأي فرع (الخانة الفارغة = كالعام). التعديل للمدير والجودة، '
                       'وكل تغيير يُسجّل قبل وبعد. المدير فقط يمنح أو يسحب صلاحية مديري الفروع بالاسم.',
                       'Each check’s thresholds for the whole chain, and special values for any branch (an empty field = same as the chain). '
                       'Admin and quality edit them, and every change is logged before and after. Only admin grants or removes named branch managers.')},
        ],
        'tips': [
            T('علّم الملاحظات بالمربع أو مسافة، وShift+نقر (أو Shift+↑/↓) يعلّم مدى كامل، والمربع في العنوان يعلّم كل الصفحة. شريط القرار و«📋 مهمة + جرد للمحددة» تحت الجدول. الملاحظة اللي اتنقلت بتفضل باهتة مكانها، واللي اتعذّر عليها القرار بتفضل معلّمة ومعاها السبب تحتها؛ تغيير الفلتر أو الصفحة بيفك التحديد.', 'Tick findings with the box or Space; Shift+click (or Shift+↑/↓) ticks a range and the header box ticks the page. The decision bar and "📋 Task + count for selected" sit under the table. A finding that moved stays in place, faded; a refused one stays ticked with its reason underneath; changing the filter or the page clears the ticks.'),
            _COLUMN_DRAG_TIP,
            T('القيم بالتكلفة قبل الضريبة. سعر البيع في SOFTECH يشمل الضريبة، فيُخصم قبل المقارنة.',
              'Values are at cost before VAT. The SOFTECH sale price includes VAT, so it is removed before comparing.'),
            T('تكرار نفس السطر داخل فاتورة واحدة متوقف افتراضياً: هو طريقة SOFTECH في حفظ الصنف الممسوح وحدة وحدة.',
              'The same line repeated inside one invoice is off by default: it is how SOFTECH saves an item scanned one unit at a time.'),
            T('📋 جنب حالة الملاحظة = عليها مهمة مفتوحة. افتح الملاحظة لترى رقم المهمة والمسؤول ورابط جلسة الجرد.',
              '📋 next to a finding’s status = it has an open task. Open the finding to see the task number, its owner and the count session link.'),
            T('الملاحظة تبقى على حالتها بعد كل تشغيل؛ زيادة قيمة المتجاهلة أكثر من 50% تعيد فتحها مع ملاحظة.',
              'A finding keeps its status after every run; a dismissed one whose value grows by over 50% is reopened with a note.'),
            T('عمود «القناة / الحساب» = قناة البيع (نقدي، Delivery، تعاقدات…) وتحتها حساب SOFTECH (نقابة، تعاقد، Walk-In). '
              'عمود «العميل (PIC)» = اسم العميل وكود الـPIC من الفاتورة؛ «بدون PIC» = فاتورة على الحساب بس.',
              'The «Channel / account» column = the sales channel (cash, delivery, contracts…) with the SOFTECH account under it '
              '(a union, a contract, Walk-In). «Customer (PIC)» = the customer name and PIC from the invoice; "no PIC" = the invoice is on the account only.'),
            T('كل الجداول (الملخص، الملاحظات، السطور الأصلية، التسويات حسب المستخدم، مديرو الفروع) بتترتب بالضغط على عنوان العمود، وتقدر توسّع العمود بسحب حافته.',
              'Every table (summary, findings, original lines, adjustments by user, branch managers) sorts by clicking a column header; drag a header edge to widen the column.'),
        ],
        'related': ['stockcount.sessions', 'batches.main'],
        'tour': [
            {'target': 'stock-audit-main-tabs', 'label': T('📊 ملخص · 🧾 المبيعات · ⚖️ التسويات', '📊 Summary · 🧾 Sales · ⚖️ Adjustments'),
             'text': T('سبع تبويبات: الملخص، المبيعات، التسويات، توافر المخزون، المرتجعات، مواعيد الإدخال، والإعدادات.',
                       'Seven tabs: summary, sales, adjustments, availability, returns, entry times, and settings.')},
            {'target': 'stock-audit-main-refresh', 'label': T('🔄 تحديث الآن', '🔄 Refresh now'),
             'text': T('يقرأ آخر 3 أيام من SOFTECH الآن ويعيد تشغيل الفحوص بدل انتظار الدورة كل ساعتين. قراءة فقط.',
                       'Reads the last 3 days from SOFTECH now and re-runs the checks instead of waiting for the 2-hour cycle. Read only.'),
             'warn': T('يحمّل على سيرفر SOFTECH الرئيسي لدقيقة تقريباً — استخدمه عند الحاجة فقط.',
                       'It loads the SOFTECH HQ server for about a minute — use it only when needed.'),
             'open_hint': T('للإدارة والمشرفين والجودة.', 'Admin, supervisors and quality.')},
            {'target': 'stock-audit-main-filters', 'label': T('من · إلى · الفرع · الحالة', 'From · To · Branch · Status'),
             'text': T('حدد الفترة، وعلّم فرعاً أو حالة أو خطورة أو أكثر، أو ابحث بكود الصنف أو اسمه أو رقم المستند.',
                       'Set the period, tick one or more branches, statuses or severities, or search by item code, name or document number.'),
             'more': T('كل فلتر قائمة تعلّم فيها أكثر من اختيار — مثلاً فرعين أو «حرج» و«تنبيه» معاً.\n• لا شىء معلّم = الكل.\n• الحالة بتبدأ على «مفتوح» و«تم التصعيد».\n• التصدير بيمشي بنفس الفلاتر.',
                       'Each filter is a list where you tick several choices — e.g. two branches, or "Critical" and "Warning" together.\n• Nothing ticked = all.\n• Status starts on "Open" and "Escalated".\n• The export follows the same filters.')},
            {'target': 'stock-audit-main-cards', 'label': T('بطاقات الفحوص', 'Check cards'),
             'text': T('المفتوح والحرج وقيمته لكل فحص. اضغط البطاقة لتفتح ملاحظاتها.', 'Open, critical and their value per check. Click a card to open its findings.'),
             'open_hint': T('تبويب «📊 ملخص».', 'The "📊 Summary" tab.')},
            {'target': 'stock-audit-main-matrix', 'label': T('الفرع × الفحص', 'Branch × check'),
             'text': T('أين تتركز الملاحظات المفتوحة، مرتبة بالقيمة.', 'Where the open findings are, sorted by value.'),
             'open_hint': T('تبويب «📊 ملخص».', 'The "📊 Summary" tab.')},
            {'target': 'stock-audit-main-rules', 'label': T('كل الفحوص', 'All checks'),
             'text': T('اختر فحصاً واحداً أو اعرضها كلها.', 'Pick one check or show them all.'),
             'open_hint': T('تبويب «🧾 المبيعات والأسعار».', 'The "🧾 Sales & prices" tab.')},
            {'target': 'stock-audit-main-channel', 'label': T('قناة البيع', 'Sales channel'),
             'text': T('يحصر الملاحظات في قناة أو أكثر: نقدي، Delivery، تعاقدات، عميل دائم… علّم أكثر من قناة معاً.',
                       'Limits the findings to one or more channels: cash, delivery, contracts, regular customer… Tick several together.'),
             'when': T('مثلاً «تعاقدات / آجل» عشان تشوف البيع بأقل من التكلفة على التعاقدات بس.',
                       'For example «تعاقدات / آجل» to see below-cost sales on contracts only.')},
            {'target': 'stock-audit-main-grid', 'label': T('قائمة الملاحظات', 'Findings list'),
             'text': T('↑↓ للتنقل، Space للتحديد، Enter لفتح التفاصيل والسطور الأصلية.', '↑↓ to move, Space to tick, Enter to open the details and original lines.'),
             'when': T('اضغط عنوان أي عمود للترتيب به، ومرة تانية يعكس الاتجاه. الترتيب على كل الملاحظات مش الصفحة الظاهرة بس، والتصدير بيطلع بنفس الترتيب.',
                       'Click any column header to sort by it; click again to reverse. Sorting covers every finding, not just the page shown, and the export keeps the same order.')},
            {'target': 'stock-audit-main-review', 'label': T('✔ تمت المراجعة · تجاهل · ⬆ تصعيد', '✔ Reviewed · Dismiss · ⬆ Escalate'),
             'text': T('سجّل قرارك. التجاهل والتصعيد وإعادة الفتح تحتاج ملاحظة مكتوبة.', 'Record your decision. Dismiss, escalate and reopen need a written note.'),
             'open_hint': T('افتح ملاحظة من القائمة.', 'Open a finding from the list.')},
            {'target': 'stock-audit-main-task', 'label': T('📋 مهمة + جرد مستهدف', '📋 Task + targeted count'),
             'text': T('يعمل مهمة لمدير الفرع (أو صيدلي الفرع) وجلسة جرد فيها أصناف الملاحظة بس. إغلاق الجرد يقفل الملاحظة بنتيجته.',
                       'Makes a task for the branch manager (or branch pharmacist) and a count of just this finding’s items. Closing the count settles it.'),
             'when': T('لما الملاحظة محتاجة حد في الفرع يعدّ الصنف فعلاً قبل القرار.',
                       'When the finding needs someone at the branch to actually count the item before deciding.'),
             'more': T('• كل الأصناف مطابقة ← الملاحظة «تمت المراجعة». فيه فرق ← تفضل مفتوحة والفرق مكتوب عليها.\n'
                       '• مهمة مفتوحة واحدة بس لكل ملاحظة — الضغط تاني يرجّع نفس المهمة. إلغاء المهمة يسمح بمهمة جديدة.\n'
                       '• الجرد بيتعمل من شاشة جرد المخزون (لقطة ثم عد ثم إغلاق). مفيش أي كتابة في SOFTECH.',
                       '• Every item matched → the finding becomes "Reviewed". A difference → it stays open with the difference written on it.\n'
                       '• Only one open task per finding — pressing again returns the same task. Cancelling the task allows a new one.\n'
                       '• The count is done on the stock count screen (snapshot, count, close). Nothing is written to SOFTECH.'),
             'open_hint': T('افتح ملاحظة مفتوحة أو مصعّدة من القائمة.', 'Open an open or escalated finding from the list.')},
            {'target': 'stock-audit-main-bulk-task', 'label': T('📋 مهمة + جرد للمحددة', '📋 Task + count for selected'),
             'text': T('مهمة لكل ملاحظة محددة وجرد واحد لكل فرع. اللي ليها مهمة مفتوحة بتتساب.',
                       'A task per selected finding and one count per branch. Findings that already have an open task are skipped.'),
             'open_hint': T('حدد ملاحظات مفتوحة (حتى 100 في المرة).', 'Tick open findings (up to 100 at a time).')},
            {'target': 'stock-audit-main-bulk', 'label': T('محددة', 'Selected'),
             'text': T('نفس القرار والملاحظة لكل الملاحظات المحددة مرة واحدة.', 'The same decision and note for all selected findings at once.'),
             'open_hint': T('حدد سطراً أو أكثر؛ الشريط يظهر تحت الجدول.', 'Tick one or more rows; the bar shows under the table.')},
            {'target': 'stock-audit-main-export', 'label': T('⬇️ تصدير Excel', '⬇️ Export Excel'),
             'text': T('ينزّل الملاحظات بالفلاتر الحالية (بأسماء الفروع).', 'Downloads the findings with the current filters (with branch names).'),
             'more': T('الملف بيتجهّز في الخلفية بشريط تقدّم وبينزل لوحده — تقدر تكمّل شغلك.', 'The file is built in the background with a progress bar and downloads by itself — you can keep working.')},
            {'target': 'stock-audit-main-overstock', 'label': T('لوحة المخزون ← الفائض', 'Inventory → Overstock'),
             'text': T('الفائض والتغطية الزائدة تُتابع في لوحة المخزون، ولا تتكرر هنا.', 'Overstock and excess cover are followed on the inventory dashboard, not repeated here.'),
             'open_hint': T('تبويب «📦 توافر المخزون».', 'The "📦 Stock availability" tab.')},
            {'target': 'stock-audit-main-discount-banner', 'label': T('غير معتمد — للمراجعة فقط', 'Unvalidated — review only'),
             'text': T('الخصم فوق السياسة محسوب مباشرة ومش محفوظ، والفحص متوقف لحد ما المالية تراجع العينات.',
                       'The above-policy discount is computed live and not stored; the check stays off until finance reviews the samples.'),
             'when': T('راجع «عينات للمراجعة» في SOFTECH وسجّل خصم كل فئة في الإعدادات قبل التشغيل.',
                       'Check the "samples to check" in SOFTECH and enter each class discount in settings before switching it on.'),
             'warn': T('أرقام غير معتمدة — ماتحاسبش بيها موظف قبل مراجعة المالية. الشاشة دي مابتغيّرش أي خصم.',
                       'Unvalidated numbers — do not hold anyone to them before finance reviews. This screen changes no discount.'),
             'open_hint': T('تبويب «💸 خصم فوق السياسة».', 'The "💸 Discount above policy" tab.')},
            {'target': 'stock-audit-main-hours', 'label': T('الإعدادات ← الفروع', 'Settings → branches'),
             'text': T('مواعيد كل فرع تُضبط من الإعدادات. الفرع بلا مواعيد لا يُفحص.', 'Each branch’s hours are set in Settings. A branch with no hours is not checked.'),
             'open_hint': T('تبويب «🕘 مواعيد الإدخال».', 'The "🕘 Entry times" tab.')},
            {'target': 'stock-audit-main-ranking', 'label': T('التسويات حسب المستخدم', 'Adjustments by user'),
             'text': T('كل مستخدم بعدد تسوياته وقيمتها بالتكلفة في الفترة.', 'Each user with the number and cost value of their adjustments in the period.'),
             'open_hint': T('تبويب «⚖️ تسويات المخزون».', 'The "⚖️ Stock adjustments" tab.')},
            {'target': 'stock-audit-main-thresholds', 'label': T('حدود الفحوص', 'Check thresholds'),
             'text': T('حدود السلسلة كلها، وحدود خاصة لأي فرع. الخانة الفارغة في الفرع = كالعام.',
                       'Chain-wide thresholds, and special values for any branch. An empty branch field = same as the chain.'),
             'open_hint': T('تبويب «⚙️ الإعدادات».', 'The "⚙️ Settings" tab.')},
            {'target': 'stock-audit-main-save', 'label': T('حفظ الحدود العامة', 'Save chain thresholds'),
             'text': T('يحفظ الحدود ويطبقها من التشغيل القادم. يُسجّل التغيير قبل وبعد.', 'Saves the thresholds; they apply from the next run. The change is logged before and after.'),
             'warn': T('رفع الحد يُخفي ملاحظات حقيقية — غيّره بعد مراجعة النتائج.', 'Raising a threshold hides real findings — change it after reviewing the results.'),
             'open_hint': T('للمدير والجودة.', 'Admin and quality.')},
            {'target': 'stock-audit-main-access', 'label': T('مديرو الفروع المسموح لهم', 'Allowed branch managers'),
             'text': T('امنح موظفاً بالاسم صلاحية رؤية ومراجعة ملاحظات فرعه فقط.', 'Give a named employee access to see and review only their own branch’s findings.'),
             'open_hint': T('تبويب «⚙️ الإعدادات» — للمدير فقط.', 'The "⚙️ Settings" tab — admin only.')},
            {'target': 'stock-audit-main-access-revoke', 'label': T('سحب الصلاحية', 'Remove access'),
             'text': T('يوقف وصول مدير الفرع فوراً. يبقى سجل المنح والسحب.', 'Stops the branch manager’s access at once. The grant and removal stay on record.'),
             'open_hint': T('بجوار اسم مدير الفرع.', 'Next to the branch manager’s name.')},
        ],
        'hints': [
            {'target': 'stock-audit-main-branch-save', 'label': T('حفظ حدود الفرع', 'Save branch thresholds'),
             'text': T('يحفظ حدود مختلفة للفحص ده في الفرع المختار بس، وتتطبق من التشغيل الجاي. التغيير بيتسجّل قبل وبعد.',
                       'Saves different thresholds for this check in the chosen branch only; they apply from the next run. The change is logged before and after.'),
             'when': T('لما فرع طبيعته مختلفة (حجم أو قناة) وبيطلع ملاحظات كتير مش حقيقية بالحد العام.',
                       'When a branch is different (size or channel) and the chain threshold gives it many false findings.'),
             'warn': T('حد الفرع الأعلى بيخفي ملاحظات الفرع ده بس — راجع نتايجه الأول.', 'A higher branch threshold hides that branch’s findings only — review its results first.'),
             'open_hint': T('في الإعدادات: اختار فرع تحت الفحص. للمدير والجودة.', 'In Settings: pick a branch under the check. Admin and quality.')},
            {'target': 'stock-audit-main-branch-reset', 'label': T('رجوع للحدود العامة', 'Back to chain thresholds'),
             'text': T('يمسح حدود الفرع ده للفحص ده، فيرجع يتفحص بالحدود العامة من التشغيل الجاي. بيتسجّل في السجل.',
                       'Deletes this branch’s thresholds for this check, so it is checked with the chain thresholds from the next run. Logged.'),
             'open_hint': T('يظهر لما الفرع المختار ليه حدود خاصة.', 'Shows when the chosen branch has its own thresholds.')},
            {'target': 'stock-audit-main-access-grant', 'label': T('منح الصلاحية', 'Grant access'),
             'text': T('يدي الموظف ده صلاحية يشوف ملاحظات فرعه بس ويراجعها ويصدّرها — من غير ما يغيّر الحدود. بيتسجّل مين منح وإمتى.',
                       'Lets this employee see, review and export his own branch’s findings only — without changing thresholds. Who granted it and when is logged.'),
             'when': T('لمدير الفرع اللي عايزه يتابع ملاحظات فرعه بنفسه.', 'For a branch manager who should follow up his branch’s findings himself.'),
             'open_hint': T('ابحث عن الموظف بالاسم أو الكود (حرفين على الأقل). للإدارة.', 'Search the employee by name or code (2+ letters). Admin.')},
        ],
        'updated': '2026-12-18',
        'change_note': T('الأعمدة بقت تتحرك: اسحب عنوان العمود لمكان تاني (أو Alt+←/→) والترتيب بيتحفظ ليك؛ «استعادة الترتيب» يرجّعه للأصل.', 'Columns can now be moved: drag a header to a new place (or Alt+←/→); the order is saved for you, and «استعادة الترتيب» restores it.'),
    },
]
