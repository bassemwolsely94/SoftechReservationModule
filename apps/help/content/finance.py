from . import T

# grid wave 3 (2026-12-17): movable columns — same wording as purchasing._COLUMN_DRAG_TIP
_COLUMN_DRAG_TIP = T(
    'اسحب عنوان أي عمود في الجدول لمكان تاني (أو Alt+← / Alt+→ من الكيبورد) — الترتيب بيتحفظ ليك انت بس، و«استعادة الترتيب» يرجّعه للأصل. ملفات Excel بتفضل بترتيبها الثابت.',
    'Drag any column header in a table to a new place (or Alt+← / Alt+→ on the keyboard) — the order is saved for you only, and «استعادة الترتيب» puts it back. Excel files keep their fixed order.')

_SYNC = T('لو ظهرت «لا توجد بيانات» فالمزامنة المالية لم تُشغَّل لهذه الفترة — اطلب من المدير تشغيلها.', 'If "no data" shows, the finance sync has not run for this period — ask the admin to run it.')

_NOTE = T('شرح أوضح لكل زر في جولة «اعرض لي»', 'Clearer explanation of every button in the "Show me" tour')

MODULE = {
    'key': 'finance', 'group': 'finance', 'icon': '💹',
    'brief': T('لوحة المالية: الإيرادات والربح والمصروفات والتدفق النقدي وسداد الموردين.',
               'The finance board: revenue, profit, expenses, cash flow and supplier payments.'),
    'title': T('المالية', 'Finance'),
    'summary': T(
        'الذكاء المالي مبني على بيانات SOFTECH المحاسبية: لوحة قيادة (الإيرادات، الأرباح، المشتريات، المصروفات، التدفق النقدي، المخزون)، قائمة الأرباح والخسائر، '
        'التدفقات النقدية بطريقة الدفع، تحليل المصروفات، ودليل الحسابات. وأدوات تشغيلية: تخطيط الشيكات المؤجلة، تتبع المدفوعات الخارجية (انستاباي، فودافون كاش…)، '
        'مراجعة كشوف الحساب البنكية، ومطابقة سداد فواتير الموردين. ودفتر الأستاذ العام على دليل حسابات المالية نفسه: القيود واعتمادها وعكسها، ميزان المراجعة، كشف الحساب، والقوائم المالية. هذه الشاشات لا تكتب في SOFTECH.',
        'Financial intelligence built on SOFTECH accounting data: an executive dashboard (revenue, profit, purchases, expenses, cash flow, stock), the profit & loss statement, '
        'cash flows by payment method, expense analysis and the chart of accounts. And operational tools: post-dated cheque planning, external payment tracking (Instapay, Vodafone Cash…), '
        'bank statement review, and supplier invoice payment reconciliation. And the general ledger on the finance chart of accounts: journal entries with approval and reversal, trial balance, account statement and financial statements. These screens do not write to SOFTECH.'),
    'workflows': [{
        'key': 'gl_entry',
        'title': T('مراحل قيد اليومية', 'Journal entry stages'),
        'model': 'finance.LedgerEntry', 'field': 'status',
        'states': [
            {'key': 'draft', 'label': T('مسودة', 'Draft'), 'desc': T('اتسجل ولسه ممكن يتعدل أو يتمسح. مبيدخلش في الميزان ولا القوائم.', 'Saved and still editable or deletable. Not counted in the trial balance or statements.'), 'next': ['approved']},
            {'key': 'approved', 'label': T('معتمد', 'Approved'), 'desc': T('اتعمد وأخد رقم JV. مبيتعدلش؛ بيدخل في الميزان والقوائم.', 'Approved with a JV number. Never edited; counted in the trial balance and statements.'), 'next': ['reversed']},
            {'key': 'reversed', 'label': T('معكوس', 'Reversed'), 'desc': T('اتعمله قيد عكسي معتمد بالأطراف المقابلة، والاتنين بيلغوا بعض.', 'A reversing approved entry with the opposite sides was posted; the two cancel out.')},
        ],
    }],
    'journeys': [
        {'key': 'monthly_review', 'shell': 'desktop',
         'title': T('مراجعة الشهر: من المؤشرات إلى التفاصيل', 'Month review: from KPIs to details'),
         'summary': T('اختر الشهر، اقرأ المؤشرات والفروع، ثم انزل للأرباح والخسائر والمصروفات والتدفق النقدي.',
                      'Pick the month, read the KPIs and branches, then drill into P&L, expenses and cash flow.'),
         'steps': [
            {'screen': 'finance.dashboard', 'target': 'finance-dashboard-period', 'perm': 'finance',
             'label': T('السنة والشهر', 'Year and month'),
             'text': T('ابدأ باختيار الشهر الذي تراجعه.', 'Start by picking the month you are reviewing.'),
             'when': T('كل الأرقام تحت تتغير مع الاختيار.', 'Every figure below follows this choice.')},
            {'screen': 'finance.dashboard', 'target': 'finance-dashboard-kpis', 'perm': 'finance',
             'label': T('المؤشرات المالية', 'Financial KPIs'),
             'text': T('صافي الإيرادات، الربح وهامشه، المشتريات، المصروفات، التدفق النقدي.', 'Net revenue, profit and margin, purchases, expenses, cash flow.'),
             'when': T('رقم غير طبيعي؟ انزل للتفاصيل في الخطوات التالية.', 'A figure looks odd? Drill into it in the next steps.')},
            {'screen': 'finance.dashboard', 'target': 'finance-dashboard-branches', 'perm': 'finance',
             'label': T('تفصيل الفروع', 'Branch breakdown'),
             'text': T('قارن الفروع: الهامش الأحمر أقل من 10%.', 'Compare branches: a red margin is under 10%.'),
             'open_hint': T('يظهر لما يكون للشهر بيانات فروع.', 'Shown when the month has branch data.')},
            {'screen': 'finance.pnl', 'target': 'finance-pnl-period', 'perm': 'finance',
             'label': T('السنة والشهر', 'Year and month'),
             'text': T('اختر نفس الشهر في قائمة الأرباح والخسائر.', 'Pick the same month in the profit & loss.'),
             'when': T('الاختيار هنا مستقل عن لوحة القيادة.', 'This choice is separate from the dashboard.')},
            {'screen': 'finance.pnl', 'target': 'finance-pnl-statement', 'perm': 'finance',
             'label': T('قائمة الأرباح والخسائر', 'P&L statement'),
             'text': T('اقرأها من فوق لتحت: الإيرادات ← التكلفة ← إجمالي الربح ← المصروفات ← صافي الربح.', 'Read it top-down: revenue → cost → gross profit → expenses → net profit.'),
             'when': T('المصروفات عالية؟ افتح «المصروفات».', 'Expenses high? Open "Expenses".')},
            {'screen': 'finance.expenses', 'target': 'finance-expenses-categories', 'perm': 'finance',
             'label': T('التوزيع بالفئة الرئيسية', 'Breakdown by main category'),
             'text': T('اضغط الفئة الأكبر لتصفية السجلات عليها.', 'Click the largest category to filter the records to it.'),
             'when': T('اضغطها تاني لإلغاء التصفية.', 'Click it again to clear the filter.')},
            {'screen': 'finance.expenses', 'target': 'finance-expenses-table', 'perm': 'finance',
             'label': T('تفاصيل المصروفات', 'Expense details'),
             'text': T('كل مصروف بتاريخه وبيانه ومركز التكلفة والفرع.', 'Each expense with its date, description, cost center and branch.')},
            {'screen': 'finance.cash', 'target': 'finance-cash-kpis', 'perm': 'finance',
             'label': T('أقل رصيد متوقع', 'Lowest projected balance'),
             'text': T('اختم بالنقدية لـ 13 أسبوع: هل فيه أسبوع الرصيد فيه تحت الصفر؟', 'Finish with the 13-week cash view: does any week go below zero?'),
             'when': T('أدخل رصيد النقدية الافتتاحي الأسبوعي أولاً.', 'Enter the weekly opening cash balance first.')},
         ]},
        {'key': 'cheque_plan', 'shell': 'desktop', 'roles': ['admin', 'purchasing', 'pharmacist'],
         'title': T('خطة شيكات: من الإنشاء إلى الصرف', 'Cheque plan: from creation to clearing'),
         'summary': T('أنشئ جدول شيكات مؤجلة، عاينه، فعّله، ثم سجّل حالة كل شيك حتى الصرف.',
                      'Create a post-dated cheque schedule, preview it, activate it, then record each cheque until it clears.'),
         'steps': [
            {'screen': 'finance.cheques', 'target': 'finance-cheques-new', 'perm': 'cheques',
             'label': T('+ خطة جديدة', '+ New plan'),
             'text': T('يفتح نموذج خطة جديدة على اليسار.', 'Opens a new-plan form on the side.')},
            {'screen': 'finance.cheques', 'target': 'finance-cheques-form-schedule', 'perm': 'cheques',
             'label': T('جدول السداد', 'Payment schedule'),
             'text': T('الإجمالي وعدد الشيكات وتاريخ الأول والفترة بينها.', 'Total, number of cheques, first date and the interval.'),
             'open_hint': T('اضغط «+ خطة جديدة».', 'Press "+ New plan".')},
            {'screen': 'finance.cheques', 'target': 'finance-cheques-preview', 'perm': 'cheques',
             'label': T('📅 معاينة جدول الشيكات', '📅 Preview cheque schedule'),
             'text': T('يحسب التواريخ والمبالغ ويرحّل أي تاريخ يقع في إجازة. لا يحفظ شيئاً.', 'Works out dates and amounts and moves any holiday date. Saves nothing.'),
             'open_hint': T('داخل نموذج الخطة الجديدة.', 'Inside the new-plan form.')},
            {'screen': 'finance.cheques', 'target': 'finance-cheques-create', 'perm': 'cheques',
             'label': T('إنشاء الخطة', 'Create plan'),
             'text': T('يحفظ الخطة «مسودة» بشيكاتها.', 'Saves the plan as a "draft" with its cheques.'),
             'open_hint': T('داخل نموذج الخطة الجديدة.', 'Inside the new-plan form.')},
            {'screen': 'finance.cheques', 'target': 'finance-cheques-activate', 'perm': 'cheques',
             'label': T('✅ تفعيل الخطة', '✅ Activate plan'),
             'text': T('يجعل الخطة «نشطة» فتدخل مؤشرات الخزينة.', 'Makes the plan "active" so it counts in the treasury figures.'),
             'when': T('بعد مراجعة الجدول. يحتاج صلاحية «اعتماد».', 'After checking the schedule. Needs "approve" permission.'),
             'open_hint': T('افتح خطة «مسودة» من القائمة.', 'Open a "draft" plan from the list.')},
            {'screen': 'finance.cheques', 'target': 'finance-cheques-edit-cheque', 'perm': 'cheques',
             'label': T('تعديل', 'Edit'),
             'text': T('سجّل رقم الشيك وحالته: صادر ← مُقدَّم للبنك ← تمّ الصرف.', 'Record the cheque number and status: issued → presented → cleared.'),
             'open_hint': T('افتح خطة «نشطة» — الزر بجانب كل شيك غير مصروف.', 'Open an "active" plan — the button is beside each uncleared cheque.')},
            {'screen': 'finance.cheques', 'target': 'finance-cheques-save-cheque', 'perm': 'cheques',
             'label': T('حفظ', 'Save'),
             'text': T('يحفظ حالة الشيك. لما تُصرف كل الشيكات تكتمل الخطة تلقائياً.', 'Saves the cheque status. When all cheques clear, the plan completes by itself.'),
             'warn': T('«تمّ الصرف» نهائي ولا يُعدَّل بعده.', '"Cleared" is final and cannot be edited afterwards.'),
             'open_hint': T('اضغط «تعديل» على شيك.', 'Press "Edit" on a cheque.')},
         ]},
        {'key': 'payment_check', 'shell': 'desktop', 'roles': ['admin', 'purchasing'],
         'title': T('الدفعات الخارجية: تسجيل ثم مطابقة بالبنك', 'External payments: record then match to the bank'),
         'summary': T('سجّل دفعة انستاباي/فودافون كاش، أكّدها، ثم ارفع كشف البنك وطابقه وعالج الاستثناءات.',
                      'Record an Instapay/Vodafone Cash payment, confirm it, then upload the bank statement, match it and handle exceptions.'),
         'steps': [
            {'screen': 'finance.payments', 'target': 'finance-payments-new', 'perm': 'finance',
             'label': T('+ تسجيل دفعة', '+ Record payment'),
             'text': T('يفتح نموذج الدفعة: الطريقة والمبلغ والفرع والمرجع والإيصال.', 'Opens the payment form: method, amount, branch, reference and receipt.')},
            {'screen': 'finance.payments', 'target': 'finance-payments-new-save', 'perm': 'finance',
             'label': T('تسجيل الدفعة', 'Record payment'),
             'text': T('يحفظ الدفعة «في الانتظار».', 'Saves the payment as "pending".'),
             'open_hint': T('اضغط «+ تسجيل دفعة».', 'Press "+ Record payment".')},
            {'screen': 'finance.payments', 'target': 'finance-payments-confirm', 'perm': 'finance',
             'label': T('تأكيد ✓', 'Confirm ✓'),
             'text': T('بعد ما تتأكد إن الفلوس وصلت فعلاً، أكّد الدفعة.', 'Once you are sure the money really arrived, confirm the payment.'),
             'warn': T('بعد التأكيد لا تعديل ولا حذف.', 'No edits or deletion after confirming.'),
             'open_hint': T('يظهر على الدفعات «في الانتظار».', 'Shown on "pending" payments.')},
            {'screen': 'finance.payment_audit', 'target': 'finance-payment-audit-upload', 'perm': 'finance',
             'label': T('+ رفع كشف حساب', '+ Upload statement'),
             'text': T('ارفع كشف البنك (CSV أو Excel) للفترة.', 'Upload the bank statement (CSV or Excel) for the period.')},
            {'screen': 'finance.payment_audit', 'target': 'finance-payment-audit-run-matching', 'perm': 'finance',
             'label': T('تشغيل المطابقة', 'Run matching'),
             'text': T('يطابق سطور الكشف بالدفعات المسجّلة ويحسب نسبة المطابقة.', 'Matches statement lines to recorded payments and computes the match rate.'),
             'open_hint': T('تبويب «🏦 الكشوف البنكية»، على كشف حالته pending.', 'The "🏦 Bank statements" tab, on a pending statement.')},
            {'screen': 'finance.payment_audit', 'target': 'finance-payment-audit-handle', 'perm': 'finance',
             'label': T('معالجة', 'Handle'),
             'text': T('افتح الاستثناء: غير مسجّل، مكرر، فرع خاطئ، تباين في المبلغ…', 'Open the exception: unrecorded, duplicate, wrong branch, amount mismatch…'),
             'open_hint': T('تبويب «⚠️ الاستثناءات».', 'The "⚠️ Exceptions" tab.')},
            {'screen': 'finance.payment_audit', 'target': 'finance-payment-audit-resolve', 'perm': 'finance',
             'label': T('حل الاستثناء', 'Resolve'),
             'text': T('يغلق الاستثناء «تم الحل» باسمك.', 'Closes the exception as "resolved" under your name.'),
             'warn': T('نهائي — تأكد من السبب قبل الإغلاق.', 'Final — check the cause before closing it.'),
             'open_hint': T('اضغط «معالجة» على استثناء.', 'Press "Handle" on an exception.')},
         ]},
        {'key': 'supplier_settlement', 'shell': 'desktop', 'roles': ['admin', 'purchasing'],
         'title': T('سداد الموردين: مراجعة واعتماد المطابقات', 'Supplier payments: review and approve links'),
         'summary': T('حدد المورد والفترة، راجع مقترحات الربط بين السندات والفواتير، اعتمد الواضح، ثم صدّر غير المسدد للمالية.',
                      'Set the supplier and period, review voucher-to-invoice proposals, approve the clear ones, then export the unpaid for finance.'),
         'steps': [
            {'screen': 'finance.reconciliation', 'target': 'finance-reconciliation-filters', 'perm': 'finance',
             'label': T('الفلاتر', 'Filters'),
             'text': T('اختر المورد وتاريخ الفاتورة أو السند والقيمة.', 'Pick the supplier, invoice or voucher date, and value.'),
             'when': T('الفلاتر تنطبق على كل التبويبات والتصدير والإجراءات الجماعية.', 'Filters apply to every tab, export and bulk action.')},
            {'screen': 'finance.reconciliation', 'target': 'finance-reconciliation-confidence', 'perm': 'finance',
             'label': T('الثقة', 'Confidence'),
             'text': T('ابدأ بالثقة العالية، ثم المتوسطة والمنخفضة.', 'Start with high confidence, then medium and low.'),
             'open_hint': T('تبويب «المقترحات».', 'The "Proposals" tab.')},
            {'screen': 'finance.reconciliation', 'target': 'finance-reconciliation-row', 'perm': 'finance',
             'label': T('صف المقترح', 'Proposal row'),
             'text': T('افتح الصف: الفاتورة والسند والمرتجعات والدليل جنباً لجنب.', 'Open the row: invoice, voucher, returns and evidence side by side.'),
             'open_hint': T('في عرض «☰ جدول».', 'In the "☰ Table" view.')},
            {'screen': 'finance.reconciliation', 'target': 'finance-reconciliation-approve', 'perm': 'finance',
             'label': T('✓ اعتماد', '✓ Approve'),
             'text': T('ينشئ الربط في المرآة لدينا فقط ويخفّض «المتبقي».', 'Creates the link in our mirror only and lowers "remaining".'),
             'warn': T('اعتماد ربط خاطئ يُظهر الفاتورة مسددة وهي لا.', 'Approving a wrong link shows the invoice as paid when it is not.'),
             'open_hint': T('افتح صف مقترح بحالة «مقترحة».', 'Open a "proposed" row.')},
            {'screen': 'finance.reconciliation', 'target': 'finance-reconciliation-unpaid-export', 'perm': 'finance',
             'label': T('⬇ تصدير Excel للإدارة المالية', '⬇ Excel export for finance'),
             'text': T('ملف بالفواتير التي ما زال عليها رصيد بعد الربط.', 'A file of the invoices still carrying a balance after linking.'),
             'open_hint': T('تبويب «غير المسددة (للمالية)».', 'The "Unpaid (for finance)" tab.')},
         ]},
    ],

    'flows': [
        {
            'key': 'overview',
            'title': T('جولة في موديول المالية', 'A tour of the Finance module'),
            'summary': T('جزئين: «الذكاء المالي» للقراءة (لوحة القيادة، الأرباح والخسائر، التدفق النقدي، المصروفات، دليل الحسابات) — وأدوات التشغيل اليومي: الشيكات، المدفوعات الخارجية، مراجعة كشوف البنك، وسداد الموردين.',
                         'Two parts: "Financial intelligence" for reading (dashboard, profit & loss, cash flow, expenses, chart of accounts) — and the daily tools: cheques, external payments, bank statement review and supplier payments.'),
            'roles': ['admin', 'purchasing', 'pharmacist'],
            'steps': [
                {'target': 'nav-finance', 'nav': '/finance',
                 'text': T('نبدأ من «المالية» ← «الذكاء المالي».',
                           'Start at "Finance" → "Financial intelligence".'),
                 'more': T('كل أرقام الذكاء المالي بتتحسب في السيرفر من بيانات SOFTECH المحاسبية بعد المزامنة المالية — محدش بيكتب إجمالي بإيده، والشاشات دي مبتكتبش في SOFTECH.\n'
                           '• فوق الصفحة تبويبات: لوحة القيادة، الأرباح والخسائر، التدفق النقدي، المصروفات، دليل الحسابات.',
                           'Every financial intelligence figure is computed on the server from SOFTECH accounting data after the finance sync — nobody types a total, and these screens do not write to SOFTECH.\n'
                           '• At the top are tabs: Dashboard, Profit & loss, Cash flow, Expenses, Chart of accounts.')},
                {'target': 'finance-dashboard-period', 'route': '/finance/dashboard',
                 'text': T('لوحة القيادة: اختار السنة والشهر.',
                           'The dashboard: choose the year and month.'),
                 'more': T('الأرقام بتتحمّل لوحدها مع تغيير الشهر. لو الشهر ما اتزامنش هتظهر رسالة إن البيانات مش موجودة.\n'
                           '• لو ظهر «⚠ بيانات غير مكتملة» يبقى فيه مصادر لسه ما اتزامنتش للشهر ده.',
                           'Figures load by themselves when you change the month. If the month was not synced, a message says there is no data.\n'
                           '• "⚠ Incomplete data" means some sources are not synced yet for that month.')},
                {'target': 'finance-dashboard-kpis', 'route': '/finance/dashboard',
                 'text': T('المؤشرات: الإيرادات والأرباح والمشتريات والمصروفات والتدفق والمخزون.',
                           'The KPIs: revenue, profit, purchases, expenses, cash flow and stock.'),
                 'more': T('صورة سريعة للشهر لكل الفروع مع بعض. تحت كل رقم سطر صغير بيوضح الإجمالي أو الهامش.\n'
                           '• تحت الكروت: الاتجاه الشهري للسنة وتفصيل كل فرع.',
                           'A quick picture of the month for all branches together. Under each figure a small line shows the gross amount or the margin.\n'
                           '• Below the cards: the monthly trend for the year and a breakdown per branch.')},
                {'target': 'finance-pnl-statement', 'route': '/finance/pnl',
                 'text': T('«الأرباح والخسائر»: من الإيرادات لحد صافي الربح.',
                           '"Profit & loss": from revenue down to net profit.'),
                 'more': T('القائمة مرتبة زي أي قائمة دخل: الإيرادات ← تكلفة البضاعة ← إجمالي الربح ← المصروفات ← الربح التشغيلي وصافي الربح.\n'
                           '• الأرقام بين قوسين خصم (مرتجعات أو مصروفات).',
                           'The statement is ordered like any income statement: revenue → cost of goods → gross profit → expenses → operating and net profit.\n'
                           '• Figures in brackets are deductions (returns or expenses).')},
                {'target': 'finance-cash-kpis', 'route': '/finance/cash',
                 'text': T('«النقدية 13 أسبوع»: الداخل والخارج المتوقع كل أسبوع والرصيد.',
                           '"13-week cash": expected money in and out each week, and the balance.'),
                 'more': T('الداخل: مبيعات نقدي وتوصيل وتحصيل التعاقدات. الخارج: شيكات الموردين المؤجلة ومستحقاتهم ومشتريات جديدة ومصروفات ثابتة.\n'
                           '• الرصيد بثلاث حالات: متشائم وأساسي ومتفائل.',
                           'In: cash and delivery sales and contract collections. Out: post-dated supplier cheques, supplier payables, new purchases and fixed outflows.\n'
                           '• The balance in three cases: low, base and high.')},
                {'target': 'finance-expenses-mode', 'route': '/finance/expenses',
                 'text': T('«المصروفات»: بالشهر أو بنطاق تاريخ، وتقدر تدوس على أي فئة.',
                           '"Expenses": by month or by date range, and you can click any category.'),
                 'more': T('بتوري المصروفات حسب الفئة (رواتب، إيجارات، مرافق، صيانة، توصيل…) والتصنيف الفرعي والفرع، وتحت جدول بكل مصروف.\n'
                           '• اضغط على فئة في التوزيع عشان التفاصيل تتفلتر عليها.',
                           'It shows expenses by category (salaries, rent, utilities, maintenance, delivery…), sub-category and branch, with a table of every expense below.\n'
                           '• Click a category in the breakdown to filter the details to it.')},
                {'target': 'finance-coa-view', 'route': '/finance/coa',
                 'text': T('«دليل الحسابات»: دليل حسابات المالية نفسه كشجرة أو قائمة.',
                           '"Chart of accounts": the finance chart of accounts as a tree or a list.'),
                 'more': T('كود الحساب واسمه ومجموعته وطبيعته (مدين/دائن) وبند القائمة والرصيد حتى النهارده.\n'
                           '• اضغط الرصيد يفتح كشف الحساب.',
                           'Account code, name, group, nature (debit/credit), statement line and balance to date.\n'
                           '• Click the balance to open the account statement.')},
                {'target': 'finance-cheques-treasury', 'route': '/cheques',
                 'text': T('«تخطيط الشيكات»: الخطط النشطة والمتبقي والمستحق قريب والمتأخر.',
                           '"Cheque planning": active plans, outstanding, due soon and overdue.'),
                 'more': T('ننتقل لأدوات الشغل اليومي. هنا بتخطط سداد مورد أو التزام بشيكات مؤجلة.\n'
                           '• الكروت بتتحسب من الخطط: «شيكات متأخرة» بتحمرّ لو فيه شيك عدّى ميعاده ولسه ما اتصرفش.',
                           'Now to the daily tools. Here you plan paying a supplier or an obligation with post-dated cheques.\n'
                           '• The cards are computed from the plans: "Overdue cheques" turns red when a cheque is past due and not cleared.')},
                {'target': 'finance-cheques-new', 'route': '/cheques',
                 'text': T('«+ خطة جديدة»: الإجمالي وعدد الشيكات وتاريخ أول شيك والفترة.',
                           '"+ New plan": total, number of cheques, first date and interval.'),
                 'more': T('«📅 معاينة جدول الشيكات» بيوريك التواريخ والمبالغ قبل الحفظ؛ النظام بيقسم الإجمالي بالتساوي وبيرحّل أي تاريخ واقع في إجازة.\n'
                           '• «إنشاء الخطة» بيحفظها مسودة، و«✅ تفعيل الخطة» بيبدأ متابعتها.',
                           '"📅 Preview cheque schedule" shows dates and amounts before saving; the system splits the total evenly and moves any date that falls on a holiday.\n'
                           '• "Create plan" saves it as a draft, and "✅ Activate plan" starts tracking it.')},
                {'target': 'finance-payments-new', 'route': '/payments',
                 'text': T('«تتبع المدفوعات»: «+ تسجيل دفعة» لأي دفعة خارجية.',
                           '"Payment tracking": "+ Record payment" for any external payment.'),
                 'more': T('لما عميل يدفع انستاباي أو فودافون كاش أو تحويل بنكي، سجّلها هنا بالمبلغ وكود فاتورة SOFTECH ورقم العملية وصورة الإيصال.\n'
                           '• الدفعة بتبدأ «في الانتظار» لحد ما المدير أو الصيدلي يأكدها.',
                           'When a customer pays by Instapay, Vodafone Cash or bank transfer, record it here with the amount, SOFTECH invoice code, transaction number and receipt photo.\n'
                           '• The payment starts as "Pending" until the admin or pharmacist confirms it.')},
                {'target': 'finance-payments-summary', 'route': '/payments',
                 'text': T('ملخص اليوم: الإجمالي وكل طريقة دفع والمنتظر والمؤكد.',
                           'Today summary: total, each payment method, pending and confirmed.'),
                 'more': T('أرقام محسوبة في السيرفر من الدفعات المسجلة.\n'
                           '• «في الانتظار» العالي معناه دفعات محتاجة حد يراجعها ويأكدها.',
                           'Figures computed on the server from the recorded payments.\n'
                           '• A high "Pending" means payments that need someone to review and confirm them.')},
                {'target': 'finance-payment-audit-upload', 'route': '/payment-audit',
                 'text': T('«مراجعة الكشوف»: ارفع كشف البنك وقارنه بالمدفوعات المسجلة.',
                           '"Statement review": upload the bank statement and compare it with recorded payments.'),
                 'more': T('دي الخطوة اللي بتتأكد إن كل دفعة اتسجلت فعلاً دخلت البنك، وإن كل حركة في البنك ليها دفعة مسجلة.\n'
                           '• ارفع ملف CSV أو Excel، وبعدين «تشغيل المطابقة» من تبويب الكشوف.',
                           'This is the step that checks that every recorded payment really reached the bank, and that every bank line has a recorded payment.\n'
                           '• Upload a CSV or Excel file, then "Run matching" from the statements tab.')},
                {'target': 'finance-payment-audit-tabs', 'route': '/payment-audit',
                 'text': T('«⚠️ الاستثناءات» اللي محتاجة قرار، و«🏦 الكشوف البنكية».',
                           '"⚠️ Exceptions" that need a decision, and "🏦 Bank statements".'),
                 'more': T('أي حركة ما اتطابقتش أو فيها شبهة بتتحول استثناء: غير مسجّلة، مكررة، فرع غلط، فرق في المبلغ…\n'
                           '• افتح الاستثناء واكتب ملاحظة وحلّه أو تجاهله — القرار بيتسجّل باسمك.',
                           'Any line that did not match or looks suspicious becomes an exception: unrecorded, duplicate, wrong branch, amount mismatch…\n'
                           '• Open the exception, write a note, and resolve or ignore it — the decision is recorded under your name.')},
                {'target': 'finance-reconciliation-party-type', 'route': '/reconciliation',
                 'text': T('«سداد الموردين»: ربط سندات الصرف بالفواتير اللي بتسددها.',
                           '"Supplier payments": link payment vouchers to the invoices they pay.'),
                 'more': T('النظام بيقترح ربط كل سند صرف بفاتورة أو أكتر بدرجة ثقة، وإنت بتعتمد أو ترفض.\n'
                           '• اختار «موردون» أو «عملاء» حسب الطرف.',
                           'The system proposes linking each payment voucher to one or more invoices with a confidence level, and you approve or reject.\n'
                           '• Choose "Suppliers" or "Customers" depending on the party.')},
                {'target': 'finance-reconciliation-kpis', 'route': '/reconciliation',
                 'text': T('الفواتير والسندات والسندات بلا ربط والمقترحات والاستثناءات.',
                           'Invoices, vouchers, unlinked vouchers, proposals and exceptions.'),
                 'more': T('الكروت دي محسوبة في السيرفر حسب الفلاتر.\n'
                           '• «سندات بلا ربط» فلوس اتدفعت ولسه مش معروف سددت أنهي فاتورة — دي أهم حاجة تتراجع.',
                           'These cards are computed on the server according to the filters.\n'
                           '• "Unlinked vouchers" is money paid that is not yet known to settle which invoice — the most important thing to review.')},
                {'target': 'finance-reconciliation-tabs', 'route': '/reconciliation',
                 'text': T('المقترحات ← الاستثناءات ← غير المسددة ← الحصر.',
                           'Proposals → Exceptions → Unpaid → Parties.'),
                 'more': T('الاعتماد بيعمل ربط داخلي عندنا بس؛ الكتابة في SOFTECH خطوة منفصلة للمدير وقابلة للعكس.\n'
                           '• «غير المسددة (للمالية)» قائمة شغل المالية بالفواتير اللي لسه عليها رصيد.\n'
                           '• مطالبات التأمين ليها موديول لوحده في نفس القائمة.',
                           'Approving creates an internal link in our system only; writing to SOFTECH is a separate, reversible step for the admin.\n'
                           '• "Unpaid (for finance)" is the finance worklist of invoices that still carry a balance.\n'
                           '• Insurance claims have their own module in the same menu.')},
            ],
        },
    ],
}

SCREENS = [
    {
        'key': 'finance.dashboard',
        'routes': ['/finance/dashboard'],
        'title': T('لوحة القيادة المالية', 'Finance dashboard'),
        'summary': T('مؤشرات الفترة المختارة: صافي الإيرادات، إجمالي الربح وهامشه، صافي الربح، صافي المشتريات، المصروفات، صافي التدفق النقدي، قيمة المخزون، المرتجعات، الاتجاه الشهري، وتفصيل الفروع.',
                     'KPIs for the chosen period: net revenue, gross profit and margin, net profit, net purchases, expenses, net cash flow, stock value, returns, the monthly trend and a branch breakdown.'),
        'audience': T('الإدارة والمالية والمشتريات والجودة.', 'Management, finance, purchasing and quality.'),
        'tips': [_COLUMN_DRAG_TIP,
            T('إجمالي الربح وهامشه من تكلفة سوفتيك للمباع (مش المشتريات). التدفق النقدي: الداخل = المبيعات النقدي والبطاقات ناقص المرتجعات (الآجل وخصم الفكة ورصيد العميل مش فلوس)، والسندات حسب نوعها: قبض = داخل، صرف = خارج، من غير قيود التسوية والتحويلات بين الخزن وتحصيلات الكاشير.',
              "Gross profit and margin use SOFTECH's cost of goods sold (not purchases). Cash flow: money in = cash and card sales minus refunds (credit, change discount and store credit are not money), and vouchers by their type: receipt = in, payment = out, without settlement entries, box-to-box transfers and cashier takings."),
            T('الشريط فوق تبويبات المالية بيقول البيانات اتحدّثت إمتى: الأرباح والخسائر مع كل مزامنة، والقيود والمصروفات كل ليلة ٢:١٥ لآخر ٣ شهور. لو أصفر يبقى قديمة — المدير يقدر يضغط «🔄 تحديث الآن» يحدّث الشهر الحالي.', 'The bar above the finance tabs says when the data was refreshed: P&L with every sync, journal and expenses every night at 02:15 for the last 3 months. Amber means old — an admin can press "🔄 Refresh now" to update the current month.'),_SYNC, T('«بيانات غير مكتملة» تعني أن بعض المصادر لم تُزامن بعد لهذه الفترة. لو مكتوب جنبها «التكلفة لم تُزامن بعد» أو «أساس قديم» يبقى إجمالي الربح وصافي الربح فاضيين (—) لحد ما الشهر يتزامن على تكلفة سوفتيك، وتحت الاتجاه الشهري بتتكتب الأشهر اللي لسه على الأساس القديم.', '"Incomplete data" means some sources are not synced yet for this period. If "Cost not synced yet" or "Old basis" shows next to it, gross and net profit are blank (—) until the month is synced on SOFTECH cost, and the months still on the old basis are listed under the monthly trend.')],
        'related': ['finance.pnl', 'finance.cash'],
        'tour': [
            {'target': 'finance-freshness', 'label': T('عمر البيانات المالية', 'Finance data age'),
             'text': T('إمتى اتحدّثت الأرباح والمصروفات والقيود آخر مرة.', 'When P&L, expenses and the journal were last refreshed.'),
             'when': T('قبل ما تاخد أي رقم من الشاشة دي.', 'Before taking any figure from this screen.')},
            {'target': 'finance-dashboard-tabs',
             'label': T('تبويبات الذكاء المالي', 'Finance tabs'),
             'text': T('تنقّل بين لوحة القيادة والأرباح والخسائر والتدفق النقدي والمصروفات ودليل الحسابات.',
                       'Move between the dashboard, P&L, cash flow, expenses and the chart of accounts.'),
             'when': T('«اكتشاف المخطط» يظهر للمدير فقط.', '"Schema discovery" shows to admins only.')},
            {'target': 'finance-dashboard-period',
             'label': T('السنة والشهر', 'Year and month'),
             'text': T('اختر الفترة. كل المؤشرات والفروع تتبعها.', 'Pick the period. All KPIs and branches follow it.'),
             'when': T('آخر 5 سنوات متاحة.', 'The last 5 years are available.'),
             'more': T('اللوحة بتتحمّل لوحدها مع أي تغيير. الأرقام جاية من ملخص الشهر اللي المزامنة المالية بتحسبه من بيانات SOFTECH المحاسبية.\n'
                       '• لو الشهر ما اتزامنش هتظهر رسالة «تعذّر تحميل البيانات» — اطلب من المدير يشغّل المزامنة.\n'
                       '• جنبها بيظهر اسم الفترة.',
                       'The board loads by itself on any change. The figures come from the month summary the finance sync computes from SOFTECH accounting data.\n'
                       '• If the month was not synced, a "Could not load data" message shows — ask the admin to run the sync.\n'
                       '• The period name appears next to it.'),
         },
            {'target': 'finance-dashboard-refresh',
             'label': T('تحديث', 'Refresh'),
             'text': T('يعيد قراءة الأرقام من بياناتنا. لا يشغّل مزامنة SOFTECH.', 'Re-reads the figures from our data. It does not run a SOFTECH sync.'),
             'when': T('بعد ما المدير يشغّل المزامنة المالية.', 'After the admin runs the finance sync.'),
             'more': T('مفيد بعد ما مزامنة مالية جديدة تخلص والصفحة مفتوحة.\n'
                       '• لو ظهر جنبه «⚠ بيانات غير مكتملة» يبقى فيه مصادر لسه ما اتزامنتش للشهر ده، والأرقام ممكن تتغير.\n'
                       '• التحديث بيقرا بس، مش بيعيد الحساب.',
                       'Useful after a new finance sync finishes while the page is open.\n'
                       '• If "⚠ Incomplete data" shows next to it, some sources are not synced yet for that month and the figures may change.\n'
                       '• Refreshing only reads; it does not recompute.'),
         },
            {'target': 'finance-dashboard-incomplete',
             'label': T('⚠ بيانات غير مكتملة', '⚠ Incomplete data'),
             'text': T('بعض المصادر لم تُزامن بعد لهذه الفترة.', 'Some sources are not synced yet for this period.'),
             'warn': T('لا تبني قراراً على أرقام فترة غير مكتملة.', 'Do not base a decision on an incomplete period.'),
             'open_hint': T('يظهر فقط لما تكون الفترة ناقصة.', 'Shown only when the period is incomplete.')},
            {'target': 'finance-dashboard-kpis',
             'label': T('المؤشرات المالية', 'Financial KPIs'),
             'text': T('صافي الإيرادات، إجمالي وصافي الربح وهامشهما، المشتريات، المصروفات، التدفق النقدي، المخزون، المرتجعات.',
                       'Net revenue, gross and net profit with margins, purchases, expenses, cash flow, stock, returns.'),
             'when': T('التدفق النقدي يتلوّن أحمر لو سالب. قيمة المخزون تقدير تراكمي.', 'Cash flow turns red when negative. Stock value is a running estimate.'),
             'more': T('• صافي الإيرادات (وتحته الإجمالي)، إجمالي الربح وهامشه، صافي الربح وهامشه.\n'
                       '• صافي المشتريات، إجمالي المصروفات، صافي التدفق النقدي، قيمة المخزون («تقدير تراكمي»)، والمرتجعات.\n'
                       'كلها محسوبة في المزامنة — مفيش رقم هنا بيتكتب باليد.',
                       '• Net revenue (with gross under it), gross profit and margin, net profit and margin.\n'
                       '• Net purchases, total expenses, net cash flow, stock value ("cumulative estimate") and returns.\n'
                       'All are computed by the sync — no figure here is typed by hand.'),
         },
            {'target': 'finance-dashboard-trend',
             'label': T('الاتجاه الشهري', 'Monthly trend'),
             'text': T('صافي الإيرادات لكل شهر في السنة المختارة.', 'Net revenue for each month of the chosen year.'),
             'open_hint': T('يظهر لما يكون للسنة بيانات.', 'Shown when the year has data.'),
             'more': T('عمود لكل شهر اتزامن من نفس السنة، لكل الفروع مع بعض.\n'
                       '• بيبيّن الموسمية والشهور اللي فيها نزول عشان تسأل عن السبب.',
                       'One bar per synced month of the same year, for all branches together.\n'
                       '• It shows seasonality and the months with a drop so you can ask why.'),
         },
            {'target': 'finance-dashboard-trend-basis',
             'label': T('أشهر لم تُعد مزامنتها', 'Months not re-synced'),
             'text': T('أشهر محسوبة بالطريقة القديمة أو من غير تكلفة سوفتيك — متقارنهاش بباقي الأشهر.',
                       'Months computed the old way or without SOFTECH cost — do not compare them with the other months.'),
             'open_hint': T('يظهر تحت الاتجاه الشهري لما يكون فيه شهر من دول.', 'Shown under the monthly trend when there is such a month.')},
            {'target': 'finance-dashboard-branches',
             'label': T('تفصيل الفروع', 'Branch breakdown'),
             'text': T('إيرادات وربح وهامش كل فرع. الهامش: أخضر ≥ 20%، أصفر ≥ 10%، أحمر أقل.',
                       'Each branch\'s revenue, profit and margin. Margin: green ≥ 20%, yellow ≥ 10%, red below.'),
             'when': T('النقطة الصفراء في «مكتمل» = بيانات الفرع ناقصة.', 'A yellow dot under "Complete" = the branch data is partial.'),
             'open_hint': T('يظهر لما يكون للشهر بيانات فروع.', 'Shown when the month has branch data.'),
             'more': T('لكل فرع: صافي الإيرادات، إجمالي الربح، هامش الربح، صافي الربح، وهل بياناته «مكتمل».\n'
                       '• فرع مش مكتمل ممكن أرقامه أقل من الحقيقة لحد ما المزامنة تخلص.',
                       'Per branch: net revenue, gross profit, profit margin, net profit, and whether its data is "Complete".\n'
                       '• An incomplete branch may show lower figures until the sync finishes.'),
         },
            {'target': 'finance-dashboard-last-sync',
             'label': T('آخر مزامنة', 'Last sync'),
             'text': T('حالة ووقت آخر مزامنة مالية.', 'The status and time of the last finance sync.'),
             'when': T('قديمة؟ اطلب من المدير تشغيل المزامنة.', 'Old? Ask the admin to run the sync.')},
        ],
        'hints': [
            {'target': 'freshness-sync-now',
             'label': T('🔄 تحديث الآن', '🔄 Refresh now'),
             'text': T('يطلب مزامنة سريعة من SOFTECH للبيانات اللي الشاشة دي معتمدة عليها (قراءة بس)، والشريط يتحدّث لما تخلص.', 'Asks for a quick sync from SOFTECH of the data this screen relies on (read only); the bar updates when it finishes.'),
             'when': T('لما الشريط يقول إن البيانات قديمة وإنت محتاج أرقام دلوقتي.', 'When the bar says the data is old and you need current figures.'),
             'open_hint': T('للمدير ومسؤول النظام بس.', 'Admins and system staff only.')},
        ],
        'updated': '2026-12-17',
        'change_note': T('الأعمدة بقت تتحرك: اسحب عنوان العمود لمكان تاني (أو Alt+←/→) والترتيب بيتحفظ ليك؛ «استعادة الترتيب» يرجّعه للأصل.', 'Columns can now be moved: drag a header to a new place (or Alt+←/→); the order is saved for you, and «استعادة الترتيب» restores it.'),
    },
    {
        'key': 'finance.pnl',
        'routes': ['/finance/pnl'],
        'title': T('قائمة الأرباح والخسائر', 'Profit & loss'),
        'summary': T('الإيرادات (المبيعات − المرتجعات) ← تكلفة المبيعات (تكلفة سوفتيك للمباع − المرتجع) ← إجمالي الربح ← المصروفات التشغيلية (رواتب، إيجارات، مرافق، أخرى) ← الربح التشغيلي وصافي الربح، موحّدة أو لفرع.',
                     'Revenue (sales − returns) → cost of sales (the SOFTECH cost of goods sold − returned) → gross profit → operating expenses (salaries, rent, utilities, other) → operating and net profit, consolidated or per branch.'),
        'audience': T('الإدارة والمالية.', 'Management and finance.'),
        'tips': [
            T('تكلفة المبيعات هنا هي تكلفة سوفتيك نفسها: الكمية × سعر التكلفة وقت البيع، مبيعات ناقص مرتجعات (نفس أرقام «أرباح الفروع») — مش المشتريات، لأن الفروع بتاخد بضاعتها تحويل من المركز. وصافي المبيعات والمرتجعات من غير ضريبة بطريقة سوفتيك. شهر مالوش تكلفة سوفتيك (أو اتحسب بالطريقة القديمة ولسه ما اتزامنش تاني) بيظهر «غير مكتمل»، وإجمالي الربح وصافي الربح فاضيين ومكتوب مكانهم «التكلفة لم تُزامن بعد» أو «أساس قديم» — مش صفر ومش الإيرادات كلها ربح. المشتريات بقت سطر «للعلم» تحت القائمة.',
              'Cost of sales here is SOFTECH\'s own: quantity × cost price at the time of sale, sales minus returns (the same figures as "Branch P&L") — not purchases, because branches are stocked by transfer from head office. Net sales and returns are VAT-exclusive the way SOFTECH computes it. A month with no SOFTECH cost (or computed the old way and not re-synced) shows as incomplete, and gross and net profit are blank with "Cost not synced yet" or "Old basis" in their place — never 0 and never all revenue as profit. Purchases are now a "for information" memo under the statement.'),
            T('الشريط فوق تبويبات المالية بيقول البيانات اتحدّثت إمتى: الأرباح والخسائر مع كل مزامنة، والقيود والمصروفات كل ليلة ٢:١٥ لآخر ٣ شهور. لو أصفر يبقى قديمة — المدير يقدر يضغط «🔄 تحديث الآن» يحدّث الشهر الحالي.', 'The bar above the finance tabs says when the data was refreshed: P&L with every sync, journal and expenses every night at 02:15 for the last 3 months. Amber means old — an admin can press "🔄 Refresh now" to update the current month.'),_SYNC,
            T('أرقام الشركة كلها وأرباح كل الفروع للإدارة ومدير الجودة والمركز الرئيسي. موظف الفرع بيشوف أرقام فرعه بس.',
              'Company-wide figures and the P&L of every branch are for management, the quality manager and HQ. A branch user sees the figures of their own branch only.')],
        'tour': [
            {'target': 'finance-freshness', 'label': T('عمر البيانات المالية', 'Finance data age'),
             'text': T('إمتى اتحدّثت الأرباح والمصروفات والقيود آخر مرة.', 'When P&L, expenses and the journal were last refreshed.'),
             'when': T('قبل ما تاخد أي رقم من الشاشة دي.', 'Before taking any figure from this screen.')},
            {'target': 'finance-pnl-period',
             'label': T('السنة والشهر', 'Year and month'),
             'text': T('اختر الشهر الذي تريد قائمته.', 'Pick the month you want the statement for.'),
             'when': T('القائمة تتحدّث فوراً.', 'The statement updates at once.'),
             'more': T('القائمة بتتحمّل لوحدها مع تغيير الشهر.\n'
                       '• لو ظهر «تعذّر التحميل» يبقى الشهر ده ما اتزامنش ماليّاً لسه.\n'
                       '• قارن شهرين ورا بعض عشان تشوف اتجاه الربح.',
                       'The statement loads by itself when you change the month.\n'
                       '• If "Could not load" shows, that month has not been finance-synced yet.\n'
                       '• Compare two months in a row to see the profit trend.'),
         },
            {'target': 'finance-pnl-header',
             'label': T('قائمة الأرباح والخسائر', 'Profit & loss'),
             'text': T('الفترة والنطاق: «موحد (جميع الفروع)» أو فرع واحد.', 'The period and scope: "Consolidated (all branches)" or one branch.'),
             'more': T('القائمة هنا موحّدة لكل الفروع.\n'
                       '• لو عايز أرقام فرع فرع شوف جدول الفروع في «لوحة القيادة».',
                       'The statement here is consolidated for all branches.\n'
                       '• For branch-by-branch figures see the branch table on the "Dashboard".'),
         },
            {'target': 'finance-pnl-statement',
             'label': T('بنود القائمة', 'Statement lines'),
             'text': T('الإيرادات ← تكلفة البضاعة ← إجمالي الربح ← المصروفات ← الربح التشغيلي وEBITDA ← صافي الربح.',
                       'Revenue → cost of goods → gross profit → expenses → operating profit and EBITDA → net profit.'),
             'when': T('الأرقام بين أقواس تُطرح. الأحمر = خسارة.', 'Figures in brackets are deducted. Red = a loss.'),
             'more': T('• الإيرادات: إجمالي المبيعات والمرتجعات شاملين الضريبة، وصافي الإيرادات من غير ضريبة بطريقة سوفتيك — عشان كده الطرح مش بيدي نفس الرقم بالظبط.\n'
                       '• تكلفة المبيعات (سوفتيك): الكمية × سعر التكلفة للمباع ناقص المرتجع. إجمالي الربح = صافي الإيرادات − تكلفة المبيعات.\n'
                       '• المصروفات: رواتب، إيجارات، مرافق، أخرى.\n'
                       '• تحت القائمة: المشتريات ومرتجعاتها «للعلم» بس — مش تكلفة.\n'
                       'الأرقام بين قوسين بتتخصم، وكلها محسوبة في المزامنة.',
                       '• Revenue: gross sales and returns include VAT; net revenue is VAT-exclusive the SOFTECH way — so the subtraction does not give exactly the same figure.\n'
                       '• Cost of sales (SOFTECH): quantity × cost price of what was sold minus returned. Gross profit = net revenue − cost of sales.\n'
                       '• Expenses: salaries, rent, utilities, other.\n'
                       '• Under the statement: purchases and their returns "for information" only — not a cost.\n'
                       'Figures in brackets are deducted, and all are computed by the sync.'),
         },
            {'target': 'finance-pnl-losses',
             'label': T('خسائر المخزون تحت إجمالي الربح', 'Stock losses under gross profit'),
             'text': T('حركات مخزون مش داخلة في إجمالي الربح: صرف المصروفات وكوبونات النقاط، فرق الجرد، الهالك، ومرتجع الموردين — وبعدها «إجمالي الربح بعد الخسائر».',
                       'Stock movements gross profit does not contain: expense and points-coupon issues, count differences, write-offs and supplier returns — then "gross profit after losses".'),
             'when': T('اللي بين قوسين خسارة. الأرقام للعلم ومش بتغيّر الربح التشغيلي ولا صافي الربح.',
                       'A figure in brackets is a loss. They are for information and change neither operating nor net profit.'),
             'more': T('• كله بتكلفة سوفتيك، ومحسوب لحد التاريخ المكتوب تحت القائمة.\n'
                       '• أغلب الصرف (170) بيتسجّل على المركز الرئيسي، فمش بيظهر على الفرع.\n'
                       '• «منتهي الصلاحية ولسه على الدفاتر» رصيد بحد أدنى، مش مخصوم من الربح.',
                       '• All at SOFTECH cost, calculated up to the date under the statement.\n'
                       '• Most issues (170) are booked on head office, so they do not show on a branch.\n'
                       '• "Expired and still on the books" is a balance and a minimum; it is not deducted.'),
             'open_hint': T('يظهر لما يكون الشهر محسوب من حركات المخزون.', 'Shown when the month has been calculated from the stock movements.')},
            {'target': 'finance-pnl-cost-basis',
             'label': T('التكلفة لم تُزامن بعد / أساس قديم', 'Cost not synced yet / Old basis'),
             'text': T('تكلفة سوفتيك للشهر ده لسه مش موجودة، فإجمالي الربح وصافي الربح فاضيين.',
                       "This month's SOFTECH cost is not there yet, so gross and net profit are blank."),
             'when': T('اطلب من المدير مزامنة تكلفة الفروع للشهر ثم المزامنة المالية.',
                       "Ask the admin to sync the branch cost for the month, then run the finance sync."),
             'open_hint': T('يظهر أسفل القائمة لما تكلفة الشهر مش متزامنة.', "Shown under the statement when the month's cost is not synced.")},
            {'target': 'finance-pnl-incomplete',
             'label': T('⚠ بيانات جزئية', '⚠ Partial data'),
             'text': T('بعض المصادر لم تُزامن بعد.', 'Some sources are not synced yet.'),
             'warn': T('صافي الربح هنا غير نهائي — لا تعتمد عليه.', 'Net profit here is not final — do not rely on it.'),
             'open_hint': T('يظهر أسفل القائمة لما تكون الفترة ناقصة.', 'Shown under the statement when the period is partial.'),
             'more': T('معناه إن القائمة ممكن تتغير بعد المزامنة الجاية.\n'
                       '• متعتمدش على الأرقام دي في قرار نهائي غير لما التنبيه يختفي.',
                       'It means the statement may change after the next sync.\n'
                       '• Do not rely on these figures for a final decision until the note disappears.'),
         },
        ],
        'hints': [
            {'target': 'freshness-sync-now',
             'label': T('🔄 تحديث الآن', '🔄 Refresh now'),
             'text': T('يطلب مزامنة سريعة من SOFTECH للبيانات اللي الشاشة دي معتمدة عليها (قراءة بس)، والشريط يتحدّث لما تخلص.', 'Asks for a quick sync from SOFTECH of the data this screen relies on (read only); the bar updates when it finishes.'),
             'when': T('لما الشريط يقول إن البيانات قديمة وإنت محتاج أرقام دلوقتي.', 'When the bar says the data is old and you need current figures.'),
             'open_hint': T('للمدير ومسؤول النظام بس.', 'Admins and system staff only.')},
        ],
        'updated': '2026-12-18',
        'change_note': T('جديد تحت إجمالي الربح: خسائر المخزون (صرف المصروفات والكوبونات، فرق الجرد، الهالك، مرتجع الموردين) و«إجمالي الربح بعد الخسائر».', 'New under gross profit: stock losses (expense and coupon issues, count differences, write-offs, supplier returns) and "gross profit after losses".'),
    },
    {
        'key': 'finance.expenses',
        'routes': ['/finance/expenses'],
        'title': T('تحليل المصروفات', 'Expense analysis'),
        'summary': T('المصروفات حسب الفئة (رواتب، إيجارات، مرافق، صيانة، توصيل، تسويق، فاقد، منتهي الصلاحية…) والتصنيف الفرعي والفرع ومركز التكلفة، بفترة شهر/سنة أو نطاق تاريخ. اضغط فئة لتصفية التفاصيل.',
                     'Expenses by category (salaries, rent, utilities, maintenance, delivery, marketing, shrinkage, expired…), sub-category, branch and cost center, by month/year or a date range. Click a category to filter the details.'),
        'audience': T('الإدارة والمالية.', 'Management and finance.'),
        'tips': [_COLUMN_DRAG_TIP,
            T('الشريط فوق تبويبات المالية بيقول البيانات اتحدّثت إمتى: الأرباح والخسائر مع كل مزامنة، والقيود والمصروفات كل ليلة ٢:١٥ لآخر ٣ شهور. لو أصفر يبقى قديمة — المدير يقدر يضغط «🔄 تحديث الآن» يحدّث الشهر الحالي.', 'The bar above the finance tabs says when the data was refreshed: P&L with every sync, journal and expenses every night at 02:15 for the last 3 months. Amber means old — an admin can press "🔄 Refresh now" to update the current month.'),_SYNC],
        'tour': [
            {'target': 'finance-freshness', 'label': T('عمر البيانات المالية', 'Finance data age'),
             'text': T('إمتى اتحدّثت الأرباح والمصروفات والقيود آخر مرة.', 'When P&L, expenses and the journal were last refreshed.'),
             'when': T('قبل ما تاخد أي رقم من الشاشة دي.', 'Before taking any figure from this screen.')},
            {'target': 'finance-expenses-mode',
             'label': T('شهر / سنة · نطاق تاريخ', 'Month / year · Date range'),
             'text': T('اختر طريقة تحديد الفترة: شهر بعينه أو من تاريخ إلى تاريخ.', 'Choose how to set the period: one month, or from a date to a date.'),
             'when': T('النطاق مفيد لربع سنة أو موسم.', 'A range suits a quarter or a season.'),
             'more': T('• «شهر / سنة»: شهر كامل.\n'
                       '• «نطاق تاريخ»: من يوم ليوم، مفيد لربع سنة أو موسم.\n'
                       'التبديل بيرجعك لأول صفحة في الجدول.',
                       '• "Month / year": a whole month.\n'
                       '• "Date range": from one day to another, useful for a quarter or a season.\n'
                       'Switching takes you back to the first page of the table.'),
         },
            {'target': 'finance-expenses-filters',
             'label': T('الفلاتر', 'Filters'),
             'text': T('الفترة، والفئة والتصنيف الفرعي والفرع — كل واحد منهم يقبل أكثر من اختيار؛ لا شىء معلّم = الكل.',
                       'Period, plus category, sub-category and branch — each takes several choices; nothing ticked = all.'),
             'when': T('التصنيفات الفرعية تتقيد بالفئات المعلّمة.', 'Sub-categories narrow to the ticked categories.'),
             'more': T('افتح الفلتر وعلّم اللي تحبه — ابحث بالاسم، و«تحديد الظاهر» يعلّم كل نتائج البحث.\n'
                       '• كل اختيار بيظهر كشريحة تقدر تشيلها لوحدها، و«مسح الكل» بيلغيهم مرة واحدة.\n'
                       '• الضغط على فئة أو تصنيف في التوزيع أو الجدول بيضيفه للفلتر أو يشيله.\n'
                       '• كل الأرقام والتوزيع والجدول بيتبعوا الفلاتر.',
                       'Open a filter and tick what you want — search by name; "Tick shown" ticks every search result.\n'
                       '• Each choice shows as a chip you can remove on its own, and "Clear all" removes them at once.\n'
                       '• Clicking a category or sub-category in the breakdown or the table adds it to the filter or removes it.\n'
                       '• All the figures, the breakdown and the table follow the filters.'),
         },
            {'target': 'finance-expenses-chips',
             'label': T('مرشحات نشطة', 'Active filters'),
             'text': T('كل فلتر مفعّل كشريحة؛ «×» يلغيه و«مسح الكل» يلغيها كلها.', 'Each active filter as a chip; "×" removes it and "Clear all" removes them all.'),
             'open_hint': T('تظهر بعد اختيار أي فلتر.', 'Shown after you pick any filter.')},
            {'target': 'finance-expenses-kpis',
             'label': T('إجمالي المصروفات', 'Total expenses'),
             'text': T('الإجمالي للفترة وعدد الفئات وعدد السجلات.', 'The period total, the number of categories and of records.'),
             'more': T('الإجمالي محسوب في السيرفر من سجلات المصروفات المتزامنة من SOFTECH، وتحته الفترة.\n'
                       '• «عدد السجلات» هو عدد قيود المصروف في الجدول تحت.',
                       'The total is computed on the server from the expense records synced from SOFTECH, with the period under it.\n'
                       '• "Records" is the number of expense entries in the table below.'),
         },
            {'target': 'finance-expenses-breakdown',
             'label': T('التوزيع بالفئة الرئيسية', 'Breakdown by main category'),
             'when': T('لمعرفة أكبر بنود المصروفات والدخول في تفاصيلها.', 'To find the largest expense heads and drill into them.'),
             'text': T('التوزيع حسب الفئة الرئيسية — اضغط فئة لتصفية التفاصيل.',
                                              'The breakdown by main category — click a category to filter the details.'),
             'more': T('الضغط على فئة بيفلتر الصفحة عليها ويظهر جنبها توزيع التصنيفات الفرعية، والضغط تاني بيلغي الفلتر.\n'
                       '• كمان تقدر تضغط تصنيف فرعي عشان تضيّق أكتر.',
                       'Clicking a category filters the page to it and shows the sub-category breakdown next to it; clicking again removes the filter.\n'
                       '• You can also click a sub-category to narrow further.')},
            {'target': 'finance-expenses-categories',
             'label': T('التوزيع بالفئة الرئيسية', 'Breakdown by main category'),
             'text': T('اضغط فئة لتصفية التصنيفات الفرعية والسجلات عليها.', 'Click a category to filter the sub-categories and records to it.'),
             'when': T('اضغطها تاني لإلغاء التصفية.', 'Click it again to clear the filter.')},
            {'target': 'finance-expenses-subcategories',
             'label': T('التصنيفات الفرعية', 'Sub-categories'),
             'text': T('المبلغ والعدد والنسبة لكل تصنيف فرعي. اضغط واحداً لتصفية الجدول.', 'Amount, count and share per sub-category. Click one to filter the table.'),
             'open_hint': T('يظهر لما تكون للفترة تصنيفات فرعية.', 'Shown when the period has sub-categories.')},
            {'target': 'finance-expenses-table',
             'label': T('تفاصيل المصروفات', 'Expense details'),
             'text': T('التاريخ والفئة والتصنيف والبيان ومركز التكلفة والفرع والمبلغ.', 'Date, category, sub-category, description, cost center, branch and amount.'),
             'when': T('شارات الفئة والتصنيف في الجدول قابلة للضغط كفلتر.', 'The category and sub-category badges in the table click to filter.'),
             'more': T('الأعمدة: التاريخ، الفئة، التصنيف الفرعي، البيان، مركز التكلفة، الفرع، المبلغ.\n'
                       '• استخدمه لما رقم في التوزيع يبان غريب وعايز تعرف القيود اللي وراه.',
                       'Columns: date, category, sub-category, description, cost center, branch, amount.\n'
                       '• Use it when a figure in the breakdown looks odd and you want the entries behind it.'),
         },
            {'target': 'finance-expenses-pagination',
             'label': T('السابق · التالي', 'Previous · Next'),
             'text': T('40 سجلاً في الصفحة.', '40 records per page.'),
             'more': T('كل صفحة فيها 40 سجل؛ «→ التالي» و«← السابق» للتنقل ورقم الصفحة في النص.\n'
                       '• لتقليل الصفحات ضيّق الفلاتر.',
                       'Each page holds 40 records; "Next →" and "← Previous" to move, with the page number in the middle.\n'
                       '• To get fewer pages, narrow the filters.'),
         },
        ],
        'hints': [
            {'target': 'freshness-sync-now',
             'label': T('🔄 تحديث الآن', '🔄 Refresh now'),
             'text': T('يطلب مزامنة سريعة من SOFTECH للبيانات اللي الشاشة دي معتمدة عليها (قراءة بس)، والشريط يتحدّث لما تخلص.', 'Asks for a quick sync from SOFTECH of the data this screen relies on (read only); the bar updates when it finishes.'),
             'when': T('لما الشريط يقول إن البيانات قديمة وإنت محتاج أرقام دلوقتي.', 'When the bar says the data is old and you need current figures.'),
             'open_hint': T('للمدير ومسؤول النظام بس.', 'Admins and system staff only.')},
        ],
        'updated': '2026-12-17',
        'change_note': T('الأعمدة بقت تتحرك: اسحب عنوان العمود لمكان تاني (أو Alt+←/→) والترتيب بيتحفظ ليك؛ «استعادة الترتيب» يرجّعه للأصل.', 'Columns can now be moved: drag a header to a new place (or Alt+←/→); the order is saved for you, and «استعادة الترتيب» restores it.'),
    },
    {
        'key': 'finance.receivables',
        'routes': ['/finance/receivables'],
        'title': T('مستحقات التعاقدات', 'Contract receivables'),
        'summary': T('مين مديون لنا على التعاقد ومن إمتى: فواتير البيع المفتوحة لحسابات التعاقد (من SOFTECH، قراءة فقط) مقسّمة حسب العمر، مع تاريخ الاستحقاق المتوقع = نهاية شهر الفاتورة + الأيام المتفق عليها، والمتأخر، والمقبوضات اللي على الحساب، والفرق مع رصيد SOFTECH. حسابات شركات التأمين بنسب التحمل المختلفة (D M S 10%، 20%…) مجمّعة تحت الشركة.',
                     'Who owes us on contract and since when: the open sales invoices of the contract accounts (from SOFTECH, read only) by age, with the expected date = end of the invoice month + the agreed days, what is overdue, receipts on account, and the difference with the SOFTECH balance. Insurance companies\' co-pay accounts (D M S 10%, 20%…) are grouped under the company.'),
        'audience': T('المالية والإدارة (الإدارة فقط — بيانات على مستوى الشركة).', 'Finance and management (management only — company-level data).'),
        'tips': [_COLUMN_DRAG_TIP,
            T('«أيام متفق عليها» تُكتب لكل حساب من عقده، وتُحسب من نهاية شهر الفاتورة. لو مش مكتوبة، الاستحقاق المتوقع = تاريخ الفاتورة + الأيام المقاسة ويتعلّم «مقاس — غير متفق عليه». كل تعديل يتسجّل باسمك.',
              'Enter each account\'s «agreed days» from its contract; they count from the end of the invoice month. Without them, the expected date = invoice date + the measured days, labelled «measured — not agreed». Every change is logged under your name.'),
            T('«أيام مقاسة»: لو SOFTECH رابط 70% أو أكثر من مبيعات الحساب بمقبوضات، تُحسب من الربط نفسه؛ لو أقل، «تقدير — أقدم فاتورة أولاً»: كل مقبوض يسدد أقدم الفواتير.',
              '«Measured days»: when SOFTECH links 70% or more of the account\'s sales to receipts, they come from those links; below that, an estimate where each receipt pays the oldest invoices first.'),
            T('الشاشة دي قراءة بس: مفيش أي كتابة في SOFTECH. «🔄 تحديث الآن» بيقرا حسابات التعاقد المتابَعة لآخر 120 يوم، وفيه تحديث تلقائي كل يوم الصبح.',
              'This screen only reads: nothing is written to SOFTECH. «🔄 Refresh now» re-reads the tracked contract accounts for the last 120 days; it also refreshes every morning.'),
        ],
        'tour': [
            {'target': 'finance-receivables-freshness', 'label': T('عمر بيانات المستحقات', 'Receivables data age'),
             'text': T('آخر مرة اتقرت حسابات التعاقد من SOFTECH، وزر التحديث.', 'When the contract accounts were last read from SOFTECH, and the refresh button.')},
            {'target': 'finance-receivables-kpis', 'label': T('صافي المستحق · المتأخر', 'Net receivable · Overdue'),
             'text': T('الإجمالي: المفتوح ناقص اللي على الحساب والمرتجعات، والمتأخر، ومتوسط أيام التحصيل.', 'Totals: open minus on-account and returns, overdue, and average collection days.')},
            {'target': 'finance-receivables-table', 'label': T('الجهة / الحساب', 'Company / account'),
             'text': T('اضغط الجهة تشوف حساباتها، والحساب تشوف فواتيره المفتوحة وآخر مقبوضاته. اكتب «أيام متفق عليها» في الخانة.', 'Click a company to see its accounts, and an account to see its open invoices and latest receipts. Type the «agreed days» in the box.'),
             'when': T('«الفرق» بالبرتقالي = المستحق عندنا مختلف عن رصيد SOFTECH — راجعه.', 'An amber «difference» = our receivable differs from the SOFTECH balance — check it.')},
            {'target': 'finance-receivables-export', 'label': T('⬇️ تصدير Excel', '⬇️ Export Excel'),
             'text': T('ملف بكل الحسابات وأعمار الديون والأيام.', 'A file with every account, the ageing and the days.')},
        ],
        'hints': [
            {'target': 'freshness-sync-now',
             'label': T('🔄 تحديث الآن', '🔄 Refresh now'),
             'text': T('يطلب مزامنة سريعة من SOFTECH للبيانات اللي الشاشة دي معتمدة عليها (قراءة بس)، والشريط يتحدّث لما تخلص.', 'Asks for a quick sync from SOFTECH of the data this screen relies on (read only); the bar updates when it finishes.'),
             'when': T('لما الشريط يقول إن البيانات قديمة وإنت محتاج أرقام دلوقتي.', 'When the bar says the data is old and you need current figures.'),
             'open_hint': T('للمدير ومسؤول النظام بس.', 'Admins and system staff only.')},
        ],
        'updated': '2026-12-17',
        'change_note': T('الأعمدة بقت تتحرك: اسحب عنوان العمود لمكان تاني (أو Alt+←/→) والترتيب بيتحفظ ليك؛ «استعادة الترتيب» يرجّعه للأصل.', 'Columns can now be moved: drag a header to a new place (or Alt+←/→); the order is saved for you, and «استعادة الترتيب» restores it.'),
    },
    {
        'key': 'finance.supplier_terms',
        'routes': ['/finance/supplier-terms'],
        'title': T('شروط الموردين', 'Supplier terms'),
        'summary': T('أيام الائتمان لكل مورد حسب نوع الصنف (محلي / مستورد) وخصم الدفع المبكر. كل فاتورة مورد مفتوحة تتقسم محلي ومستورد حسب سطورها، وكل جزء ياخد تاريخ استحقاق من الشروط. منها: تقويم السداد بالأسابيع، وفرص الدفع المبكر، والسداد في الموعد، والبنود المفتوحة أكتر من سنة.',
                     'Each supplier\'s credit days by item type (local / imported) and any early-pay discount. Every open supplier invoice is split local / imported from its lines, and each part gets a due date from the terms. From that: the weekly payment calendar, early-pay opportunities, paid on time, and items open more than a year.'),
        'audience': T('المالية والإدارة (الإدارة فقط — بيانات على مستوى الشركة).', 'Finance and management (management only — company-level data).'),
        'tabs': [
            {'key': 'terms', 'title': T('الشروط', 'Terms'),
             'body': T('اكتب أيام الائتمان في خانة الفئة. «كل الأصناف» تنطبق لما مفيش شرط للفئة. اضغط اسم المورد لباقي الشروط: الأيام من تاريخ الفاتورة أو نهاية الشهر، الدفع المبكر، ساري حتى. كل تعديل يتسجل باسمك.',
                       'Type the credit days in the category box. «All items» applies when a category has no term. Click the supplier for the rest: days from the invoice date or month end, early pay, valid until. Every change is logged under your name.')},
            {'key': 'calendar', 'title': T('تقويم السداد', 'Payment calendar'),
             'body': T('المستحق للموردين الفعليين أسبوع بأسبوع (الأسبوع يبدأ السبت)، مع المتأخر و«بدون شروط». الحسابات الداخلية (كوبونات، شراء من مرضى، بدل) في جدول منفصل.',
                       'What real suppliers are due week by week (weeks start Saturday), with overdue and «no terms». Internal accounts (coupons, patient buy-back, replacements) are in a separate table.')},
            {'key': 'early', 'title': T('فرص الدفع المبكر', 'Early-pay opportunities'),
             'body': T('الفواتير اللي لو اتدفعت قبل آخر موعد تاخد خصم، مرتبة بالعائد السنوي. «خصم فات» = فاتورة لسه مفتوحة بعد آخر موعد. للاسترشاد — المالية تقرر.',
                       'Invoices that earn a discount if paid by the deadline, ranked by annual return. «Missed discount» = an invoice still open after its deadline. Advisory — finance decides.')},
            {'key': 'ontime', 'title': T('السداد في الموعد', 'Paid on time'),
             'body': T('متوسط أيام الدفع مقابل الشروط للفواتير المسددة بالكامل عبر ربط SOFTECH في آخر سنة. موجب = متأخر. «تغطية الربط» توضح قد إيه من المدفوع مربوط بفواتير. سند القبض من المورد (استرداد) مش محسوب كمدفوع.',
                       'Average days paid against terms for invoices fully settled through SOFTECH links in the last year. Positive = late. «Link coverage» shows how much of what was paid is linked to invoices. A receipt from the supplier (refund) does not count as paid.')},
            {'key': 'residue', 'title': T('البواقي القديمة', 'Old residue'),
             'body': T('بنود مفتوحة أكتر من سنة، الموردين الفعليين منفصلين عن الحسابات الداخلية، مع المطابقة المقترحة. للقراءة: الإغلاق يتم في SOFTECH.',
                       'Items open more than a year, real suppliers apart from internal accounts, with the proposed matches. Read only: they are closed in SOFTECH.')},
        ],
        'tips': [
            _COLUMN_DRAG_TIP,
            T('مفيش شرط = مفيش تاريخ استحقاق. البرنامج مش بيخمّن، والمبلغ بيظهر في «بدون شروط». ابدأ بأكبر 10 موردين.',
              'No term = no due date. Nothing is guessed; the amount shows under «no terms». Start with the top 10 suppliers.'),
            T('الفاتورة اللي مالهاش سطور شراء في البرنامج بتبقى «غير مصنف» وتاخد شرط «كل الأصناف».',
              'An invoice with no purchase lines in the system is «unclassified» and takes the «all items» term.'),
            T('مفيش أي كتابة في SOFTECH. التقسيم والاستحقاق بيتحسبوا كل ليلة بعد تحديث الموردين، وبعد أي تعديل في شروط مورد.',
              'Nothing is written to SOFTECH. The split and due dates are recomputed every night after the supplier update, and after any change to a supplier\'s terms.'),
        ],
        'tour': [
            {'target': 'finance-supplier-terms-freshness', 'label': T('عمر البيانات', 'Data age'),
             'text': T('آخر تحديث لحسابات الموردين وسطور الشراء، وزر إعادة الحساب.', 'When supplier accounts and purchase lines were last updated, and the recompute button.')},
            {'target': 'finance-supplier-terms-tabs', 'label': T('الشروط · التقويم · الدفع المبكر', 'Terms · Calendar · Early pay'),
             'text': T('خمس تبويبات: الشروط، تقويم السداد، فرص الدفع المبكر، السداد في الموعد، البواقي القديمة.', 'Five tabs: terms, payment calendar, early-pay opportunities, paid on time, old residue.')},
            {'target': 'finance-supplier-terms-export', 'label': T('⬇️ تصدير Excel', '⬇️ Export Excel'),
             'text': T('ملف للتبويب المفتوح.', 'A file for the open tab.')},
        ],
        'hints': [
            {'target': 'finance-supplier-terms-save', 'label': T('حفظ', 'Save'),
             'text': T('يحفظ تعديل شرط المورد (بداية الأيام، الدفع المبكر، الخصم أو البونص، الانتهاء) ويعيد حساب مواعيد الاستحقاق.', "Saves the supplier term change (day start, early pay, discount or bonus, end date) and recomputes due dates."),
             'when': T('لما يتغير الاتفاق مع المورد. اكتب مرجع الاتفاق عشان المراجعة.', 'When the agreement with the supplier changes. Fill in the agreement reference for review.'),
             'warn': T('بيغيّر الشرط الحالي نفسه وتقويم السداد على طول — مش بيكتب في SOFTECH، والتعديل بيتسجل.', 'Changes the current term itself and the payment calendar at once — nothing is written to SOFTECH; the change is logged.'),
             'open_hint': T('تبويب «الشروط»، ولمن له صلاحية تعديل المالية.', 'The "Terms" tab, for users allowed to edit finance.')},
            {'target': 'freshness-sync-now',
             'label': T('🔄 تحديث الآن', '🔄 Refresh now'),
             'text': T('يطلب مزامنة سريعة من SOFTECH للبيانات اللي الشاشة دي معتمدة عليها (قراءة بس)، والشريط يتحدّث لما تخلص.', 'Asks for a quick sync from SOFTECH of the data this screen relies on (read only); the bar updates when it finishes.'),
             'when': T('لما الشريط يقول إن البيانات قديمة وإنت محتاج أرقام دلوقتي.', 'When the bar says the data is old and you need current figures.'),
             'open_hint': T('للمدير ومسؤول النظام بس.', 'Admins and system staff only.')},
        ],
        'updated': '2026-12-17',
        'change_note': T('الأعمدة بقت تتحرك: اسحب عنوان العمود لمكان تاني (أو Alt+←/→) والترتيب بيتحفظ ليك؛ «استعادة الترتيب» يرجّعه للأصل.', 'Columns can now be moved: drag a header to a new place (or Alt+←/→); the order is saved for you, and «استعادة الترتيب» restores it.'),
    },
    {
        'key': 'finance.cash',
        'routes': ['/finance/cash'],
        'title': T('النقدية ١٣ أسبوع', '13-week cash view'),
        'summary': T('الفلوس الداخلة والخارجة المتوقعة كل أسبوع لـ 13 أسبوع (الأسبوع يبدأ السبت) والرصيد المتوقع. الداخل: مبيعات نقدي وتوصيل وتحصيل التعاقدات. الخارج: شيكات الموردين المؤجلة، ومستحقات الموردين حسب الشروط، ومشتريات جديدة، ومصروفات ثابتة، وشيكات مخططة. للاسترشاد — المالية تقرر.',
                     'Money expected in and out each week for 13 weeks (weeks start Saturday) and the projected balance. In: cash and delivery sales and contract collections. Out: post-dated supplier cheques, supplier payables by terms, new purchases, fixed outflows and planned cheques. Advisory — finance decides.'),
        'audience': T('المالية والإدارة (الإدارة فقط — بيانات على مستوى الشركة).', 'Finance and management (management only — company-level data).'),
        'tabs': [
            {'key': 'view', 'title': T('العرض', 'View'),
             'body': T('كل بند في صف وكل أسبوع في عمود. اضغط أي رقم تشوف الفواتير أو الشيكات أو البنود اللي وراه. الرصيد بثلاث حالات: متشائم (التحصيل متأخر + المستحقات بدون شروط في أول أسبوع)، أساسي، متفائل (أعلى أسبوع مبيعات). خانة «لو اشترينا أسبوعيًا» بتجرّب ميزانية مشتريات ومش بتتحفظ. وفي الخارج سطر «أقساط التسهيلات»: أقساط القروض البنكية المسجّلة في «ذكاء الأعمال ← الديون والنقدية» (ملاحظته بتقول من أي تسهيل)، وبيحلّ محل أي قرض مكتوب يدوياً في المدخلات بعد تحويله.',
                       'Each line is a row and each week a column. Click any figure to see the invoices, cheques or items behind it. The balance has three cases: low (late collections + payables without terms in week 1), base, and high (best sales week). The «if we buy weekly» box tries a purchase budget and is not saved. Out also has an «instalments of facilities» line: the bank-loan instalments recorded in Business intelligence > Debt & cash (its note names the facility); it replaces any hand-typed loan in the inputs once that is converted.')},
            {'key': 'inputs', 'title': T('المدخلات', 'Inputs'),
             'body': T('رصيد النقدية الافتتاحي (الخزائن والبنوك) كل أسبوع، والمصروفات الثابتة: مرتبات، إيجار، مرافق، ضرائب، قروض — أسبوعي أو شهري أو مرة واحدة. كل تعديل يتسجل باسمك.',
                       'The opening cash balance (boxes and banks) each week, and the fixed outflows: salaries, rent, utilities, taxes, loans — weekly, monthly or one-off. Every change is logged under your name.')},
        ],
        'tips': [
            T('الشريط فوق الشاشة بيقول القيود ومطابقة الموردين اتحدّثت إمتى. لو أصفر يبقى قديمة — المدير يقدر يضغط «🔄 تحديث الآن».', 'The bar above the screen says when the journal and supplier reconciliation were refreshed. Amber means old — an admin can press "🔄 Refresh now".'),
            T('من غير رصيد افتتاحي الشاشة بتعرض صافي كل أسبوع بس، من غير رصيد.', 'Without an opening balance the screen shows each week\'s net only, with no balance.'),
            T('شيك المورد المؤجل اللي مش مربوط بفاتورة بيتخصم من مستحقات نفس المورد (الأقدم استحقاقًا أولاً)، عشان المبلغ مايتحسبش مرتين.',
              'A post-dated supplier cheque not linked to an invoice is taken off that supplier\'s payables (earliest due first), so the amount is not counted twice.'),
            T('الحسابات الداخلية (كوبونات، شراء من مرضى، بدل) وخصم الدفع المبكر والمستحقات بدون شروط «للعلم» ومش داخلة في الرصيد الأساسي.',
              'Internal accounts (coupons, patient buy-back, replacements), early-pay discounts and payables without terms are «for information» and not in the base balance.'),
            T('مفيش أي كتابة في SOFTECH. لقطة من العرض بتتحفظ كل سبت الساعة 6 الصبح عشان نقارن التوقع بالفعلي.',
              'Nothing is written to SOFTECH. A snapshot is kept every Saturday at 6 am to compare the forecast with the actual.'),
        ],
        'tour': [
            {'target': 'finance-cash-freshness', 'label': T('عمر البيانات', 'Data age'),
             'text': T('آخر تحديث لحسابات الموردين والتعاقدات والمبيعات والمشتريات.', 'When supplier and contract accounts, sales and purchases were last updated.')},
            {'target': 'finance-cash-kpis', 'label': T('أقل رصيد متوقع', 'Lowest projected balance'),
             'text': T('أقل أسبوع في الحالة الأساسية والمتشائمة، وعدد الأسابيع تحت الصفر، وتغطية المدخلات.', 'The lowest week in the base and low cases, weeks below zero, and input coverage.')},
            {'target': 'finance-cash-table', 'label': T('البنود × الأسابيع', 'Lines × weeks'),
             'text': T('اضغط أي رقم تشوف اللي وراه في اللوحة الجانبية.', 'Click any figure to see what is behind it in the side panel.'),
             'when': T('الرصيد بالبرتقالي = تحت الصفر.', 'An orange balance = below zero.')},
            {'target': 'finance-cash-export', 'label': T('⬇️ تصدير Excel', '⬇️ Export Excel'),
             'text': T('ملف بالبنود والأسابيع والرصيد.', 'A file with the lines, weeks and balance.')},
        ],
        'hints': [
            {'target': 'finance-cash-opening-save', 'label': T('حفظ', 'Save'),
             'text': T('يسجّل رصيد النقدية في الخزائن والبنوك في التاريخ ده. آخر رصيد قبل يوم العرض هو نقطة البداية.', 'Records the cash in boxes and banks on this date. The latest one before the view date is the starting point.'),
             'when': T('مرة في الأسبوع بعد جرد الخزائن وكشوف البنوك.', 'Once a week after counting the boxes and bank statements.'),
             'warn': T('رقم غلط بيغيّر توقع الـ 13 أسبوع كله. التعديل بيتسجل باسمك.', 'A wrong figure shifts the whole 13-week forecast. The entry is logged in your name.'),
             'open_hint': T('تبويب «المدخلات»، ولمن له صلاحية تعديل المالية.', 'The "Inputs" tab, for users allowed to edit finance.')},
            {'target': 'finance-cash-fixed-add', 'label': T('إضافة', 'Add'),
             'text': T('يضيف مصروف ثابت (مرتبات، إيجار…) بالمبلغ والتكرار، ويدخل في التوقع من تاريخ البداية.', 'Adds a fixed outflow (salaries, rent…) with amount and frequency; it enters the forecast from its start date.'),
             'when': T('لأي مصروف متكرر مش ظاهر في SOFTECH. وقّفه من خانة «فعّال» بدل ما تكرّره.', 'For any recurring cost not visible in SOFTECH. Switch it off with "Active" rather than adding it twice.'),
             'open_hint': T('تبويب «المدخلات»، ولمن له صلاحية تعديل المالية.', 'The "Inputs" tab, for users allowed to edit finance.')},
            {'target': 'freshness-sync-now',
             'label': T('🔄 تحديث الآن', '🔄 Refresh now'),
             'text': T('يطلب مزامنة سريعة من SOFTECH للبيانات اللي الشاشة دي معتمدة عليها (قراءة بس)، والشريط يتحدّث لما تخلص.', 'Asks for a quick sync from SOFTECH of the data this screen relies on (read only); the bar updates when it finishes.'),
             'when': T('لما الشريط يقول إن البيانات قديمة وإنت محتاج أرقام دلوقتي.', 'When the bar says the data is old and you need current figures.'),
             'open_hint': T('للمدير ومسؤول النظام بس.', 'Admins and system staff only.')},
        ],
        'updated': '2026-12-05',
        'change_note': T('سطر جديد «أقساط التسهيلات» في الخارج من تسهيلات «ذكاء الأعمال»', 'New «instalments of facilities» out line, from the Business intelligence facilities'),
    },
    {
        'key': 'finance.gl_accounts',
        'tips': [_COLUMN_DRAG_TIP],
        'routes': ['/finance/coa'],
        'title': T('دليل الحسابات', 'Chart of accounts'),
        'summary': T('دليل حسابات المالية نفسه (أكواد من 4 أرقام) اللي بيتسجل عليه دفتر الأستاذ: المجموعة، الطبيعة (مدين/دائن)، بند القائمة المالية، الطرف المطلوب، والرصيد حتى النهارده. ده دفتر المالية — مفيش أي كتابة في SOFTECH.',
                     "Finance's own chart of accounts (4-digit codes) that the general ledger posts to: group, nature (debit/credit), financial-statement line, required party, and the balance to date. This is finance's book — nothing is written to SOFTECH."),
        'audience': T('المحاسبون والمدير المالي (مستخدمو كل الفروع بس).', 'Accountants and the finance manager (all-branch users only).'),
        'tour': [
            {'target': 'finance-coa-view', 'label': T('شجرة · قائمة', 'Tree · List'),
             'text': T('«شجرة» الحسابات تحت مجموعاتها بإجمالي كل مجموعة، و«قائمة» جدول واحد مرتّب.', '"Tree" shows accounts under their groups with each group total; "List" is one sortable table.'),
             'more': T('• البحث بالكود أو الاسم، و* أو % للبدل.\n• فلتر المجموعة يقبل أكثر من مجموعة معاً (لا شىء معلّم = كل المجموعات)، وجنبه النشطة/الموقوفة.\n• الرصيد = كل القيود المعتمدة من 1/1/2026 لحد النهارده (Dr مدين، Cr دائن). اضغط الرصيد يفتح كشف الحساب.',
                       '• Search by code or name; * or % are wildcards.\n• The group filter takes several groups at once (nothing ticked = all groups), next to active/stopped.\n• The balance = every approved entry from 1-1-2026 to today (Dr debit, Cr credit). Click it to open the account statement.')},
            {'target': 'finance-gl-accounts-tree', 'label': T('جدول الحسابات', 'Accounts table'),
             'text': T('الكود، الاسم، المجموعة، الطبيعة، بند القائمة، الطرف، نشط، والرصيد. اضغط عنوان أي عمود للترتيب.', 'Code, name, group, nature, statement line, party, active and balance. Click any column title to sort.'),
             'more': T('• «بند القائمة» بيحدد الحساب يطلع فين في المتاجرة والأرباح والخسائر أو المركز المالي.\n• «تعديل» (لمن له صلاحية تعديل الدليل): الاسم، بند القائمة، الطرف، يتطلب فرعاً، نشط. كل تعديل بيتسجل.',
                       '• "Statement line" decides where the account shows in the trading/P&L or the financial position.\n• "Edit" (for users allowed to edit the chart): name, statement line, party, requires a branch, active. Every change is logged.')},
        ],
        'hints': [
            {'target': 'finance-gl-accounts-import', 'label': T('استيراد من ميزان المراجعة', 'Import from the trial balance'),
             'text': T('ارفع ملف ميزان المراجعة Excel بتاع المالية: «معاينة» تعرض الجديد والتحديث والمجموعات غير المعروفة، و«تأكيد الاستيراد» يحفظ.', 'Upload the finance trial-balance Excel: "Preview" shows new, updated and unknown groups; "Confirm import" saves.'),
             'when': T('أول مرة، أو لما المالية تضيف حسابات جديدة.', 'The first time, or when finance adds new accounts.'),
             'warn': T('الاستيراد بيضيف ويحدّث بس، ومبيمسحش حساب. حساب في مجموعة غير معروفة مش بيتضاف.', 'Import only adds and updates; it never deletes an account. An account in an unknown group is not added.'),
             'open_hint': T('لمن له صلاحية تعديل الدليل (ledger.edit).', 'For users allowed to edit the chart (ledger.edit).')},
        ],
        'updated': '2026-12-17',
        'change_note': T('الأعمدة بقت تتحرك: اسحب عنوان العمود لمكان تاني (أو Alt+←/→) والترتيب بيتحفظ ليك؛ «استعادة الترتيب» يرجّعه للأصل.', 'Columns can now be moved: drag a header to a new place (or Alt+←/→); the order is saved for you, and «استعادة الترتيب» restores it.'),
    },
    {
        'key': 'finance.gl_journal',
        'tips': [
            T('علّم المسودات (أو الاستثناءات) بالمربع أو مسافة، وShift+نقر (أو Shift+↑/↓) يعلّم مدى كامل، والمربع في العنوان يعلّم كل الظاهر. شريط الاعتماد / إعادة الترحيل تحت الجدول. الاعتماد بيبعت القيود بترتيب التاريخ ثم الرقم مهما كان ترتيب التعليم، والقيد المرفوض بيفضل معلّم وسببه تحت سطره، والمعتمد بيفضل باهت بجنبه رقمه. إعادة الترحيل بتعيد الفترة كلها مش المحدد بس — الشريط بيكتب الفترة والمصادر. تغيير أي فلتر بيفك التحديد.',
              'Tick drafts (or exceptions) with the box or Space; Shift+click (or Shift+↑/↓) ticks a range and the header box ticks everything shown. The approve / redraft bar sits under the table. Approve sends the entries by date then id whatever order you ticked them in; a refused entry stays ticked with its reason under the row, an approved one stays faded with its number. Redraft re-runs the whole period, not only the ticked rows — the bar writes the period and sources. Changing any filter clears the ticks.'),
            _COLUMN_DRAG_TIP],
        'routes': ['/finance/journal'],
        'title': T('القيود', 'Journal'),
        'summary': T('قيود اليومية: مراجعة المسودات واعتمادها، قيد يدوي جديد، وعكس قيد معتمد. القيد المعتمد مبيتعدلش — بيتصحح بقيد عكسي. الاعتماد بيدي القيد رقم JV-سنة-مسلسل، والسيرفر هو اللي بيقرر التوازن.',
                     'Journal entries: review and approve drafts, key a new manual entry, and reverse an approved one. An approved entry is never edited — it is corrected by a reversing entry. Approval gives the entry a JV-year-serial number; the server decides the balance.'),
        'audience': T('المحاسبون (إنشاء واعتماد) والمدير المالي.', 'Accountants (create and approve) and the finance manager.'),
        'tabs': [
            {'key': 'entries', 'title': T('المسودات والقيود', 'Drafts and entries'),
             'body': T('كل القيود: المسودات الجاية من ترحيل SOFTECH أولاً. افتح أي قيد تشوف سطوره ومصدره، وعدّل أو اعتمد.\n'
                       'الشهر المقفول مبيقبلش ترحيل: الاعتماد فيه بيترفض بـ«الفترة مقفولة»، ولو الشهر بيتقفل دلوقتي بيترفض بـ«الفترة قيد الإقفال» — استنى لما الإقفال يخلص أو الشهر يتفتح.\n'
                       '«تصحيح قيد» هو الطريق لتغيير وصل لشهر مقفول: مسودة في أول شهر مفتوح فيها الفرق بس، وبتشاور على القيد الأصلي. اعتمدها زي أي مسودة. القيد الأصلي مبيتلمسش وأرقام الشهر المقفول زي ما اتقفلت.\n'
                       'قيود الإقفال (بضاعة آخر المدة وعكسها التلقائي وقيود آخر السنة) مينفعش تتعكس أو تتصحح من هنا — الطريق إعادة فتح الشهر. والقيد اللي عليه تصحيحات حية مينفعش يتعكس قبل ما تتعكس تصحيحاته.\n'
                       'لو مسحت مسودة تصحيح أو مستند متأخر أو عكست واحد معتمد، صف «تغيير في فترة مغلقة» بتاعه بيرجع مفتوح في الاستثناءات بالأرقام اللي مستندات المجموعة بتقولها، عشان التغيير ما يضيعش. وعكس قيد في شهر بيتقفل دلوقتي بيترفض بـ«الفترة قيد الإقفال».',
                       'All entries, with the drafts coming from the SOFTECH drafting first. Open one to see its lines and source, edit or approve.\n'
                       'A closed month takes no postings: approving into it is refused with "closed period", and while a month is being closed with "period closing" - wait for the close to finish, or for the month to reopen.\n'
                       'A late correction ("تصحيح قيد") is how a change to a closed month is posted: a draft in the first open month holding only the difference, pointing at the original entry. Approve it like any draft. The original is not touched, and the closed month\'s figures stay as they were closed.\n'
                       'A closing entry (closing stock, its auto-reversal, the year-end entries) cannot be reversed or corrected from here - reopen the month instead. An entry with live corrections cannot be reversed until its corrections are reversed first.\n'
                       'If you delete a correction or late-document draft, or reverse an approved one, its "closed-period change" row opens again in Exceptions with the figures the group\'s documents say now, so the change is not lost. Reversing an entry in a month that is being closed is refused with "period closing".')},
            {'key': 'exceptions', 'title': T('الاستثناءات', 'Exceptions'),
             'body': T('مستندات SOFTECH اللي ما اترحلتش لقيد، مجمّعة بالنوع، وكل نوع له علاجه في الصف ثم «إعادة الترحيل».\n'
                       '• طرف غير مربوط: المستند لمورد/عميل لسه مش مؤكد في «الأطراف» — أكّده أو أنشئ طرفاً.\n'
                       '• حساب غير مربوط: خزينة/بنك أو كود مصروف أو تسوية بطاقات أو فرع تحويل (شركة شقيقة) مالهاش حساب في جداول الربط — اربطها بحساب وفرع.\n'
                       '• المشتريات النقدية بتظهر على مرحلتين (5100 ← 2341 للمورد، و2341 للمورد ← الخزينة)؛ مورد مش مؤكد بيعمل «طرف غير مربوط» لسنده بس وباقي اليوم بيترحل.\n'
                       '• تحويلات «قيد تسوية» 1/1/2026 بين المركز والفروع، وتحويل من المركز مالوش طرف في فرع، والتحويل بين فرعين، بتفضل «لا توجد قاعدة» عن قصد — تتسجل يدوياً. وتسليم نقدية الفروع اليومي للمركز (1302 ↔ 1301)، وزيادة/عجز الوردية 1303، والكوبونات 2354، وتسوية البطاقات للبنك مش موجودين في SOFTECH فبيتسجلوا يدوياً.\n'
                       '• لا توجد قاعدة: مفيش قاعدة بتنطبق على المستند — أضف قاعدة أو وسّع شروط موجودة.\n'
                       '• قاعدتان متعارضتان: قاعدتان بنفس الأولوية بينطبقوا على نفس المستند — فرّق بالأولوية أو الشروط.\n'
                       '• قاعدة غير متوازنة: أسطر القاعدة مبتديش مدين = دائن لهذا المستند — صحّح الأسطر.\n'
                       '• تغيير في فترة مغلقة: مستند اتغيّر في SOFTECH بعد ما شهره اتقفل — مفيش حاجة اتسجلت، والتصحيح بيتعمل «تصحيح قيد» (مسودة بالفرق في أول شهر مفتوح)، والمستند الجديد في شهر مقفول بيتسجل بتاريخ أول شهر مفتوح. بيظهر سطر واحد للقيد كله (على أول مستند فيه) ومعاه قائمة مستنداته، وتصحيح واحد لكل سطر. افتح الصف تلاقي الأسطر اللي هتترحّل (الحساب والفرع والطرف ومدين ودائن) وعدد المستندات ورقم القيد الأصلي، اكتب السبب (مطلوب) واضغط «ترحيل التصحيح في أول شهر مفتوح» (لمن له صلاحية الإنشاء): بتطلع مسودة بالفرق بس ومعاها رابط للقيد في اليومية، والصف بيتقفل. لو للسطر مسودة لسه، الزر مش بيظهر — راجعها أو احذفها من اليومية الأول. لو رفض السيرفر (الشهر اتفتح، مفيش فرق، فيه تصحيح مسودة…) هيقولك السبب.\n'
                       '• مفتاح مصدر مكرر: نفس مستند SOFTECH ظهر مرتين — راجع المصدر قبل أي ترحيل.\n'
                       '• قيد يدوي مختلط (mixed_manual_entry): قيد من يومية المالية فيه حسابات يدوية وحسابات بتيجي من SOFTECH، ومستني قرار المحاسب. إعادة الترحيل مبتلمسوش، والشهر مش هيتقفل غير لما يتضم بكل أسطره أو يتجاهل بسبب. الصف بيعرض أسطره، ويتضم من «إقفال الفترة» › «الاستيراد والمطابقة» عند إعادة رفع الملف (فيه رابط للشاشة دي).\n'
                       '   «حسب النمط» (يظهر لما تختار فلتر «قيد يدوي مختلط»): القيود دي متجمّعة في صف لكل نمط — الدفتر + الحسابات اليدوية + حسابات سوفتيك (حساب الوسيط 2354 مش داخل في النمط) — بعددها وإجماليها ومن–إلى وأمثلة من بياناتها. اضغط الصف واختار «استيراد الكل كقيود» (مسودة لكل قيد من أسطره زي ما هي، كل سطر على فرعه، ومحدش بيعتمد حاجة) أو «تجاهل الكل» بسبب مكتوب، وبعدين «تأكيد». لو العدد اتغيّر من ساعة ما فتحت الشاشة، السيرفر بيرفض والقائمة بتتحدّث. قيد اترفض (زي شهر مقفول) بيفضل مفتوح والباقي بيتعمل. القرار لمن له صلاحية الإنشاء.\n'
                       '   الأزواج اللي المالية بتسجلها بإيدها رغم إنها على حسابات مربوطة (زي 1302↔1301) بتتستورد كقيود يدوية من قائمة المالية نفسها (الإعداد gl_import_manual_account_sets) — المالية هي اللي بتحدد القائمة دي. ولو فيه قيد تاني بنفس التاريخ والفرع والحسابات والمبلغ (زي تحويل اترحّل من SOFTECH)، الاستيراد بيقف عنده لحد ما المحاسب يقرر يضمه. ولو قيد اتغير في ملف جديد بعد ما اتستورد، مش بيتكرر: اعكس أو امسح القيد القديم وبعدين استورد تاني.\n'
                       '• خطأ في الدفتر: رفض الدفتر القيد (حساب موقوف، تاريخ قبل 1/1/2026…) — اقرأ الرسالة وصحّحها.\n'
                       '• قيد عدّله محاسب: لو محاسب عدّل مسودة بإيده وبعدين المستند اتغيّر في SOFTECH، الترحيل مبيلمسش تعديله — بيظهر «خطأ في الدفتر». اضغط «معالجة» تشوف جنب بعض «القيد بعد تعديلك» و«نسخة سوفتيك الجديدة» والفروق متظللة، واختار:\n'
                       '   – «اعتماد نسخة سوفتيك»: القيد بيترحّل تاني من SOFTECH فوراً (المسودة تتستبدل؛ المعتمد في شهر مفتوح يتعكس وتتعمل مسودة جديدة). تعديلك القديم مبقاش يحميه، لكن أي تعديل جديد بعدها محمي تاني.\n'
                       '   – «إبقاء تعديلي»: القيد يفضل زي ما عدّلته ومحدش يلمسه — لحد ما المستند يتغير في SOFTECH تاني، ساعتها بيسألك تاني.\n'
                       '   لو الترحيل اللي بيبدأ بعد «اعتماد نسخة سوفتيك» فشل، المستندات بتستنى لحد ما تضغط «تحديث الآن» (أو الترحيل اليومي). «إبقاء تعديلي» مش متاح وترحيل شغال، ولو نسخة سوفتيك اتغيرت وإنت بتراجع هيطلب منك تراجعها تاني.\n'
                       '   القرار لمن له صلاحية الاعتماد، والملاحظة اختيارية، وبيتسجل مين قرر وإمتى. لو حساب بيطلع غلط كل مرة، صلّحه في «قواعد الترحيل» أو جداول الربط مرة واحدة بدل ما تعدّل كل مسودة.\n'
                       '• مصروف من غير سند صرف: لو مفيش سند صرف مصروفات (-120) لنفس الفرع وفي حدود 31 يوم من تاريخ المصروف، بيظهر «حساب غير مربوط».\n'
                       'الاستثناء المعالج بيتحل لوحده عند إعادة الترحيل؛ «تجاهل» بسبب لما المستند ميتسجلش عن قصد.',
                       'SOFTECH documents that did not become an entry, grouped by kind; each kind has its fix in the row, then "Redraft".\n'
                       '• Unmapped party: the document is for a supplier/customer not yet confirmed in "Parties" — confirm it or create one.\n'
                       '• Unmapped account: a cash box/bank, expense code, card clearing or transfer branch (sister company) with no account in the maps — map it to an account and branch.\n'
                       '• Cash purchases show in two legs (5100 → 2341 for the supplier, and 2341 for the supplier → the cash box); an unconfirmed supplier makes "Unmapped party" for its voucher only and the rest of the day drafts.\n'
                       '• The 1-1-2026 «قيد تسوية» transfers between head office and branches, a head-office transfer with no branch leg, and a transfer between two branches stay "No rule" on purpose — key them by hand. Daily branch cash handovers to head office (1302 ↔ 1301), shift over/short 1303, coupons 2354 and card settlement to the bank are not in SOFTECH, so they are keyed by hand.\n'
                       '• No rule: no rule matches the document — add a rule or widen an existing one.\n'
                       '• Ambiguous rule: two rules with the same priority match the same document — separate them by priority or conditions.\n'
                       '• Unbalanced rule: the rule lines do not give debit = credit for this document — fix the lines.\n'
                       '• Closed-period change: a SOFTECH document changed after its month was closed — nothing was posted; it is corrected with a late correction ("تصحيح قيد", a draft holding the difference in the first open month), and a brand-new document in a closed month is drafted dated the first open month. One row covers the whole entry (on its first document) and lists its documents, with one correction per row. Open the row to see the lines that will post (account, branch, party, debit, credit), the number of documents and the original entry; write the reason (required) and press "Post the correction in the first open month" (needs create permission): a draft holding only the difference appears with a link to it in the journal, and the row closes. If the group already has a draft, the button is not shown - review or delete that draft in the journal first. If the server refuses (month reopened, nothing to correct, a draft correction exists...) it says why.\n'
                       '• Duplicate source key: the same SOFTECH document appeared twice — check the source before drafting.\n'
                       '• Mixed manual entry (mixed_manual_entry): an entry from finance\'s journal on both manual accounts and accounts SOFTECH feeds, waiting for an accountant. "Redraft" leaves it alone, and the month cannot close until it is included with all its lines or ignored with a reason. The row shows its lines; it is included from "Period close" > "Import and compare" when the file is uploaded again (the row links there).\n'
                       '   "By pattern" (shown when the "Mixed manual entry" filter is on): these entries grouped one row per pattern - the book + the manual accounts + the SOFTECH accounts (the link account 2354 is left out) - with count, total, date range and sample descriptions. Click a row and choose "Import all as entries" (a draft per entry from its own lines, each line on its own branch; nothing is approved) or "Ignore all" with a written reason, then "Confirm". If the count changed since the screen loaded the server refuses and the list refreshes. An entry that is refused (e.g. a closed month) stays open and the others go through. The decision needs create rights.\n'
                       '   Pairs finance keys by hand although their accounts are mapped (such as 1302↔1301) import as manual entries from finance\'s own list (the setting gl_import_manual_account_sets) — finance owns that list. If another entry has the same date, branch, accounts and amount (such as a transfer drafted from SOFTECH), the import stops at it until an accountant decides to include it. If an entry changed in a newer file after it was imported, it is not doubled: reverse or delete the old entry, then import again.\n'
                       '• Ledger error: the ledger refused the entry (stopped account, date before 1-1-2026…) — read the message and fix it.\n'
                       '• Entry edited by an accountant: if someone edited a draft by hand and the SOFTECH document then changed, drafting leaves the edit alone — a "Ledger error" appears. Press "Handle" to see "The entry after your edit" next to "The new SOFTECH version", differences highlighted, and choose:\n'
                       '   – "Accept the SOFTECH version": the entry is redrafted from SOFTECH at once (a draft is replaced; an approved entry in an open month is reversed and a new draft made). Your old edit no longer protects it, but any new edit after that is protected again.\n'
                       '   – "Keep my edit": the entry stays as you edited it and nothing touches it — until the SOFTECH document changes again, then you are asked again.\n'
                       '   If the run that starts after "Accept the SOFTECH version" fails, the documents wait until you press "Refresh now" (or the daily drafting). "Keep my edit" is not available while a run is going, and if the SOFTECH version changed while you were reviewing you are asked to review it again.\n'
                       '   The decision needs approve permission, the note is optional, and who decided and when is logged. If an account comes out wrong every time, fix it once in "Posting rules" or the maps instead of editing each draft.\n'
                       '• Expense without a payment voucher: with no expense voucher (-120) on the same branch within 31 days of the expense date, it shows as "Unmapped account".\n'
                       'A handled exception resolves itself on redraft; "Ignore" with a reason when the document is deliberately not posted.')},
        ],
        'tour': [
            {'target': 'finance-gl-journal-freshness', 'label': T('شريط الحداثة · ترحيل الآن', 'Freshness bar · Draft now'),
             'text': T('بيقول آخر مرة اترحلت فيها مستندات SOFTECH كمسودات. «تحديث الآن» يرحّل الفترة المختارة فوراً ويعرض التقدم.', 'Shows when SOFTECH documents were last drafted. "Refresh now" drafts the chosen range at once and shows progress.'),
             'warn': T('الترحيل التلقائي اليومي متوقف حتى يفعّله المدير. «تحديث الآن» شغال في أي وقت.', 'Automatic daily drafting is off until the manager turns it on. "Refresh now" works at any time.'),
             'more': T('• المدى الافتراضي من أول الشهر لحد النهارده، ومينفعش يبدأ قبل 1/1/2026.\n• لو في ترحيل شغال (الجدولة أو شخص تاني) هتظهر «يعمل بالفعل» ومتتكررش.\n• بيخلّق مسودات بس — مبيعتمدش أي قيد.\n• الزر لمن له صلاحية الإنشاء (ledger.create).',
                       '• The default range is the start of this month to today, and it cannot start before 1-1-2026.\n• If a run is already going (the scheduler or someone else) you see "already running" and nothing is duplicated.\n• It creates drafts only — it never approves an entry.\n• The button is for users allowed to create (ledger.create).'),
             'open_hint': T('لمن له صلاحية الإنشاء (ledger.create).', 'For users allowed to create (ledger.create).')},
            {'target': 'finance-gl-exceptions-grid', 'label': T('الاستثناءات', 'Exceptions'),
             'text': T('مجمّعة بالنوع. اضغط «معالجة» على الصف لتصلحه في مكانه، أو اتجاهله بسبب، أو حدّد عدة صفوف واضغط «إعادة الترحيل» في الشريط تحت الجدول.', 'Grouped by kind. Press "Handle" on a row to fix it in place, ignore it with a reason, or tick several rows and press "Redraft".'),
             'more': T('• طرف غير مربوط: أكّد الطرف المقترح أو أنشئ طرفاً جديداً.\n• حساب غير مربوط: اربط القيمة بحساب وفرع.\n• لا توجد قاعدة / قاعدتان: يفتح محرر القاعدة بشروط المستند.\n• تغيير في فترة مغلقة: افتح الصف، اكتب السبب واضغط «ترحيل التصحيح» والزرار بيقول التاريخ اللي هيتسجل بيه (مسودة بالفرق، واحدة لكل سطر). لو القيد الأصلي اتعكس، المجموعة تترحل كاملة كمستند متأخر. لو الشهر اتفتح تاني، مفيش زرار: حدد الصف واضغط «إعادة الترحيل». ولو للمجموعة مسودة، راجعها أو احذفها الأول.\n• قيد عدّله محاسب: النسختين جنب بعض و«اعتماد نسخة سوفتيك» أو «إبقاء تعديلي».\n• أسهم وSpace وEnter وCtrl+A للتنقل والتحديد.',
                       '• Unmapped party: confirm the proposed party or create one.\n• Unmapped account: map the value to an account and branch.\n• No rule / two rules: opens the rule editor with the document conditions.\n• Closed-period change: open the row, write the reason and press "Post the correction in the first open month" (a draft holding the difference, one per row).\n• Entry edited by an accountant: both versions side by side, then "Accept the SOFTECH version" or "Keep my edit".\n• Arrows, Space, Enter and Ctrl+A to move and select.'),
             'open_hint': T('تبويب «الاستثناءات».', 'The "Exceptions" tab.')},
            {'target': 'finance-gl-journal-filters', 'label': T('الفلاتر · قيد يدوي', 'Filters · Manual entry'),
             'text': T('الحالة (المسودات أولاً)، الدفتر، التاريخ، الفرع، المصدر، كود الحساب، والبحث. «+ قيد يدوي» يفتح قيد فاضي.', 'Status (drafts first), book, dates, branch, source, account code and search. "+ Manual entry" opens a blank entry.'),
             'more': T('• الحالة والدفتر والفرع والمصدر تقبل أكثر من اختيار معاً؛ لا شىء معلّم = الكل. الفرع والمصدر بيفلتروا تبويب الاستثناءات كمان.\n• اضغط أي صف يفتح القيد في لوحة جانبية.\n• في اللوحة: التاريخ، الدفتر، البيان، والأسطر (الحساب، الفرع، الطرف، مدين، دائن، البيان، رقم الشيك، الاستحقاق).\n• إجمالي المدين والدائن والفرق بيتحدثوا وإنت بتكتب — للعرض بس.\n• المبلغ موجب وبرقمين عشريين بالكتير، وإلا السيرفر يرفض.',
                       '• Status, book, branch and source take several choices at once; nothing ticked = all. Branch and source also filter the Exceptions tab.\n• Click any row to open the entry in a side panel.\n• In the panel: date, book, description and lines (account, branch, party, debit, credit, description, cheque no., due date).\n• Debit, credit and difference totals update as you type — display only.\n• Amounts must be positive with at most two decimals, or the server refuses.')},
            {'target': 'finance-gl-journal-approve', 'label': T('اعتماد المحدد', 'Approve selected'),
             'text': T('علّم المسودات (مسافة أو Ctrl+A) واضغط «اعتماد المحدد» في الشريط تحت الجدول (أقصى ٥٠٠ في المرة)؛ سبب رفض أي قيد بيظهر على سطره.', 'Tick drafts (Space or Ctrl+A) and press "Approve selected" in the bar under the table (at most 500 at a time); the reason any entry is refused shows on its row.'),
             'warn': T('القيد المعتمد مبيتعدلش ولا يتمسح — التصحيح بقيد عكسي بس.', 'An approved entry cannot be edited or deleted — only reversed.'),
             'open_hint': T('لمن له صلاحية الاعتماد (ledger.approve). علّم مسودة وهيظهر الشريط.', 'For users allowed to approve (ledger.approve). Tick a draft and the bar appears.')},
        ],
        'hints': [
            {'target': 'finance-gl-entry-source', 'label': T('مصدر القيد', 'Entry source'),
             'text': T('للقيود المرحّلة من SOFTECH: المستندات اللي اتجمعت في القيد (مفتاح SOFTECH، التاريخ، الفرع، المبالغ، النسخة) والقاعدة اللي بنته.', 'For entries drafted from SOFTECH: the documents grouped into the entry (SOFTECH key, date, branch, amounts, version) and the rule that built it.'),
             'warn': T('فاتورة مشتريات ملهاش رأس في SOFTECH مكتوب عليها «ضريبة ناقصة».',
                       'A purchase invoice with no SOFTECH header is marked "VAT missing".'),
             'open_hint': T('افتح قيداً مرحّلاً من SOFTECH.', 'Open an entry drafted from SOFTECH.')},
            {'target': 'finance-gl-entry-lines', 'label': T('أسطر القيد', 'Entry lines'),
             'text': T('كل سطر في جانب واحد (مدين أو دائن). اكتب كود أو اسم الحساب واختار. لو الحساب محتاج فرع أو طرف هتظهر ملاحظة.', 'Each line is on one side (debit or credit). Type an account code or name and pick. A note shows if the account needs a branch or a party.'),
             'open_hint': T('افتح قيداً أو «+ قيد يدوي».', 'Open an entry or "+ Manual entry".')},
            {'target': 'finance-gl-entry-totals', 'label': T('إجمالي المدين · الدائن · الفرق', 'Debit · Credit · Difference'),
             'text': T('للمتابعة وإنت بتكتب. الاعتماد بيرفض أي قيد مش متزن، والسيرفر هو اللي بيحسب.', 'For checking as you type. Approval refuses any unbalanced entry; the server does the sums.'),
             'warn': T('سطر فيه مبلغ ومن غير حساب: «✓ متوازن» مبتظهرش، والسيرفر بيرفض القيد لحد ما تختار الحساب.',
                       'A line with an amount but no account: "✓ Balanced" does not show, and the server refuses the entry until you choose one.'),
             'open_hint': T('افتح قيداً أو «+ قيد يدوي».', 'Open an entry or "+ Manual entry".')},
        ],
        'updated': '2026-12-18',
        'change_note': T('اعتماد القيود بقى من شريط التحديد المشترك تحت الجدول: القيود بتتعتمد بترتيب التاريخ ثم الرقم مهما كان ترتيب التعليم، والحد ٥٠٠ في المرة، والقيد المرفوض أو اللي مجاوبش السيرفر عليه بيفضل معلّم وسببه تحت سطره.', 'Approving entries now uses the shared selection bar under the table: entries are approved by date then id whatever order you ticked them in, at most 500 at a time, and an entry that is refused or gets no answer stays ticked with its reason under the row.'),
    },
    {
        'key': 'finance.gl_parties',
        'tips': [_COLUMN_DRAG_TIP],
        'routes': ['/finance/parties'],
        'title': T('الأطراف', 'Parties'),
        'summary': T('ربط موردي وعملاء المالية (كودهم في دفتر الأستاذ) بأشخاص SOFTECH. الترحيل التلقائي مبيستخدمش طرفاً غير «مؤكد» — فأي مستند لطرف غير مؤكد بيروح للاستثناءات، وباقي المستندات بتتسجل عادي. المطابقة اقتراح بالاسم والمالية هي اللي تؤكد.',
                     "Links finance's suppliers and customers (their ledger code) to SOFTECH people. Automatic drafting never uses a party that is not confirmed — a document for an unconfirmed party becomes an exception while the other documents draft normally. Matching is a proposal by name; finance confirms."),
        'audience': T('المحاسبون (تأكيد: ledger.approve) والمدير المالي (استيراد واقتراح: ledger.edit).', 'Accountants (confirm: ledger.approve) and the finance manager (import and propose: ledger.edit).'),
        'tour': [
            {'target': 'finance-gl-parties-propose', 'label': T('استيراد · اقتراح المطابقة', 'Import · Propose matches'),
             'text': T('ارفع ملف أطراف الحسابات (Excel) ثم «اقتراح المطابقة» يقترح لكل طرف شخص SOFTECH بنفس الاسم.', 'Upload the party Excel from the accounts file, then "Propose matches" suggests a SOFTECH person with the same name for each party.'),
             'more': T('• المطابقة بالاسم العربي بعد التوحيد (همزات، ياء/ألف مقصورة، مسافات): «تطابق تام» أو «تطابق كلمات».\n• ده اقتراح بس — مفيش طرف بيبقى مؤكد من غير ضغطتك.\n• الاستيراد يضيف ويحدّث ومبيمسحش، وإعادة تشغيله آمنة.\n• شيتات 2020 الرئيسية (الموردين/الموظفين/العملاء) بتتخطى هنا ويتقال عددها — بتتستورد بأمر import_gl_parties --create-only بس، ومبتغيّرش اسم طرف موجود.\n• الزرّان لمن له صلاحية التعديل (ledger.edit).',
                       '• Matching is on the normalised Arabic name (hamza, alef/yeh variants, spaces): "exact" or "word match".\n• It is a proposal only — no party becomes confirmed without your click.\n• Import adds and updates and never deletes; running it again is safe.\n• The 2020 master sheets (suppliers/employees/customers) are skipped here and counted — they are imported only by the import_gl_parties --create-only command, which never renames an existing party.\n• Both buttons are for users allowed to edit (ledger.edit).'),
             'open_hint': T('لمن له صلاحية التعديل (ledger.edit).', 'For users allowed to edit (ledger.edit).')},
            {'target': 'finance-gl-parties-confirm-upload', 'label': T('تأكيد من ملف المراجعة', 'Confirm from the review sheet'),
             'text': T('ارفع ملف المقترحات بعد ما تملا «الكود المعتمد»: «معاينة» تعرض اللي هيتأكد واللي مرفوض، و«تأكيد» يأكد الصفوف السليمة بس.', 'Upload the suggestions sheet once «الكود المعتمد» is filled: "Preview" shows what will be confirmed and what is refused; "Confirm" confirms only valid rows.'),
             'more': T('• الأعمدة المطلوبة: «النوع» (عميل / مورد) و«كود المالية» و«الكود المعتمد».\n• صف «الكود المعتمد» فيه فاضي = لسه متراجعش، وبيتجاهل.\n• المعاينة مبتسجلش حاجة.\n• كود مالية جديد بيتضاف باسمه من عمود «اسم المالية» ويتأكد.\n• «اسم مختلف»: اسم الملف مالوش أي كلمة مشتركة مع الاسم المسجل، فمبيتأكدش — راجعه من الجدول.\n• مرفوض لو: مؤكد على كود SOFTECH تاني، أو نفس الكود متكرر في الملف أو مربوط بطرف تاني.\n• كل تأكيد بيتسجل لوحده (من/إمتى) زي التأكيد اليدوي.',
                       '• Required columns: «النوع» (customer / supplier), «كود المالية» and «الكود المعتمد».\n• A row with an empty «الكود المعتمد» is not reviewed yet and is skipped.\n• Preview saves nothing.\n• A new finance code is added under its «اسم المالية» name and confirmed.\n• "Different name": the sheet name shares no word with the recorded name, so it is not confirmed — review it on the grid.\n• Refused when: it is confirmed to another SOFTECH code, or the code repeats in the file or belongs to another party.\n• Each confirmation is logged on its own (who, when), like a manual one.'),
             'warn': T('التأكيد بيحدد على أي حساب طرف هيتسجل كل مستند مستقبلي — راجع الصفوف الضعيفة قبل الرفع.', 'Confirming decides which party account every future document posts to — review the weak rows before uploading.'),
             'open_hint': T('لمن له صلاحية الاعتماد (ledger.approve).', 'For users allowed to approve (ledger.approve).')},
            {'target': 'finance-gl-parties-grid', 'label': T('جدول الأطراف', 'Parties table'),
             'text': T('كل طرف بنوعه وكوده واسمه وحالته (غير مربوط · مقترح · مؤكد · مرفوض). Enter يؤكد المقترح، و«رفض» يرفضه.', 'Each party with its type, code, name and status (unmapped · proposed · confirmed · rejected). Enter confirms the proposal and "Reject" rejects it.'),
             'more': T('• الفلاتر: النوع (مورد/عميل/موظف/شريك/أخرى) والحالة — كل واحد يقبل أكثر من اختيار — والبحث.\n• المقترح بيظهر معاه شخص SOFTECH وأساس الاقتراح — راجع الاسم قبل التأكيد.\n• بعد التأكيد، «إعادة الترحيل» في تبويب الاستثناءات بالقيود بيحوّل مستندات «طرف غير مربوط» لمسودات.\n• طرف مؤكد بكود SOFTECH معيّن مبيتأكدش لشخص تاني.\n• كل تأكيد/رفض/تعديل اسم بيتسجل (من/إمتى).',
                       '• Filters: type (supplier/customer/employee/partner/other) and status — each takes several choices — and search.\n• A proposal shows the SOFTECH person and the basis — check the name before confirming.\n• After confirming, "Redraft" in the Journal exceptions tab turns "unmapped party" documents into drafts.\n• A party confirmed to one SOFTECH code cannot be confirmed to another person.\n• Every confirm / reject / rename is logged (who, when).'),
             'warn': T('التأكيد بيحدد على أي حساب طرف هيتسجل كل مستند مستقبلي — تأكد من الاسم.', 'Confirming decides which party account every future document posts to — check the name.')},
        ],
        'updated': '2026-12-17',
        'change_note': T('الأعمدة بقت تتحرك: اسحب عنوان العمود لمكان تاني (أو Alt+←/→) والترتيب بيتحفظ ليك؛ «استعادة الترتيب» يرجّعه للأصل.', 'Columns can now be moved: drag a header to a new place (or Alt+←/→); the order is saved for you, and «استعادة الترتيب» restores it.'),
    },
    {
        'key': 'finance.gl_rules',
        'tips': [_COLUMN_DRAG_TIP],
        'routes': ['/finance/rules'],
        'title': T('قواعد الترحيل', 'Posting rules'),
        'summary': T('القواعد اللي بتحوّل مستندات SOFTECH لقيود مسودة على حسابات المالية، وجداول الربط (خزينة/بنك ← حساب وفرع، مصروف ← حساب، تسوية البطاقات). التعديل ما بيغيّرش الماضي: كل حفظ بيعمل إصدار جديد ساري من تاريخ، والإصدار القديم يفضل مقروء. مفيش حذف.',
                     'The rules that turn SOFTECH documents into draft entries on the finance accounts, and the mapping tables (cash box / bank → account and branch, expense → account, card clearing). Editing never rewrites the past: every save makes a new version effective from a date and the old one stays readable. Nothing is deleted.'),
        'audience': T('المدير المالي (تعديل: ledger.edit) والمحاسبون (عرض).', 'The finance manager (edit: ledger.edit) and accountants (view).'),
        'tabs': [
            {'key': 'rules', 'title': T('القواعد', 'Rules'),
             'body': T('قاعدة لكل نوع مستند: الشروط (فرع، نوع، دفع…)، التجميع (مستند · فرع/يوم · طرف/يوم)، الدفتر، الأولوية، والأسطر (مدين/دائن، الحساب، الفرع، الطرف، المبلغ من حقل مسموح). «تجربة» تعرض القيود اللي كانت هتتعمل لفترة من غير ما تسجّل حاجة.\n'
                       '• المشتريات النقدية (supplier.cash) بتتسجل على مرحلتين زي دفتر النقدية: من 5100 إلى 2341 للمورد، ثم من 2341 للمورد إلى الخزينة — فحساب 2341 بيبيّن كل مورد نقدي، سطرين لكل مورد في الفرع/اليوم، والبيان فيه المورد وملاحظة السند (غالباً رقم الفاتورة).\n'
                       '• تحويلات النقدية بين المركز والفروع: في الفرع من/إلى 2404 قصاد خزينته، وفي المركز من/إلى حساب الشركة الشقيقة للفرع (ربط «شركة شقيقة») قصاد خزينة المركز. تحويل خزينة ↔ بنك بيتسجل قصاد ربط البنك للطرف التاني، والطرف المسجل على البنك نفسه بيتجاهل دايماً عشان ميتسجلش مرتين. تحويل من المركز مالوش طرف في أي فرع، والتحويل بين فرعين، بيظهروا استثناءات «لا توجد قاعدة» تتسجل يدوياً. تحويلات «قيد تسوية» 1/1/2026 بتفضل استثناءات.\n'
                       '• فواتير موردي المركز (purchases.hq): من 5104 بالصافي ومن 2363 بضريبة الفاتورة في SOFTECH، إلى 2341 للمورد بإجمالي الفاتورة. فاتورة من غير ضريبة مالهاش سطر 2363، وفاتورة ملهاش رأس في SOFTECH بتتسجل كلها على 5104 ومكتوب عليها «ضريبة ناقصة» في المصدر وعددها في نتيجة الترحيل. لو SOFTECH مرجعش أي رؤوس لشهر فيه فواتير، قراءة المشتريات بتفشل والترحيل «جزئي» ومفيش قيد بيتغير. مرتجعات المشتريات زي ما هي (من 2341 إلى 5105 بالقيمة كلها).\n'
                       '• قاعدة بيانات اتعمل لها seed قبل 5/11/2026 بتفضل على القواعد القديمة (المشتريات النقدية سطرين، وفواتير المركز من غير ضريبة) لحد ما المالية تعدّلها هنا؛ حقلي «net» و«vat» متاحين في المحرر.\n'
                       '• تنبيه: تعديل قاعدة فواتير المركز القديمة (أو أي قاعدة) بيأثر على أول ترحيل بعده للفترة اللي بيغطيها: القيود المعتمدة في الشهور المفتوحة بتتعكس وترجع مسودات تتعتمد تاني، والشهور المقفولة بيطلع لها استثناء «تغيير في فترة مغلقة». عدّل وأنت عارف الفترة اللي هترحّلها.',
                       'One rule per document type: conditions (branch, kind, payment…), grouping (document · branch/day · party/day), book, priority and lines (debit/credit, account, branch, party, amount from an allowed field). "Test" shows the entries that would be made for a range without saving anything.\n'
                       '• Cash purchases (supplier.cash) post in two legs like the finance cash book: Dr 5100 / Cr 2341 for the supplier, then Dr 2341 for the supplier / Cr the cash box — so 2341 shows every cash supplier, a pair of lines per supplier per branch/day, described with the supplier and the voucher note (usually the invoice no.).\n'
                       '• Cash transfers between head office and branches: at the branch Dr/Cr 2404 against its box; at head office Dr/Cr the branch\'s sister-company account ("Sister company" map) against the head-office box. A box ↔ bank transfer posts against the bank map of the other side; the leg recorded on the bank itself is always skipped so it is never posted twice. A head-office transfer with no branch leg, and a transfer between two branches, show as "No rule" exceptions to key by hand. The 1-1-2026 «قيد تسوية» transfers stay exceptions.\n'
                       '• Head-office supplier invoices (purchases.hq): Dr 5104 with the net and Dr 2363 with the SOFTECH invoice VAT, Cr 2341 for the supplier with the whole invoice. An invoice without VAT has no 2363 line; an invoice with no SOFTECH header posts everything to 5104, is flagged "VAT missing" in its source and is counted on the drafting result. If SOFTECH returns no headers at all for a month that has invoices, the purchases read fails, the run is "partial" and no entry changes. Purchase returns are unchanged (Dr 2341 / Cr 5105 with the full value).\n'
                       '• A database seeded before 5-11-2026 keeps the old rules (two-line cash purchases, head-office invoices without VAT) until finance edits them here; the "net" and "vat" fields are offered in the editor.\n'
                       '• Warning: editing the old head-office invoice rule (or any rule) affects the next drafting run over the dates it covers: approved entries in open months are reversed and come back as drafts to approve again, and closed months raise a "closed period change" exception. Edit knowing which period you will draft.')},
            {'key': 'maps', 'title': T('جداول الربط', 'Maps'),
             'body': T('خزينة/بنك SOFTECH ← حساب المالية والفرع (فرع الخزينة هو فرع القيد)، أكواد المصروف ← حساب، تسوية البطاقات، و«شركة شقيقة»: كود فرع SOFTECH ← حساب الشركة الشقيقة في المالية (130 علياء 2408، 140 الجيزة 2413، 150 عين شمس 2405، 160 باب الحديد 2406، 170 محسن 2417) على المركز الرئيسي، للتحويلات النقدية بين المركز والفروع. أي قيمة من SOFTECH من غير ربط بتتحول لاستثناء «حساب غير مربوط». كل تعديل بيتسجل بالقبل والبعد.',
                       'SOFTECH cash box / bank → finance account and branch (the box branch is the entry branch), expense codes → account, card clearing, and "Sister company": SOFTECH branch code → the finance sister-company account (130 Aliaa 2408, 140 Giza 2413, 150 Ain Shams 2405, 160 Bab El Hadid 2406, 170 Mohsen 2417) at head office, for cash transfers between head office and branches. Any SOFTECH value without a map becomes an "unmapped account" exception. Every change is logged with before and after.')},
        ],
        'tour': [
            {'target': 'finance-gl-rules-grid', 'label': T('جدول القواعد', 'Rules table'),
             'text': T('كل قاعدة بكودها وإصدارها ونوع المصدر والتجميع والأولوية والتواريخ. اضغط صف يفتح المحرر.', 'Each rule with its code, version, source type, grouping, priority and dates. Click a row to open the editor.'),
             'more': T('• فلتر «كل المصادر» يقبل أكثر من مصدر معاً، وجنبه «النشطة فقط».\n• لما قاعدتين تنطبقان على نفس المستند بنفس الأولوية يتسجل استثناء «قاعدتان متعارضتان» ولا يترحل شيء — غيّر الأولوية أو الشروط.\n• القاعدة بإجراء «تجاهل» بتعلّم المستند «متجاهل» عن قصد.\n• «+ قاعدة جديدة» تبدأ من 1/1/2026.\n• القواعد الأولى بتيجي من أمر seed_gl_drafting؛ القاعدة اللي حسابها مش موجود في الدليل بتتخطى.',
                       '• The "All sources" filter takes several sources at once, next to "Active only".\n• When two rules match one document at the same priority, an "ambiguous rule" exception is raised and nothing is drafted — change the priority or the conditions.\n• A rule whose action is "skip" marks the document skipped on purpose.\n• "+ New rule" starts from 1-1-2026.\n• The first rules come from the seed_gl_drafting command; a rule whose account is not in the chart is skipped.')},
            {'target': 'finance-gl-rule-editor', 'label': T('محرر القاعدة', 'Rule editor'),
             'text': T('الشروط والتجميع والأسطر. الحفظ بيعمل إصدار جديد ساري من أول الشهر الحالي، والقديم بيتقفل قبله بيوم.', 'Conditions, grouping and lines. Saving makes a new version effective from the first of the current month, and the old one closes the day before.'),
             'more': T('• المبلغ يُختار من حقول ثابتة للمصدر — لا معادلات ولا ذكاء اصطناعي.\n• مبلغ سالب بينقل السطر للجانب التاني؛ السطر الصفري بيتشال.\n• لازم القيد يتوازن، وإلا استثناء «قاعدة غير متوازنة» بدل مسودة.\n• الفرع: ثابت، فرع المستند، المركز الرئيسي، أو فرع الخزينة من جدول الربط.\n• المستندات قبل «ساري من» محتفظة بقيودها؛ إعادة الترحيل بتمس الأيام من التاريخ ده فقط.',
                       '• Amounts are picked from fixed fields of the source — no formulas, no AI.\n• A negative amount moves the line to the other side; a zero line is dropped.\n• The entry must balance, else an "unbalanced rule" exception instead of a draft.\n• Branch: fixed, the document branch, head office, or the cash box branch from the map.\n• Documents before "effective from" keep their entries; a redraft only touches days from that date.'),
             'warn': T('تعديل قاعدة بيأثر على المسودات الجاية بس؛ القيود المعتمدة بتتصحح بقيد عكسي.', 'Editing a rule affects future drafts only; approved entries are corrected by a reversing entry.'),
             'open_hint': T('افتح قاعدة من الجدول أو «+ قاعدة جديدة».', 'Open a rule from the table or "+ New rule".')},
            {'target': 'finance-gl-rule-test', 'label': T('تجربة القاعدة', 'Test the rule'),
             'text': T('اختار فترة واضغط «تجربة»: بتقرأ SOFTECH للقراءة فقط وتعرض القيود المتوقعة وأي استثناء — من غير حفظ.', 'Pick a range and press "Test": it reads SOFTECH read-only and shows the expected entries and any exception — nothing is saved.'),
             'more': T('• المدى الأقصى 31 يوماً.\n• التجربة بتستخدم نص القاعدة الحالي في المحرر حتى لو لسه ما اتحفظش.\n• راجع مجموع المدين = الدائن والفروع قبل الحفظ.',
                       '• The range is at most 31 days.\n• The test uses the rule text currently in the editor even if not yet saved.\n• Check debit = credit and the branches before saving.'),
             'open_hint': T('داخل محرر القاعدة.', 'Inside the rule editor.')},
            {'target': 'finance-gl-maps-grid', 'label': T('جداول الربط', 'Maps table'),
             'text': T('كل قيمة من SOFTECH (خزينة/بنك، كود مصروف، تسوية بطاقات) مع حساب المالية والفرع. عدّل في الصف.', 'Each SOFTECH value (cash box/bank, expense code, card clearing) with its finance account and branch. Edit in the row.'),
             'more': T('• خزائن الفروع بتاخد فرعها؛ حسابات البنوك بتتسجّل على المركز الرئيسي (شركة الرزيقي).\n• خريطة بنك/بطاقات/شركة شقيقة من غير فرع بتترفض (مفيش فرع فاضي في سطر القيد)؛ الشركة الشقيقة فرعها المركز الرئيسي.\n• قيم SOFTECH الناقصة اللي جايبة استثناءات بتظهر مظللة.\n• التعديل بيتسجل بالقبل والبعد، ثم «إعادة الترحيل» تطبقه.',
                       '• Branch cash boxes take their own branch; bank accounts post to head office (the company).\n• A bank/card/sister-company map without a branch is refused (no empty branch on an entry line); a sister company takes head office.\n• SOFTECH values missing a map that cause exceptions are highlighted.\n• The edit is logged with before and after; then "Redraft" applies it.'),
             'open_hint': T('تبويب «جداول الربط».', 'The "Maps" tab.')},
        ],
        'updated': '2026-12-17',
        'change_note': T('الأعمدة بقت تتحرك: اسحب عنوان العمود لمكان تاني (أو Alt+←/→) والترتيب بيتحفظ ليك؛ «استعادة الترتيب» يرجّعه للأصل.', 'Columns can now be moved: drag a header to a new place (or Alt+←/→); the order is saved for you, and «استعادة الترتيب» restores it.'),
    },
    {
        'key': 'finance.gl_trial_balance',
        'routes': ['/finance/trial-balance'],
        'title': T('ميزان المراجعة', 'Trial balance'),
        'summary': T('لكل حساب (أو مجموعة): رصيد أول المدة، حركة الفترة، ورصيد آخر المدة مدين ودائن — من القيود المعتمدة بس. الإجمالي لازم يكون متوازن.',
                     'For each account (or group): opening balance, period movement and closing balance as debit and credit — from approved entries only. The totals must balance.'),
        'audience': T('المحاسبون والمدير المالي.', 'Accountants and the finance manager.'),
        'tour': [
            {'target': 'finance-gl-tb-period', 'label': T('الفترة', 'Period'),
             'text': T('شهر، ربع، سنة، أو من/إلى مخصص. جنبها الفرع، بالحساب أو بالمجموعة، وزر Excel.', 'Month, quarter, year or a custom from/to. Next to it: branch, by account or by group, and the Excel button.'),
             'more': T('• المسودات مبتدخلش في الميزان؛ القيد المعكوس وعكسه بيلغوا بعض.\n• اضغط كود الحساب يفتح كشف الحساب لنفس الفترة.\n• صف الإجمالي بيقول «متوازن» أو «غير متوازن».',
                       '• Drafts never count; a reversed entry and its reversal cancel out.\n• Click an account code to open its statement for the same period.\n• The totals row says "balanced" or "not balanced".')},
        ],
        'updated': '2026-11-04',
        'change_note': T('شاشة جديدة: ميزان المراجعة', 'New screen: trial balance'),
    },
    {
        'key': 'finance.gl_account_statement',
        'routes': ['/finance/ledger'],
        'title': T('كشف حساب', 'Account statement'),
        'summary': T('حركة حساب واحد في فترة: رصيد أول المدة، كل سطر معتمد بالتاريخ ورقم القيد، الرصيد الجاري، ورصيد آخر المدة. فلتر اختياري بكود الطرف.',
                     'One account movement in a period: opening balance, every approved line with date and entry number, the running balance and the closing balance. Optional filter by party code.'),
        'audience': T('المحاسبون والمدير المالي.', 'Accountants and the finance manager.'),
        'tour': [
            {'target': 'finance-gl-statement-filters', 'label': T('الحساب · الطرف · الفترة', 'Account · Party · Period'),
             'text': T('اختار الحساب بالكود أو الاسم، وكود الطرف لو عايز مورد أو عميل معيّن، والفترة.', 'Pick the account by code or name, a party code for one supplier or customer, and the period.'),
             'more': T('• اضغط أي سطر يفتح القيد بتاعه.\n• الرصيد مدين ناقص دائن ومكتوب جنبه «مدين» أو «دائن».\n• Excel لمن له صلاحية التصدير.',
                       '• Click any line to open its entry.\n• The balance is debit minus credit, marked "debit" or "credit".\n• Excel for users allowed to export.')},
        ],
        'updated': '2026-11-04',
        'change_note': T('شاشة جديدة: كشف حساب', 'New screen: account statement'),
    },
    {
        'key': 'finance.gl_statements',
        'routes': ['/finance/statements'],
        'title': T('القوائم المالية', 'Financial statements'),
        'summary': T('قوائم المالية بنفس شكل ملفاتها: المتاجرة والأرباح والخسائر مع النسب، المركز المالي، أرباح الفروع بعد توزيع مصروفات المركز، ومقارنة السنوات. كله من القيود المعتمدة.',
                     'The finance statements in the layout of their own files: trading and P&L with ratios, financial position, branch P&L after allocating head-office expenses, and a year comparison. All from approved entries.'),
        'audience': T('المدير المالي والإدارة.', 'The finance manager and management.'),
        'tabs': [
            {'key': 'trading', 'title': T('المتاجرة والأرباح والخسائر', 'Trading and P&L'),
             'body': T('صافي المبيعات، تكلفة المبيعات (أول المدة + المشتريات − آخر المدة)، مجمل الربح، الإيرادات والمصروفات، صافي الربح، والنسب. لو مخزون آخر المدة ناقص هيظهر تنبيه؛ تقدر تكتب قيمة الجرد في «مخزون آخر المدة (اختياري)».',
                       'Net sales, cost of sales (opening + purchases − closing stock), gross profit, revenue and expenses, net profit and ratios. A warning shows if closing stock is missing; you can type the count value in "Closing stock (optional)".')},
            {'key': 'position', 'title': T('المركز المالي', 'Financial position'),
             'body': T('الأصول الثابتة والمتداولة، الخصوم المتداولة، رأس المال العامل، وحقوق الملكية في تاريخ. البنك اللي رصيده دائن بيروح «سحب على المكشوف». لو الإجمالي مش متساوي هيظهر الفرق بالأحمر.',
                       'Fixed and current assets, current liabilities, working capital and equity at a date. A bank with a credit balance moves to "overdraft". If the totals differ, the difference shows in red.')},
            {'key': 'branches', 'title': T('أرباح الفروع', 'Branch P&L'),
             'body': T('عمود لكل فرع والمركز والإجمالي. مصروفات المركز بتتوزع على الفروع بنسبة المبيعات (صفوف «توزيع»)، وصافي الربح بعد التوزيع تحت. التوزيع للعرض بس — مبيتسجلش قيد.\n'
                       '• «مبيعات سوفتيك (شاملة الضريبة)» و«تكلفة المبيعات بنسبة سوفتيك» و«مجمل الربح بسوفتيك (شامل الضريبة)» (الفرق بينهم) — تقارير سوفتيك نفسها بتطلع المبيعات من غير ضريبة، فمتقارنش بيها: أرقام SOFTECH نفسها لكل فرع (المبيعات ناقص المرتجعات) للشهور اللي الفترة بتلمسها، ومنفصلة عن بنود القيود اللي فوقها فمش مستنية اعتماد القيود. قيم البيع زي ما هي في SOFTECH شاملة الضريبة — ضريبة SOFTECH مش بتتخصم لأنها مش مطابقة لحساب 2362 عند المالية. للعرض بس.\n'
                       '• فرع له أرقام في SOFTECH من غير قيود بيظهر له عمود، وعمود المركز بيجمع كل أكواد المركز. كود مش معرّف عندنا بيدخل في الإجمالي بس ومكتوب في تنبيه، فالأعمدة مع الكود ده = الإجمالي.\n'
                       '• بتتحدث مع كل ترحيل للمبيعات. لو شهر بدأ ومالوش أرقام هيظهر تنبيه أصفر باسم الشهر — شغّل الترحيل للشهر ده، أو الأمر gl_sync_branch_cost لتعبئة الشهور القديمة مرة واحدة. ولو الفترة أجزاء من شهور بيظهر تنبيه إن أرقام سوفتيك للشهور كاملة.',
                       'A column per branch, head office and total. Head-office expenses are allocated by sales share ("allocation" rows), with net profit after allocation below. Report only — no entry is posted.\n'
                       '• "SOFTECH sales (VAT-inclusive)", "SOFTECH cost of sales" and "SOFTECH gross profit (VAT-inclusive)" (their difference) — the sales reports in SOFTECH itself are VAT-exclusive, so do not compare with them: SOFTECH\'s own figures per branch (sales minus returns) for the months the period touches, separate from the entry-based rows above them, so they do not wait for approvals. Sale values are as SOFTECH holds them, VAT-inclusive — SOFTECH\'s VAT is not subtracted because it does not match finance\'s account 2362. Report only.\n'
                       '• A branch with SOFTECH figures but no entries still gets a column, and the head-office column sums every head-office code. A code we do not know goes only into the total and a warning names it, so the columns plus that code = the total.\n'
                       '• Refreshed with every sales drafting run. A month that has started with no figures shows a yellow warning naming it — run the drafting for that month, or the gl_sync_branch_cost command to backfill older months in one go. A period that cuts a month warns that the SOFTECH figures are whole months.')},
            {'key': 'comparison', 'title': T('مقارنة السنوات', 'Year comparison'),
             'body': T('كل بند لكل سنة بالقيمة ونسبته من صافي المبيعات. سنة من غير قيود مكتوب جنبها «لا قيود».',
                       'Each line per year as a value and its share of net sales. A year with no entries is marked "no entries".')},
        ],
        'tour': [
            {'target': 'finance-gl-statements-tabs', 'label': T('المتاجرة · المركز · الفروع · المقارنة', 'Trading · Position · Branches · Years'),
             'text': T('أربع قوائم. لكل واحدة فلترها (الفترة أو التاريخ أو السنوات)، و«طباعة» و«Excel».', 'Four statements. Each has its filter (period, date or years), plus "Print" and "Excel".'),
             'more': T('• الطباعة بتخفي الفلاتر والتبويبات.\n• Excel بنفس شكل ملفات المالية (من اليمين للشمال، #,##0.00).\n• التنبيهات الصفرا (زي مخزون آخر المدة الناقص) مهمة قبل ما تعتمد على الرقم.',
                       '• Printing hides filters and tabs.\n• Excel follows the finance file layout (right-to-left, #,##0.00).\n• Yellow warnings (like missing closing stock) matter before relying on a figure.')},
            {'target': 'finance-gl-closing-stock', 'label': T('مخزون آخر المدة (اختياري)', 'Closing stock (optional)'),
             'text': T('اكتب قيمة الجرد واضغط Enter: القائمة تتحسب بيها بدل قيود 5302. فاضي = من القيود.',
                       'Type the stock-count value and press Enter: the statement uses it instead of the 5302 entries. Empty = from the entries.'),
             'more': T('• للعرض والتصدير بس — مبيتسجلش قيد.\n• رقم موجب بحد أقصى رقمين عشريين؛ غير كده يظهر خطأ.\n• ✕ يرجّع القائمة لقيود 5302.',
                       '• For viewing and export only — no entry is posted.\n• A positive number with at most 2 decimals; anything else shows an error.\n• ✕ returns the statement to the 5302 entries.'),
             'open_hint': T('تبويب «المتاجرة» أو «المركز المالي».', 'The "Trading" or "Financial position" tab.')},
            {'target': 'finance-gl-position-check', 'label': T('توازن المركز المالي', 'Position check'),
             'text': T('علامة ✓ لما إجمالي الاستثمار = حقوق الملكية، وفرق بالأحمر لو مش متساويين.', 'A ✓ when total investment = equity, and the difference in red when they differ.'),
             'open_hint': T('تبويب «المركز المالي».', 'The "Financial position" tab.')},
        ],
        'updated': '2026-12-16',
        'change_note': T('أرباح الفروع: «مبيعات سوفتيك» و«مجمل الربح بسوفتيك» مكتوب جنبهم «شاملة الضريبة» في الإكسل',
                         'Branch P&L: "SOFTECH sales" and "SOFTECH gross profit" are marked "VAT-inclusive" in the Excel'),
    },
    {
        'key': 'finance.schema',
        'routes': ['/finance/schema'],
        'title': T('اكتشاف المخطط المالي', 'Finance schema discovery'),
        'summary': T('للمدير: فحص جداول SOFTECH ذات الصلة المالية، تأكيد الغرض من كل جدول، وتفعيله للمزامنة. هذه خطوة إعداد قبل أن تعمل باقي الشاشات المالية.',
                     'For admins: scan SOFTECH tables with a financial purpose, confirm each table\'s purpose and enable it for syncing. A setup step before the other finance screens work.'),
        'audience': T('المدير فقط.', 'Admins only.'),
        'tour': [
            {'target': 'finance-schema-filters',
             'label': T('بحث باسم الجدول…', 'Search by table name…'),
             'when': T('لما تدور على جدول معيّن أو فئة جداول.', 'When looking for a specific table or table category.'),
             'text': T('بحث باسم الجدول، وفلتر الفئة وحالة التأكيد.',
                                              'Search by table name, and filter by category and confirmation status.'),
             'more': T('استخدم «غير مؤكد» عشان تلاقي الجداول اللي لسه محتاجة مراجعة.\n'
                       '• الفئة هي التصنيف اللي الاكتشاف استنتجه (خزينة، مصروفات…).',
                       'Use "Unconfirmed" to find the tables that still need review.\n'
                       '• The category is the classification the discovery inferred (treasury, expenses…).')},
            {'target': 'finance-schema-discover',
             'label': T('🔍 تشغيل الاكتشاف', '🔍 Run discovery'),
             'text': T('يفحص جداول SOFTECH في الخلفية (قراءة فقط) ويحدّث القائمة هنا.', 'Scans SOFTECH tables in the background (read only) and updates the list here.'),
             'when': T('خذ 2–3 دقائق ثم أعد تحميل الصفحة.', 'Allow 2–3 minutes, then reload the page.'),
             'warn': T('يقرأ كل جداول SOFTECH — شغّله مرة وانتظر النتيجة.', 'It reads every SOFTECH table — run it once and wait for the result.'),
             'more': T('الفحص بيقرا هيكل جداول SOFTECH بس ومبيكتبش فيها، وبيشتغل في الخلفية فممكن ياخد وقت.\n'
                       '• بعد ما يخلص الجداول بتظهر في القائمة.\n'
                       '• الشاشة دي للمدير بس.',
                       'The scan only reads the structure of SOFTECH tables and does not write to them; it runs in the background so it may take a while.\n'
                       '• When it finishes, the tables show in the list.\n'
                       '• This screen is for the admin only.'),
         },
            {'target': 'finance-schema-search',
             'label': T('بحث باسم الجدول', 'Search by table name'),
             'text': T('اكتب جزءاً من اسم الجدول.', 'Type part of the table name.')},
            {'target': 'finance-schema-category',
             'label': T('كل الفئات', 'All categories'),
             'text': T('يومية، حسابات، خزينة، بنك، مصروفات، رواتب… علّم فئة أو أكثر؛ لا شىء معلّم = الكل.',
                       'Journal, accounts, cash, bank, expenses, payroll… Tick one or more; nothing ticked = all.')},
            {'target': 'finance-schema-confirmed-filter',
             'label': T('الكل · مؤكد · غير مؤكد', 'All · Confirmed · Unconfirmed'),
             'text': T('اعرض الجداول التي راجعتها أو التي لم تراجعها بعد.', 'Show the tables you have reviewed, or not yet.')},
            {'target': 'finance-schema-stats',
             'label': T('إجمالي · مؤكد · مفعّل للمزامنة', 'Total · Confirmed · Sync enabled'),
             'text': T('عدد الجداول المكتشفة وما تم تأكيده وما يُزامن.', 'How many tables were found, confirmed and synced.'),
             'more': T('هدفك إن كل جدول مالي مهم يبقى مؤكد ومفعّل.\n'
                       '• لو المفعّل صفر، شاشات المالية التانية هتفضل فاضية.',
                       'Your goal is that every important financial table is confirmed and enabled.\n'
                       '• If enabled is zero, the other finance screens stay empty.'),
         },
            {'target': 'finance-schema-row',
             'label': T('صف الجدول', 'Table row'),
             'text': T('اضغطه لترى الغرض المستنتج وأعمدة الجدول.', 'Click it to see the inferred purpose and the table columns.'),
             'more': T('اقرا الغرض المستنتج والأعمدة قبل ما تأكد — الاستنتاج آلي وممكن يغلط.\n'
                       '• الصف بيتلوّن أخضر بعد التأكيد.',
                       'Read the inferred purpose and columns before confirming — the inference is automatic and can be wrong.\n'
                       '• The row turns green after confirmation.'),
         },
            {'target': 'finance-schema-confirm',
             'label': T('تأكيد · ✓ مؤكد', 'Confirm · ✓ Confirmed'),
             'text': T('يسجّل أنك راجعت غرض الجدول. اضغط تاني للإلغاء.', 'Records that you checked the table\'s purpose. Click again to undo.'),
             'more': T('الضغط بيبدّل الحالة: «تأكيد» يعني إنك راجعت وموافق على الغرض، والضغط على «✓ مؤكد» بيلغيه.\n'
                       '• التأكيد بيتسجل في نظامنا بس، مش في SOFTECH.',
                       'Pressing toggles the state: "Confirm" means you reviewed and agree with the purpose, and pressing "✓ Confirmed" clears it.\n'
                       '• Confirmation is stored in our system only, not in SOFTECH.'),
         },
            {'target': 'finance-schema-sync-toggle',
             'label': T('تفعيل · ⟲ مزامنة', 'Enable · ⟲ Sync'),
             'text': T('يضيف الجدول للمزامنة المالية أو يوقفه.', 'Adds the table to the finance sync, or stops it.'),
             'warn': T('إيقاف جدول مستخدم يوقف تحديث أرقامه في الشاشات المالية.', 'Disabling a table in use stops its figures updating in the finance screens.'),
             'more': T('المفعّل بس هو اللي المزامنة المالية بتقرا بياناته وتحسب منها لوحة القيادة والقوائم.\n'
                       '• المزامنة قراءة من SOFTECH بس.\n'
                       '• فعّل الجدول بعد ما تأكد غرضه.',
                       'Only enabled tables are read by the finance sync to compute the dashboard and statements.\n'
                       '• Syncing only reads from SOFTECH.\n'
                       '• Enable a table after confirming its purpose.'),
         },
        ],
        'hints': [
            {'target': 'freshness-sync-now',
             'label': T('🔄 تحديث الآن', '🔄 Refresh now'),
             'text': T('يطلب مزامنة سريعة من SOFTECH للبيانات اللي الشاشة دي معتمدة عليها (قراءة بس)، والشريط يتحدّث لما تخلص.', 'Asks for a quick sync from SOFTECH of the data this screen relies on (read only); the bar updates when it finishes.'),
             'when': T('لما الشريط يقول إن البيانات قديمة وإنت محتاج أرقام دلوقتي.', 'When the bar says the data is old and you need current figures.'),
             'open_hint': T('للمدير ومسؤول النظام بس.', 'Admins and system staff only.')},
        ],
        'updated': '2026-11-12',
        'change_note': T('فلتر الفئة يقبل الآن أكثر من فئة معاً', 'The category filter now takes several categories at once'),
    },
    {
        'key': 'finance.cheques',
        'routes': ['/cheques'],
        'title': T('تخطيط الشيكات والخزينة', 'Cheque planning & treasury'),
        'summary': T('جداول سداد بشيكات مؤجلة مع مراعاة أيام العمل البنكية في مصر: الخطط النشطة، إجمالي المتبقي، شيكات الـ 30 يوماً القادمة، والمتأخرة.',
                     'Post-dated cheque payment schedules aware of Egyptian banking days: active plans, total outstanding, cheques due in the next 30 days, and overdue ones.'),
        'audience': T('المالية والمشتريات والمدير.', 'Finance, purchasing and admins.'),
        'steps': [
            T('«خطة جديدة»: العنوان، المستفيد، المستند المرجعي، البنك والحساب والفرع، الإجمالي وعدد الشيكات وتاريخ الأول والفترة بينها ← «معاينة جدول الشيكات».', '"New plan": title, beneficiary, reference document, bank, account and branch, total, number of cheques, first date and interval → "Preview cheque schedule".'),
            T('التواريخ التي تقع في إجازة أو عطلة تُرحَّل تلقائياً ويظهر التاريخ الأصلي. ثم «إنشاء الخطة» و«تفعيل الخطة».', 'Dates falling on a holiday or weekend shift automatically and show the original date. Then "Create plan" and "Activate plan".'),
            T('حدّث حالة كل شيك: لم يُصدر ← صادر ← مُقدَّم للبنك ← تمّ الصرف (أو ارتدّ/رُفض).', 'Update each cheque: not issued → issued → presented → cleared (or bounced/rejected).'),
        ],
        'tour': [
            {'target': 'finance-cheques-treasury', 'text': T('الخطط النشطة، إجمالي المتبقي، شيكات الـ 30 يوماً القادمة، والمتأخرة.',
                                              'Active plans, total outstanding, cheques due in the next 30 days, and overdue ones.'),
             'more': T('الكروت محسوبة في السيرفر من الخطط والشيكات.\n'
                       '• «شيكات خلال 30 يوم» عددها ومبلغها عشان تجهّز الرصيد في البنك.\n'
                       '• «شيكات متأخرة» بتحمرّ لو فيه شيك عدّى ميعاده ولسه ما اتصرفش — تابعه فوراً.',
                       'The cards are computed on the server from the plans and cheques.\n'
                       '• "Cheques within 30 days" gives their count and amount so you can prepare the bank balance.\n'
                       '• "Overdue cheques" turns red when a cheque is past due and not cleared — follow it up straight away.'),
             'label': T('مؤشرات الخزينة', 'Treasury KPIs'),
             'when': T('النقطة الحمراء النابضة = شيكات متأخرة تحتاج متابعة.', 'A pulsing red dot = overdue cheques to follow up.')},
            {'target': 'finance-cheques-new', 'text': T('«+ خطة جديدة» يفتح نموذج جدول سداد بالشيكات.',
                                              '«+ خطة جديدة» (New plan) opens the cheque payment schedule form.'),
             'more': T('بتكتب العنوان والمستفيد والمستند المرجعي والبنك والإجمالي وعدد الشيكات وتاريخ أول شيك والفترة بينهم.\n'
                       '• «📅 معاينة جدول الشيكات»: النظام بيقسم الإجمالي بالتساوي (آخر شيك ياخد فرق التقريب) وبيرحّل التواريخ اللي في إجازة.\n'
                       '• «إنشاء الخطة» بيحفظها «مسودة».',
                       'You enter the title, beneficiary, reference document, bank, total, number of cheques, first cheque date and the interval.\n'
                       '• "📅 Preview cheque schedule": the system splits the total evenly (the last cheque takes the rounding difference) and moves dates that fall on holidays.\n'
                       '• "Create plan" saves it as a "Draft".'),
             'label': T('+ خطة جديدة', '+ New plan')},
            {'target': 'finance-cheques-search', 'text': T('بحث في الخطط بالاسم أو المستفيد.',
                                              'Search plans by name or beneficiary.'),
             'more': T('اكتب اسم المورد أو جزء من عنوان الخطة والقائمة بتتفلتر.\n'
                       '• مفيد لما مورد يسأل عن شيكاته الجاية.',
                       'Type the supplier name or part of the plan title and the list filters.\n'
                       '• Handy when a supplier asks about their upcoming cheques.'),
             'label': T('بحث بالاسم أو المستفيد', 'Search by name or payee')},
            {'target': 'finance-cheques-status-tabs', 'text': T('فلتر الحالة: الكل، مسودة، نشطة، مكتملة.',
                                              'Status filter: all, draft, active, completed.'),
             'more': T('• «مسودة»: اتعملت ولسه ما اتفعلتش.\n'
                       '• «نشطة»: شيكاتها شغالة ومتابعة.\n'
                       '• «مكتملة»: كل شيكاتها خلصت.',
                       '• "Draft": created but not activated yet.\n'
                       '• "Active": its cheques are running and tracked.\n'
                       '• "Completed": all its cheques are done.'),
             'label': T('الكل · مسودة · نشطة · مكتملة', 'All · Draft · Active · Completed')},
            {'target': 'finance-cheques-detail', 'label': T('تفاصيل الخطة', 'Plan details'),
             'text': T('تفاصيل الخطة المختارة أو نموذج الخطة الجديدة يظهر هنا.',
                                              'The selected plan\'s details, or the new plan form, appear here.'),
             'more': T('اضغط أي خطة في القائمة عشان تفتح هنا.\n'
                       '• الخطة المسودة فيها «✅ تفعيل الخطة».\n'
                       '• المسودة والنشطة فيها «إلغاء» بعد رسالة تأكيد.',
                       'Click any plan in the list to open it here.\n'
                       '• A draft plan has "✅ Activate plan".\n'
                       '• Draft and active plans have "Cancel" after a confirmation message.')},
            {'target': 'finance-cheques-schedule', 'text': T('بعد اختيار خطة: جدول الشيكات بالاستحقاق والمبلغ والحالة، و«تعديل» لكل شيك في الخطط النشطة.',
                                              'After picking a plan: the cheque schedule with due date, amount and status, and «تعديل» (Edit) for each cheque of an active plan.'),
             'more': T('⚠️ جنب التاريخ يعني إنه اترحّل عن التاريخ الأصلي بسبب إجازة، والتاريخ الأحمر يعني متأخر.\n'
                       '• «تعديل» بيفتح رقم الشيك والحالة والملاحظات: لم يُصدر ← صادر ← مُقدَّم للبنك ← تمّ الصرف أو ارتدّ.\n'
                       '• المبلغ نفسه محسوب من الخطة ومبيتعدلش هنا.',
                       '⚠️ next to the date means it moved from the original date because of a holiday, and a red date means overdue.\n'
                       '• "Edit" opens the cheque number, status and notes: not issued → issued → presented → cleared or bounced.\n'
                       '• The amount itself is computed from the plan and is not edited here.'),
             'label': T('جدول الشيكات', 'Cheque schedule'),
             'open_hint': T('افتح أي خطة.', 'Open any plan.')},
            {'target': 'finance-cheques-plan',
             'label': T('بطاقة الخطة', 'Plan card'),
             'text': T('العنوان والمستفيد والإجمالي وعدد الشيكات وتاريخ الشيك التالي. اضغط لفتح التفاصيل.',
                       'Title, payee, total, number of cheques and the next due date. Click to open the details.')},
            {'target': 'finance-cheques-preview',
             'label': T('📅 معاينة جدول الشيكات', '📅 Preview cheque schedule'),
             'text': T('يحسب التواريخ والمبالغ ويرحّل التواريخ الواقعة في إجازة. لا يحفظ شيئاً.', 'Works out dates and amounts and moves holiday dates. Saves nothing.'),
             'when': T('⚠️ بجانب التاريخ = اتعدّل تلقائياً.', 'A ⚠️ beside a date = it was moved automatically.'),
             'open_hint': T('اضغط «+ خطة جديدة» واملأ الإجمالي والعدد وتاريخ الأول.', 'Press "+ New plan" and fill the total, count and first date.')},
            {'target': 'finance-cheques-create',
             'label': T('إنشاء الخطة', 'Create plan'),
             'text': T('يحفظ الخطة «مسودة» بشيكاتها.', 'Saves the plan as a "draft" with its cheques.'),
             'when': T('المسودة تتعدّل أو تُلغى قبل التفعيل.', 'A draft can be changed or cancelled before activation.'),
             'open_hint': T('داخل نموذج الخطة الجديدة.', 'Inside the new-plan form.')},
            {'target': 'finance-cheques-activate',
             'label': T('✅ تفعيل الخطة', '✅ Activate plan'),
             'text': T('يجعل الخطة «نشطة» فتدخل مؤشرات الخزينة وتُفتح شيكاتها للتحديث.', 'Makes the plan "active": it enters the treasury KPIs and its cheques open for updates.'),
             'when': T('يحتاج صلاحية «اعتماد».', 'Needs "approve" permission.'),
             'open_hint': T('افتح خطة «مسودة».', 'Open a "draft" plan.')},
            {'target': 'finance-cheques-cancel-plan',
             'label': T('إلغاء', 'Cancel'),
             'text': T('يلغي الخطة بعد سؤال تأكيد.', 'Cancels the plan after a confirm question.'),
             'warn': T('لا رجوع بعد الإلغاء. مرفوض لو فيه شيك «تمّ الصرف».', 'No way back after cancelling. Refused if any cheque is "cleared".'),
             'open_hint': T('افتح خطة «مسودة» أو «نشطة».', 'Open a "draft" or "active" plan.')},
            {'target': 'finance-cheques-plan-kpis',
             'label': T('ملخص الخطة', 'Plan summary'),
             'text': T('الإجمالي، ما تمّ صرفه، الشيكات المتبقية، ونسبة الإنجاز.', 'Total, cleared so far, cheques remaining and progress.'),
             'open_hint': T('افتح أي خطة.', 'Open any plan.')},
            {'target': 'finance-cheques-edit-cheque',
             'label': T('تعديل', 'Edit'),
             'text': T('يفتح رقم الشيك وحالته وملاحظاته للتعديل.', 'Opens the cheque number, status and notes for editing.'),
             'open_hint': T('في خطة «نشطة»، بجانب شيك غير مصروف ولا ملغي.', 'In an "active" plan, beside a cheque not cleared or cancelled.')},
            {'target': 'finance-cheques-save-cheque',
             'label': T('حفظ', 'Save'),
             'text': T('يحفظ الشيك. لما تُصرف كل الشيكات تصبح الخطة «مكتملة».', 'Saves the cheque. When all cheques clear the plan becomes "completed".'),
             'warn': T('«تمّ الصرف» نهائي، ويحتاج هو و«ارتدّ» صلاحية «إنهاء».', '"Cleared" is final; it and "bounced" need "finalize" permission.'),
             'open_hint': T('اضغط «تعديل» على شيك.', 'Press "Edit" on a cheque.')},
        ],
        'tips': [
            _COLUMN_DRAG_TIP,
            T('الشيكات اللي لسه «لم يُصدَر» في خطة نشطة بتظهر في «النقدية ١٣ أسبوع» في أسبوع استحقاقها؛ الصادر منها بيظهر من SOFTECH.',
              'Cheques still «not issued» in an active plan show in the «13-week cash view» in their due week; issued ones come from SOFTECH.'),
            T('كل إجراء بيتحقق من صلاحيتك على السيرفر (مصفوفة الصلاحيات، موديول الشيكات): التفعيل والإلغاء يحتاجوا «اعتماد»، وتسجيل شيك «تمّ الصرف» أو «ارتدّ» يحتاج «إنهاء».',
              'Every action is checked on the server (Permissions Matrix, cheques module): activating and cancelling need "approve", and marking a cheque "cleared" or "bounced" needs "finalize".'),
            T('الشيك «تمّ الصرف» أو «ملغي» نهائي، وشيكات الخطة لا تتعدل إلا والخطة «نشطة».',
              'A "cleared" or "cancelled" cheque is final, and the cheques of a plan change only while it is "active".'),
        ],

        'updated': '2026-12-17',
        'change_note': T('الأعمدة بقت تتحرك: اسحب عنوان العمود لمكان تاني (أو Alt+←/→) والترتيب بيتحفظ ليك؛ «استعادة الترتيب» يرجّعه للأصل.', 'Columns can now be moved: drag a header to a new place (or Alt+←/→); the order is saved for you, and «استعادة الترتيب» restores it.'),
    },
    {
        'key': 'finance.payments',
        'routes': ['/payments'],
        'title': T('تتبع المدفوعات', 'Payment tracking'),
        'summary': T('تسجيل ومطابقة المدفوعات الخارجية (كاش، انستاباي، فودافون كاش، تحويل بنكي): المبلغ، الفاتورة، العميل، رقم العملية، الفرع، وصورة الإيصال، ثم تأكيدها أو الاعتراض عليها.',
                     'Record and reconcile external payments (cash, Instapay, Vodafone Cash, bank transfer): amount, invoice, customer, transaction number, branch and a receipt photo, then confirm or dispute them.'),
        'audience': T('المالية (المشتريات والمدير)؛ الصيدلي للعرض فقط.', 'Finance (purchasing and admins); pharmacists can only view.'),
        'steps': [
            T('«تسجيل دفعة»: طريقة الدفع والمبلغ وإجمالي الفاتورة (أو «دفعة جزئية» مع المتبقي)، كود فاتورة SOFTECH، رقم المرجع، الفرع والتاريخ، وصورة الإيصال.', '"Record payment": method, amount and invoice total (or "partial" with the remaining), SOFTECH invoice code, reference number, branch and date, and the receipt photo.'),
            T('المالية: «تأكيد» بعد التحقق، أو «اعتراض» بسبب.', 'Finance: "Confirm" after checking, or "Dispute" with a reason.'),
        ],
        'tips': [
            T('الصفحة دي مخفية من القائمة لحد ما المالية تحتاجها — الرابط لسه شغال.', 'This page is hidden from the menu until finance needs it — the link still works.'),
            T('تعديل الدفعة مسموح وهي «انتظار» أو «متنازع عليه» فقط؛ بعد التأكيد أو التسوية تُقفل، والحذف للدفعة المنتظرة فقط.',
              'A payment can be edited only while "pending" or "disputed"; once confirmed or reconciled it is closed, and only a pending payment can be deleted.'),
        ],
        'related': ['finance.payment_audit'],
        'tour': [
            {'target': 'finance-payments-new',
             'label': T('+ تسجيل دفعة', '+ Record payment'),
             'text': T('يفتح نموذج دفعة خارجية جديدة.', 'Opens a new external-payment form.'),
             'more': T('استخدمه لما عميل يدفع انستاباي أو فودافون كاش أو تحويل بنكي أو كاش خارج الكاشير.\n'
                       '• النموذج فيه طريقة الدفع والمبلغ وإجمالي الفاتورة وكود فاتورة SOFTECH ورقم المرجع والفرع وصورة الإيصال؛ لو «دفعة جزئية» بتسجّل المتبقي زي ما هو.\n'
                       '• الدفعة بتتسجل «في الانتظار» ومبتكتبش حاجة في SOFTECH.',
                       'Use it when a customer pays by Instapay, Vodafone Cash, bank transfer or cash outside the till.\n'
                       '• The form has the method, amount, invoice total, SOFTECH invoice code, reference number, branch and receipt photo; for a "Partial payment" you record the remaining as stated.\n'
                       '• The payment is saved as "Pending" and writes nothing to SOFTECH.'),
         },
            {'target': 'finance-payments-new-method',
             'label': T('طريقة الدفع', 'Payment method'),
             'text': T('كاش، انستاباي، فودافون كاش، تحويل بنكي…', 'Cash, Instapay, Vodafone Cash, bank transfer…'),
             'when': T('غير الكاش يطلب رقم المرجع ويقبل صورة الإيصال.', 'Non-cash asks for the reference number and accepts a receipt photo.'),
             'open_hint': T('اضغط «+ تسجيل دفعة».', 'Press "+ Record payment".')},
            {'target': 'finance-payments-new-partial',
             'label': T('دفعة جزئية', 'Partial payment'),
             'text': T('فعّله لو العميل دفع جزءاً، واكتب المتبقي.', 'Turn it on if the customer paid part, and type the remaining.'),
             'open_hint': T('داخل نموذج الدفعة.', 'Inside the payment form.')},
            {'target': 'finance-payments-new-receipt',
             'label': T('📎 اختر صورة', '📎 Choose image'),
             'text': T('أرفق لقطة شاشة التحويل أو صورة الإيصال.', 'Attach the transfer screenshot or receipt photo.'),
             'open_hint': T('داخل النموذج، لطرق الدفع غير الكاش.', 'Inside the form, for non-cash methods.')},
            {'target': 'finance-payments-new-save',
             'label': T('تسجيل الدفعة', 'Record payment'),
             'text': T('يحفظ الدفعة «في الانتظار». يلزم المبلغ والفرع.', 'Saves the payment as "pending". Amount and branch are required.'),
             'when': T('لا يُكتب شيء في SOFTECH.', 'Nothing is written to SOFTECH.'),
             'open_hint': T('داخل نموذج الدفعة.', 'Inside the payment form.')},
            {'target': 'finance-payments-summary',
             'label': T('ملخص اليوم', "Today's summary"),
             'text': T('إجمالي اليوم وتوزيعه بطريقة الدفع، وأعداد المنتظر والمؤكد.', "Today's total and its split by method, with pending and confirmed counts."),
             'when': T('يتحدّث كل 30 ثانية.', 'Updates every 30 seconds.'),
             'more': T('كلها محسوبة في السيرفر من الدفعات المسجلة.\n'
                       '• «في الانتظار» = دفعات لسه محتاجة تأكيد.\n'
                       '• «مؤكد اليوم» = اللي اتأكد انهارده.',
                       'All computed on the server from the recorded payments.\n'
                       '• "Pending" = payments still awaiting confirmation.\n'
                       '• "Confirmed today" = those confirmed today.'),
         },
            {'target': 'finance-payments-filters',
             'label': T('الفلاتر', 'Filters'),
             'text': T('من/إلى، وطريقة الدفع والحالة والفرع — كل واحد يقبل أكثر من اختيار؛ لا شىء معلّم = الكل.',
                       'From/to, plus method, status and branch — each takes several choices; nothing ticked = all.'),
             'when': T('الافتراضي آخر 7 أيام.', 'The default is the last 7 days.'),
             'more': T('الفترة الافتراضية آخر 7 أيام.\n'
                       '• الحالات: في الانتظار، مؤكد، تمت المطابقة، متنازع، ملغي.\n'
                       '• البحث برقم المرجع أسرع طريقة تلاقي بيها تحويل معيّن.',
                       'The default period is the last 7 days.\n'
                       '• Statuses: pending, confirmed, reconciled, disputed, cancelled.\n'
                       '• Searching by reference number is the fastest way to find a specific transfer.'),
         },
            {'target': 'finance-payments-search',
             'label': T('بحث', 'Search'),
             'text': T('بالاسم أو الهاتف أو رقم المرجع.', 'By name, phone or reference number.')},
            {'target': 'finance-payments-time-filters',
             'label': T('🕐 وقت', '🕐 Time'),
             'text': T('اختصارات (اليوم، أمس، 7 و30 يوماً)، يوم بعينه، الساعة، وأيام الأسبوع.', 'Shortcuts (today, yesterday, 7 and 30 days), one day, hour, and weekdays.'),
             'when': T('مفيد لكشف دفعات في ساعات أو أيام غريبة.', 'Useful to spot payments at odd hours or days.'),
             'more': T('مفيد لما تراجع وردية معيّنة أو تدوّر على دفعة اتعملت في ساعة معروفة.\n'
                       '• اضغطه تاني عشان تقفل الفلاتر الإضافية.',
                       'Useful when reviewing a specific shift or looking for a payment made at a known hour.\n'
                       '• Press it again to close the extra filters.'),
         },
            {'target': 'finance-payments-refresh',
             'label': T('تحديث', 'Refresh'),
             'text': T('يعيد تحميل القائمة والملخص.', 'Reloads the list and the summary.')},
            {'target': 'finance-payments-list',
             'label': T('قائمة الدفعات', 'Payments list'),
             'text': T('المبلغ والطريقة والحالة والعميل والفاتورة والمرجع والفرع، و«📷 إيصال» لو مرفق.', 'Amount, method, status, customer, invoice, reference, branch, and "📷 Receipt" if attached.'),
             'more': T('كل كارت فيه العميل وتليفونه وكود الفاتورة والمرجع والفرع والتاريخ، والمتبقي لو الدفعة جزئية.\n'
                       '• «📷 إيصال» بيفتح صورة الإيصال لو موجودة.',
                       'Each card shows the customer and phone, invoice code, reference, branch and date, and the remaining if the payment is partial.\n'
                       '• "📷 Receipt" opens the receipt photo when there is one.'),
         },
            {'target': 'finance-payments-actions',
             'label': T('تأكيد ✓ / اعتراض', 'Confirm ✓ / Dispute'),
             'when': T('للدفعات المنتظرة بعد مراجعة بياناتها.', 'For pending payments, after checking their details.'),
             'text': T('للدفعات المنتظرة: «تأكيد ✓» أو «اعتراض» — التأكيد للمدير والمشتريات فقط.',
                                              'For pending payments: «تأكيد ✓» (Confirm) or «اعتراض» (Dispute) — confirming is for admin and purchasing only.'),
             'more': T('• «تأكيد ✓» بعد ما تتأكد إن الفلوس وصلت فعلاً؛ بيتسجل اسمك والوقت.\n'
                       '• «اعتراض» بيطلب سبب وبيحوّل الدفعة «متنازع».\n'
                       'السيرفر بيرفض التأكيد من أي حد غير المدير والمشتريات؛ الصيدلي بيشوف بس.',
                       '• "Confirm ✓" once you are sure the money really arrived; your name and the time are recorded.\n'
                       '• "Dispute" asks for a reason and turns the payment "Disputed".\n'
                       'The server refuses confirmation from anyone but admin and purchasing; pharmacists can only view.')},
            {'target': 'finance-payments-confirm',
             'label': T('تأكيد ✓', 'Confirm ✓'),
             'text': T('يؤكد أن الدفعة وصلت فعلاً ويسجّل اسمك.', 'Confirms the payment really arrived and records your name.'),
             'warn': T('أكّد بعد التحقق من الحساب فقط — بعده لا تعديل ولا حذف.', 'Confirm only after checking the account — no edit or delete afterwards.'),
             'open_hint': T('على الدفعات «في الانتظار». يحتاج صلاحية «اعتماد».', 'On "pending" payments. Needs "approve" permission.')},
            {'target': 'finance-payments-dispute',
             'label': T('اعتراض', 'Dispute'),
             'text': T('يفتح نافذة لكتابة سبب الاعتراض.', 'Opens a box to write the dispute reason.'),
             'open_hint': T('على الدفعات «في الانتظار».', 'On "pending" payments.')},
            {'target': 'finance-payments-dispute-confirm',
             'label': T('تأكيد الاعتراض', 'Confirm dispute'),
             'text': T('يحوّل الدفعة إلى «متنازع عليه» ويسجّل السبب.', 'Moves the payment to "disputed" and records the reason.'),
             'when': T('الدفعة المتنازع عليها تبقى قابلة للتعديل حتى تُحل.', 'A disputed payment stays editable until it is sorted out.'),
             'open_hint': T('اضغط «اعتراض» على دفعة.', 'Press "Dispute" on a payment.')},
        ],
        'updated': '2026-11-12',
        'change_note': T('فلاتر طريقة الدفع والحالة والفرع تقبل الآن أكثر من اختيار معاً', 'Method, status and branch filters now take several choices at once'),
    },
    {
        'key': 'finance.payment_audit',
        'routes': ['/payment-audit'],
        'title': T('مراجعة الكشوف البنكية', 'Bank statement review'),
        'summary': T('رفع كشف الحساب البنكي (CSV/Excel) ومطابقته تلقائياً بالمدفوعات المسجّلة، ومعالجة الاستثناءات.', 'Upload the bank statement (CSV/Excel) and match it automatically to recorded payments, then handle exceptions.'),
        'audience': T('المالية.', 'Finance.'),
        'tabs': [
            {'key': 'exceptions', 'title': T('⚠️ الاستثناءات', '⚠️ Exceptions'), 'body': T('حركات تحتاج قراراً: دفعة مفقودة من الكشف، حركة بنكية غير مسجّلة، مكررة، دفع جزئي، فرع أو مبلغ أو كاشير خاطئ، تسوية متأخرة، شذوذ / إشارة احتيال. «معالجة» ← ملاحظة التسوية ← «حل الاستثناء» أو «تجاهل».\n• الفحص التلقائي الليلي (مقفول لحد ما الأدمن يفعّل إعداد «فحص استثناءات المدفوعات تلقائياً»): بيعلّم الدفعة المكررة (نفس المستخدم والمبلغ وطريقة الدفع في نفس اليوم، ونفس رقم المرجع أو بدون مرجع — مرجعين مختلفين يعني دفعتين مختلفتين)، والدفعة «في الانتظار» من 3 أيام أو أكثر، والدفعة المسجّلة لفرع غير فرع المستخدم (ماعدا الكول سنتر والإدارة)، والمبلغ غير المعتاد لنفس المستخدم وطريقة الدفع (لازم يبعد عن معدله 100 جنيه على الأقل و20% على الأقل). المبلغ غير المعتاد بيرفع كمان إشارة «دفعة غير معتادة» على الموظف للمراجعة. الفحص بيسجّل استثناءات بس — ما بيغيّرش أي دفعة.', 'Lines that need a decision: payment missing from the statement, unrecorded bank line, duplicate, partial payment, wrong branch, amount or cashier, late settlement, anomaly / fraud signal. "Handle" → settlement note → "Resolve" or "Ignore".\n• The nightly automatic check (off until an admin enables the setting «فحص استثناءات المدفوعات تلقائياً», automatic payment exception checks) flags a duplicate (same user, amount, method and day, with the same reference or none — two different references are two different payments), a payment "pending" for 3 days or more, a payment recorded for a branch other than the user\'s own (call center and HQ excepted), and an unusual amount for that user and method (at least 100 EGP and at least 20% away from their average). An unusual amount also raises a "payment anomaly" abuse flag on the staff member for review. The check only records exceptions — it never changes a payment.')},
            {'key': 'statements', 'title': T('🏦 الكشوف البنكية', '🏦 Bank statements'), 'body': T('الكشوف المرفوعة: البنك ورقم الحساب، عدد السطور والمطابق ونسبة المطابقة والحالة؛ «رفع كشف حساب» و«تشغيل المطابقة». الكشف اللي ملفه ما اتقراش بيظهر «فشل» ومعاه السبب — صلّح الملف وارفعه تاني.', 'Uploaded statements: bank and account number, line count, matched, match rate and status; "Upload statement" and "Run matching". A statement whose file could not be read shows "failed" with the reason — fix the file and upload it again.')},
        ],
        'related': ['finance.payments'],
        'tour': [
            {'target': 'finance-payment-audit-upload', 'text': T('«+ رفع كشف حساب» لرفع كشف بنكي (CSV/Excel) للفرع والفترة.',
                                              '«+ رفع كشف حساب» (Upload statement) uploads a bank statement (CSV/Excel) for a branch and period.'),
             'more': T('بتختار الفرع والبنك وطريقة الدفع والفترة (من / إلى) والملف، وتضغط «رفع».\n'
                       '• السيرفر بيقرا الملف ويحفظ كل حركة كسطر، والكشف بيظهر في «🏦 الكشوف البنكية» بعدد سطوره وحالة «في الانتظار».\n'
                       '• المطابقة مش بتشتغل لوحدها — شغّلها من زر «تشغيل المطابقة».\n'
                       '• الرفع بيتسجّل في سجل المراجعة باسمك واسم الملف وعدد السطور.',
                       'You pick the branch, bank, payment method, period (from / to) and the file, then press "Upload".\n'
                       '• The server reads the file and saves every transaction as a line; the statement appears in "🏦 Bank statements" with its line count, as pending.\n'
                       '• Matching does not start by itself — run it with "Run matching".\n'
                       '• The upload is recorded in the audit log with your name, the file name and the line count.'),
             'label': T('+ رفع كشف حساب', '+ Upload statement')},
            {'target': 'finance-payment-audit-tabs', 'text': T('«⚠️ الاستثناءات» المفتوحة بعددها، و«🏦 الكشوف البنكية».',
                                              '«⚠️ الاستثناءات» (Exceptions) with their open count, and «🏦 الكشوف البنكية» (Bank statements).'),
             'more': T('• «⚠️ الاستثناءات»: الحاجات اللي محتاجة قرار منك.\n'
                       '• «🏦 الكشوف البنكية»: كل كشف اترفع ونسبة مطابقته.\n'
                       'ابدأ يومك بالاستثناءات.',
                       '• "⚠️ Exceptions": things that need your decision.\n'
                       '• "🏦 Bank statements": every uploaded statement and its match rate.\n'
                       'Start your day with the exceptions.'),
             'label': T('⚠️ الاستثناءات · 🏦 الكشوف البنكية', '⚠️ Exceptions · 🏦 Bank statements')},
            {'target': 'finance-payment-audit-exceptions', 'text': T('الاستثناءات المفتوحة: النوع والمبلغ والمرجع والحالة والتاريخ — تظهر عند وجودها.',
                                              'Open exceptions: type, amount, reference, status and date — shown when there are any.'),
             'more': T('الأنواع (اسمها جاي من السيرفر): دفعة مفقودة من الكشف، حركة بنكية غير مسجّلة (في البنك ومش متسجلة عندنا)، دفعة مكررة، دفع جزئي، فرع خاطئ، مبلغ خاطئ، كاشير خاطئ، تسوية متأخرة، وشذوذ / إشارة احتيال.\n'
                       '• «شذوذ / إشارة احتيال» بيطلع لما دفعة تبعد كتير عن المعتاد للكاشير أو طريقة الدفع — راجعه بعناية.\n'
                       '• الحالة: مفتوح، قيد التحقيق، محلول، مرفوض.',
                       'Types (named by the server): payment missing from the statement, unrecorded bank line (in the bank but not recorded here), duplicate payment, partial payment, wrong branch, wrong amount, wrong cashier, late settlement, and anomaly / fraud signal.\n'
                       '• "Anomaly / fraud signal" appears when a payment is far from the usual for that cashier or payment method — review it carefully.\n'
                       '• Status: open, investigating, resolved, dismissed.'),
             'label': T('الاستثناءات المفتوحة', 'Open exceptions'),
             'when': T('ابدأ بـ «شذوذ / إشارة احتيال» و«دفعة مكررة».', 'Start with "Anomaly / fraud signal" and "Duplicate payment".'),
             'open_hint': T('تبويب «⚠️ الاستثناءات» — يظهر لو فيه مفتوح.', 'The "⚠️ Exceptions" tab — shown when any are open.')},
            {'target': 'finance-payment-audit-handle', 'text': T('«معالجة» تفتح نافذة لكتابة ملاحظة ثم «حل الاستثناء» أو «تجاهل».',
                                              '«معالجة» (Handle) opens a window to add a note, then «حل الاستثناء» (Resolve) or «تجاهل» (Ignore).'),
             'more': T('اكتب في الملاحظة عملت إيه (اتسجلت الدفعة، اتصلحت، اتكلمنا مع الفرع…).\n'
                       '• «حل الاستثناء» و«تجاهل» الاتنين بيقفلوا الاستثناء وبيسجلوا اسمك والوقت.',
                       'Write in the note what you did (payment recorded, fixed, talked to the branch…).\n'
                       '• "Resolve" and "Ignore" both close the exception and record your name and the time.'),
             'label': T('معالجة', 'Handle'),
             'open_hint': T('على استثناء مفتوح.', 'On an open exception.')},
            {'target': 'finance-payment-audit-statements', 'text': T('في تبويب الكشوف: البنك / الحساب والسطور والمطابق ونسبة المطابقة والحالة.',
                                              'On the statements tab: bank / account, lines, matched, match rate and status.'),
             'more': T('نسبة مطابقة واطية معناها إن فيه حركات كتير في البنك مش لاقية دفعة مسجلة — هتلاقيها استثناءات.\n'
                       '• الحالات: في الانتظار، قيد المعالجة، مكتمل، فشل.',
                       'A low match rate means many bank lines have no recorded payment — you will find them as exceptions.\n'
                       '• Statuses: pending, processing, completed, failed.'),
             'label': T('الكشوف البنكية', 'Bank statements'),
             'open_hint': T('تبويب «🏦 الكشوف البنكية».', 'The "🏦 Bank statements" tab.')},
            {'target': 'finance-payment-audit-run-matching', 'text': T('«تشغيل المطابقة» يظهر للكشوف المعلقة ليطابق سطورها بالمدفوعات المسجلة.',
                                              '«تشغيل المطابقة» (Run matching) appears for pending statements to match their lines to recorded payments.'),
             'more': T('القواعد ثابتة: نفس المرجع ونفس المبلغ = مطابقة أكيدة، أو فرق مبلغ لحد 1% وفرق تاريخ لحد يومين = مطابقة تقريبية، وغير كده استثناء «غير مسجّلة».\n'
                       '• السيرفر بيسمح بيها للمدير والمشرف والمشتريات.',
                       'The rules are fixed: same reference and same amount = certain match, or an amount difference up to 1% and a date difference up to 2 days = approximate match; anything else becomes an "Unrecorded" exception.\n'
                       '• The server allows it for admin, supervisor and purchasing.'),
             'label': T('تشغيل المطابقة', 'Run matching'),
             'when': T('بعد الرفع مباشرة. لا يكتب في SOFTECH.', 'Right after uploading. It does not write to SOFTECH.'),
             'open_hint': T('على كشف بحالة pending في تبويب الكشوف.', 'On a pending statement in the statements tab.')},
            {'target': 'finance-payment-audit-upload-branch',
             'label': T('الفرع', 'Branch'),
             'text': T('الفرع اللي الكشف بتاعه — بتشوف فروعك بس، وفرعك متختار لوحده.', 'The branch the statement belongs to — you only see your branches, and yours is preselected.'),
             'open_hint': T('اضغط «+ رفع كشف حساب».', 'Press "+ Upload statement".')},
            {'target': 'finance-payment-audit-upload-bank',
             'label': T('اسم البنك / المحفظة', 'Bank / wallet name'),
             'text': T('اكتب اسم البنك أو المحفظة، أو اختاره من الأسماء اللي اتكتبت قبل كده. رقم الحساب اختياري.', 'Type the bank or wallet name, or pick one used before. The account number is optional.'),
             'open_hint': T('اضغط «+ رفع كشف حساب».', 'Press "+ Upload statement".')},
            {'target': 'finance-payment-audit-upload-method',
             'label': T('طريقة الدفع', 'Payment method'),
             'text': T('طريقة الدفع اللي الكشف بيغطيها (تحويل بنكي، إنستاباي، فودافون كاش…) — المطابقة بتدوّر في الدفعات المسجلة بنفس الطريقة ونفس الفرع.', 'The payment method the statement covers (bank transfer, InstaPay, Vodafone Cash…) — matching looks at payments recorded with the same method and branch.'),
             'open_hint': T('اضغط «+ رفع كشف حساب».', 'Press "+ Upload statement".')},
            {'target': 'finance-payment-audit-upload-period',
             'label': T('من تاريخ / إلى تاريخ', 'From / to date'),
             'text': T('فترة الكشف؛ «إلى» لازم تكون بعد «من» أو نفس اليوم.', 'The statement period; "to" must be on or after "from".'),
             'when': T('الحركة اللي تاريخها برة الفترة بتتحفظ برضه، بس بيظهر تنبيه بعددها.', 'A line dated outside the period is still saved, but a warning shows how many there are.'),
             'open_hint': T('اضغط «+ رفع كشف حساب».', 'Press "+ Upload statement".')},
            {'target': 'finance-payment-audit-upload-file',
             'label': T('الملف (CSV / Excel)', 'File (CSV / Excel)'),
             'text': T('ملف csv أو xlsx (لحد 10 ميجا) فيه عمود التاريخ، ومعاه «مدين» و«دائن» أو عمود «المبلغ».', 'A csv or xlsx file (up to 10 MB) with a date column, plus "Debit" and "Credit" or one "Amount" column.'),
             'more': T('العناوين اللي بنفهمها:\n'
                       '• التاريخ: التاريخ، تاريخ الحركة، تاريخ العملية، Date، Transaction Date، Txn Date، Posting Date.\n'
                       '• مدين / سحب / منه / Debit / Withdrawal / Dr — ودائن / إيداع / له / Credit / Deposit / Cr.\n'
                       '• أو عمود واحد «المبلغ» / Amount: الموجب إيداع والسالب سحب.\n'
                       '• اختياري: المرجع / رقم المرجع / رقم العملية / Reference / Ref / Ref No / Transaction ID / Cheque No، البيان / الوصف / التفاصيل / Description / Details / Narrative / Remarks، الرصيد / Balance، تاريخ القيمة / Value Date.',
                       'Headers we understand:\n'
                       '• Date: Date, Transaction Date, Txn Date, Posting Date (or التاريخ، تاريخ الحركة، تاريخ العملية).\n'
                       '• Debit / Withdrawal / Dr (مدين، سحب، منه) — and Credit / Deposit / Cr (دائن، إيداع، له).\n'
                       '• Or one Amount column (المبلغ): positive is a deposit, negative a withdrawal.\n'
                       '• Optional: Reference / Ref / Ref No / Transaction ID / Cheque No, Description / Details / Narrative / Remarks, Balance, Value Date.'),
             'open_hint': T('اضغط «+ رفع كشف حساب».', 'Press "+ Upload statement".')},
            {'target': 'finance-payment-audit-upload-save',
             'label': T('رفع', 'Upload'),
             'text': T('يقرا الملف ويحفظ سطوره، والكشف يظهر «في الانتظار» في تبويب «🏦 الكشوف البنكية». لو فيه مشكلة في خانة بتظهر تحتها.', 'Reads the file and saves its lines; the statement shows as pending in the "🏦 Bank statements" tab. A problem with a field shows right under it.'),
             'when': T('المطابقة لا تبدأ وحدها — شغّلها من التبويب.', 'Matching does not start by itself — run it from the tab.'),
             'more': T('• عادي يكون فوق العناوين سطور عنوان (اسم البنك، رقم الحساب) — بندوّر على العناوين في أول 15 سطر.\n'
                       '• التاريخ يوم/شهر/سنة أو سنة-شهر-يوم؛ المبالغ ممكن تكون بفواصل أو «ج.م» أو أرقام عربية، والسالب بين قوسين.\n'
                       '• سطور الإجمالي والرصيد الافتتاحي والختامي بتتشال لوحدها.\n'
                       '• ملف xls القديم: احفظه xlsx أو csv الأول.\n'
                       '• لو العناوين مش مفهومة أو فيه سطر تاريخه أو مبلغه مش مفهوم، مفيش ولا سطر بيتحفظ: الكشف بيظهر «فشل» والرسالة بتقول السبب.',
                       '• Title rows above the headers (bank name, account number) are fine — we look for the headers in the first 15 rows.\n'
                       '• Dates are day/month/year or year-month-day; amounts may carry thousands separators, "EGP" / «ج.م» or Arabic digits, and a negative may be in brackets.\n'
                       '• Total, opening and closing balance rows are dropped by themselves.\n'
                       '• An old xls file: save it as xlsx or csv first.\n'
                       '• If the headers are not understood, or a row has an unreadable date or amount, no line is saved: the statement shows "failed" with the reason.'),
             'open_hint': T('داخل نافذة الرفع، بعد اختيار الملف.', 'Inside the upload box, after picking the file.')},
            {'target': 'finance-payment-audit-note',
             'label': T('ملاحظة التسوية', 'Settlement note'),
             'text': T('اكتب ما وجدته وما فعلته.', 'Write what you found and what you did.'),
             'open_hint': T('داخل نافذة «معالجة».', 'Inside the "Handle" box.')},
            {'target': 'finance-payment-audit-resolve',
             'label': T('حل الاستثناء', 'Resolve'),
             'text': T('يغلق الاستثناء «تم الحل» باسمك.', 'Closes the exception as "resolved" under your name.'),
             'warn': T('نهائي — لا يُعاد فتحه من الشاشة.', 'Final — it cannot be reopened from the screen.'),
             'open_hint': T('داخل نافذة «معالجة». يحتاج صلاحية «اعتماد».', 'Inside the "Handle" box. Needs "approve" permission.')},
            {'target': 'finance-payment-audit-dismiss',
             'label': T('تجاهل', 'Ignore'),
             'text': T('يغلق الاستثناء «متجاهل» بلا حل.', 'Closes the exception as "dismissed" without a fix.'),
             'warn': T('لا تتجاهل «شذوذ / إشارة احتيال» أو «مبلغ خاطئ» بلا تحقق.', 'Never ignore an anomaly / fraud signal or a wrong amount unchecked.'),
             'open_hint': T('داخل نافذة «معالجة». يحتاج صلاحية «اعتماد».', 'Inside the "Handle" box. Needs "approve" permission.')},
        ],
        'tips': [
            _COLUMN_DRAG_TIP,
            T('كل إجراء بيتحقق من صلاحيتك على السيرفر (مصفوفة الصلاحيات، موديول المالية): العرض يحتاج «عرض»، «حل الاستثناء» و«تجاهل» يحتاجوا «اعتماد»، الإسناد يحتاج «إسناد» أو «اعتماد»، ورفع كشف يحتاج «إضافة».',
              'Every action is checked on the server (Permissions Matrix, finance module): viewing needs "view", "Resolve" and "Ignore" need "approve", assigning needs "assign" or "approve", and uploading a statement needs "create".'),
        ],

        'updated': '2026-12-17',
        'change_note': T('الأعمدة بقت تتحرك: اسحب عنوان العمود لمكان تاني (أو Alt+←/→) والترتيب بيتحفظ ليك؛ «استعادة الترتيب» يرجّعه للأصل.', 'Columns can now be moved: drag a header to a new place (or Alt+←/→); the order is saved for you, and «استعادة الترتيب» restores it.'),
    },
    {
        'key': 'finance.reconciliation',
        'routes': ['/reconciliation'],
        'title': T('سداد فواتير الموردين (المطابقة)', 'Supplier invoice payments (reconciliation)'),
        'summary': T('ربط سندات الصرف للموردين بالفواتير التي تسددها: النظام يقترح الربط بدرجة ثقة، والمسؤول يعتمد أو يرفض. الاعتماد يُكتب في المرآة لدينا فقط؛ الكتابة في SOFTECH خطوة منفصلة («🖊 كتابة في SOFTECH») للمدير فقط وتعمل فقط حين يُفعَّل مفتاح الكتابة. «المتبقي» حقل محسوب (قيمة الفاتورة − المسدد في SOFTECH − المعتمد بانتظار الكتابة).',
                     'Link supplier payment vouchers to the invoices they pay: the system proposes links with a confidence level, and the responsible person approves or rejects. Approval is written only to our mirror; writing to SOFTECH is a separate admin-only step ("🖊 Write to SOFTECH") that works only when the write switch is on. "Remaining" is computed (invoice value − paid in SOFTECH − approved awaiting write).'),
        'audience': T('من يملك موديول «المطابقة المالية» (شاشة «الصلاحيات») — افتراضياً المحاسب والمشتريات والمشرف ومدير الجودة (بيانات على مستوى الشركة). التقارير («غير المسددة» و«المسدد جزئياً») تتبع صلاحية «عرض» فيه، وملفات الإكسل صلاحية «تصدير»، والاعتماد صلاحية «اعتماد»؛ الكتابة في SOFTECH للمدير فقط.', 'Whoever holds the "Financial reconciliation" module (Permissions screen) — by default accountant, purchasing, supervisor and quality manager (company-level data). The reports (unpaid, part-paid) follow its "view" grant, the Excel files its "export" grant, approving its "approve" grant; writing to SOFTECH is for the admin only.'),
        'tabs': [
            {'key': 'candidates', 'title': T('المقترحات', 'Proposals'), 'body': T('مقترحات الربط (ثقة عالية/متوسطة/منخفضة/تعارض) مع الفاتورة وتاريخها وقيمتها والسند ومبلغه والمتبقي. افتح الصف لترى أصناف الفاتورة والمرتجعات المرتبطة، ثم اعتمد أو ارفض.', 'Link proposals (high/medium/low confidence/conflict) with the invoice, date, value, voucher, amount and remaining. Open a row to see the invoice items and linked returns, then approve or reject.')},
            {'key': 'exceptions', 'title': T('الاستثناءات', 'Exceptions'), 'body': T('حالات تحتاج مراجعة: سند مكرر محتمل، سند يسمي فاتورة أخرى، مقبوضات تحتاج تحديد (استرداد أم خصم)، وغيرها. علّم الحالات (المربع أو مسافة أو Ctrl+A) وقرّر لها مرة واحدة: «قيد التحقيق»، «تم الحل»، «ليس خطأ» (الأخيران بسبب مكتوب)، أو «إعادة فتح». يقرّر المدير والصيدلي المسؤول والمحاسب. القرار يتسجّل باسمك ولا يُعاد رفعه في الفحص التالي، ولا يُفرج وحده عن مطابقة موقوفة — اعتمدها يدوياً من «المقترحات».', 'Cases needing review: possible duplicate voucher, voucher naming another invoice, receipts needing a decision (refund or deduction), and others. Tick cases (the box, Space or Ctrl+A) and decide them at once: "Investigating", "Resolved", "Not an error" (the last two with a written reason), or "Reopen". Admins, the responsible pharmacist and the accountant decide. The decision is recorded under your name, is not raised again by the next scan, and never releases a held match by itself — approve that by hand in "Proposals".')},
            {'key': 'unpaid', 'title': T('غير المسددة (للمالية)', 'Unpaid (for finance)'), 'body': T('الفواتير التي ما زال عليها رصيد بعد الربط — قائمة عمل للمالية.', 'Invoices still with a balance after linking — a worklist for finance.')},
            {'key': 'parties', 'title': T('الحصر', 'Parties & ledger'), 'body': T('الموردون وحساباتهم: الفواتير، السندات، السندات بلا ربط، وكشف الحساب.', 'Suppliers and their accounts: invoices, vouchers, unlinked vouchers and the ledger.')},
        ],
        'related': ['invoices.main', 'replacement.cases'],
        'tips': [
            _COLUMN_DRAG_TIP,
            T('اتجاه السند من نوعه في سوفتيك: صرف (20) = دفعنا للمورد وبيقلل اللي علينا، قبض (10) = المورد رجّع لنا فلوس وبيزوّد اللي علينا — في معادلة الحصر وكشف الحساب، وفي السندات القديمة كمان (بيتقرا من النوع وقت العرض). والعملاء هم كود نوع الطرف 10 بس (موظفين وشركاء وغيرهم مش داخلين).',
              "A voucher's direction is its SOFTECH type: payment (20) = we paid the supplier and it lowers what we owe; receipt (10) = the supplier refunded us and it raises what we owe — in the ledger equation and the statement, old vouchers included (it is read from the type when shown). Customers are party type 10 only (employees, partners and others are left out)."),
            T('جانب العملاء (التعاقدات) بيتقرا لحسابات التعاقد المتابَعة بس، ومقترحات الربط مش بتشتغل له — المستحقات في «المالية» ← «مستحقات التعاقدات».',
              'The customer (contract) side is read for the tracked contract accounts only, and link proposals are not run for it — receivables are in «Finance» → «Contract receivables».'),
            T('الشريط فوق بيقول آخر تشغيل للتسوية إمتى (بيشتغل كل يوم الصبح بعد سحب السداد من SOFTECH). لو أصفر يبقى المقترحات ممكن تكون قديمة.', 'The bar at the top says when reconciliation last ran (every morning after the payments are pulled from SOFTECH). Amber means the proposals may be out of date.'),
            T('«🖊 كتابة في SOFTECH» خطوة منفصلة بعد الاعتماد، للمدير فقط. وهي معطّلة بإعداد في السيرفر: تعرض «تشغيل تجريبي» ولا تكتب شيئاً.',
              '"🖊 Write to SOFTECH" is a separate step after approval, admins only. While a server setting keeps it off it shows a "dry run" and writes nothing.'),
            T('في «الاستثناءات»: علّم الحالات بالمربع أو مسافة، وShift+نقر (أو Shift+↑/↓) يعلّم مدى كامل، والمربع «تحديد الكل» يعلّم كل الصفحة. شريط القرار يظهر أسفل الشاشة بعد التعليم؛ المقترحات (الاعتماد/الكتابة) ليها تحديدها المنفصل: شريطها بنفس الشكل ويحافظ على التحديد بين الصفحات (من غير مسافة أو Shift+↑/↓).',
              'In "Exceptions": tick cases with the box or Space, Shift+click (or Shift+↑/↓) ticks a whole range, and "Select all" ticks the page. The decision bar appears at the bottom once rows are ticked; Proposals (approve/write) keep their own separate selection: its bar looks the same and keeps ticks across pages (no Space or Shift+↑/↓ there).'),
        ],
        'tour': [
            {'target': 'finance-reconciliation-freshness', 'label': T('آخر تشغيل للتسوية', 'Last reconciliation run'),
             'text': T('إمتى اتحسبت المقترحات آخر مرة.', 'When the proposals were last computed.')},
            {'target': 'finance-reconciliation-party-type',
             'label': T('موردون · عملاء', 'Suppliers · Customers'),
             'text': T('اختر نوع الطرف: سداد فواتير الموردين أو مقبوضات العملاء.', 'Pick the party type: supplier invoice payments or customer receipts.'),
             'when': T('تغييره يمسح فلتر الأطراف.', 'Changing it clears the party filter.')},
            {'target': 'finance-reconciliation-filters',
             'label': T('الفلاتر', 'Filters'),
             'text': T('المورد، تاريخ الفاتورة، تاريخ السند، ونطاق القيمة.', 'Supplier, invoice date, voucher date and value range.'),
             'when': T('تنطبق على كل التبويبات والإجماليات والتصدير والإجراءات الجماعية.', 'They apply to every tab, total, export and bulk action.'),
             'more': T('تقدر تختار أكتر من مورد، وتحدد مدى تاريخ الفاتورة ومدى تاريخ السند (السداد) والقيمة من/إلى.\n'
                       '• زر المسح بيرجّع كل الفلاتر.\n'
                       '• اشتغل مورد مورد عشان المراجعة تبقى أوضح.',
                       'You can pick several suppliers, and set an invoice date range, a voucher (payment) date range and an amount from/to.\n'
                       '• The clear button resets all filters.\n'
                       '• Work supplier by supplier for a clearer review.'),
         },
            {'target': 'finance-reconciliation-kpis',
             'label': T('الإجماليات', 'Totals'),
             'text': T('الفواتير، السندات، سندات بلا ربط، المقترحات وقيمتها، والاستثناءات.', 'Invoices, vouchers, unlinked vouchers, proposals and their value, and exceptions.'),
             'more': T('كلها محسوبة في السيرفر حسب الفلاتر.\n'
                       '• «سندات بلا ربط» بتتلوّن تحذير: فلوس اتدفعت ومش معروف سددت أنهي فاتورة.\n'
                       '• «قيمة مقترحة» = مجموع المقترحات القابلة للاعتماد.',
                       'All computed on the server according to the filters.\n'
                       '• "Unlinked vouchers" is highlighted as a warning: money paid with no known invoice.\n'
                       '• "Proposed value" = the total of proposals that can be approved.'),
         },
            {'target': 'finance-reconciliation-tabs',
             'label': T('المقترحات · الاستثناءات · …', 'Proposals · Exceptions · …'),
             'text': T('أربع مساحات عمل لنفس النطاق المفلتر.', 'Four workspaces over the same filtered scope.'),
             'more': T('• «المقترحات»: هنا بتعتمد أو ترفض.\n'
                       '• «الاستثناءات»: سند مكرر محتمل أو بيسمي فاتورة تانية وغيرها.\n'
                       '• «غير المسددة»: فواتير لسه عليها رصيد.\n'
                       '• «الحصر»: حساب كل مورد وكشفه.',
                       '• "Proposals": where you approve or reject.\n'
                       '• "Exceptions": a possible duplicate voucher, one naming another invoice, and more.\n'
                       '• "Unpaid": invoices still carrying a balance.\n'
                       '• "Parties": each supplier account and ledger.'),
         },
            {'target': 'finance-reconciliation-status',
             'label': T('الحالة', 'Status'),
             'text': T('يحتاج مراجعة، مقترحة، معتمدة، مكتوبة، مرفوضة.', 'Needs review, proposed, approved, written, rejected.'),
             'when': T('«⚠ يحتاج مراجعة» = محجوزة لا يشملها الاعتماد الجماعي.', '"⚠ Needs review" = held back; bulk approval skips them.'),
             'open_hint': T('تبويب «المقترحات».', 'The "Proposals" tab.'),
             'more': T('• «⚠ يحتاج مراجعة»: مقترحات محجوزة لازم تتراجع واحدة واحدة.\n'
                       '• «معتمدة»: اتربطت عندنا ولسه ما اتكتبتش في SOFTECH.\n'
                       '• «مكتوبة»: اتكتبت في SOFTECH.\n'
                       'زر «✓ اعتماد كل الثقة العالية» بيعتمد العالية بس ويسيب المحجوزة.',
                       '• "⚠ Needs review": held proposals that must be reviewed one by one.\n'
                       '• "Approved": linked in our system and not yet written to SOFTECH.\n'
                       '• "Written": written to SOFTECH.\n'
                       'The "✓ Approve all high confidence" button approves only the high ones and leaves the held ones.'),
         },
            {'target': 'finance-reconciliation-list',
             'label': T('قائمة المقترحات', 'Suggestions list'),
             'when': T('لمراجعة كل مقترح تسوية قبل اعتماده أو رفضه.', 'To review each matching suggestion before approving or rejecting it.'),
             'text': T('المقترحات بدرجة الثقة والفاتورة والسند والمتبقي؛ افتح الصف للتفاصيل، والاعتماد أو الرفض حسب الصلاحية.',
                                              'Proposals with confidence, invoice, voucher and remaining; open a row for details — approving or rejecting depends on permission.'),
             'more': T('افتح الصف عشان تشوف أصناف الفاتورة والمرتجعات المرتبطة، وبعدين «✓ اعتماد» أو «✕ رفض» (أو للمجموعة كاملة).\n'
                       '• «المتبقي» محسوب: قيمة الفاتورة − المسدد في SOFTECH − المعتمد بانتظار الكتابة.\n'
                       '• الاعتماد حسب صلاحية «اعتماد» في موديول «المطابقة المالية»، والكتابة في SOFTECH للمدير بس.',
                       'Open the row to see the invoice items and linked returns, then "✓ Approve" or "✕ Reject" (or the whole group).\n'
                       '• "Remaining" is computed: invoice value − paid in SOFTECH − approved awaiting write.\n'
                       '• Approving follows the "approve" grant of the "Financial reconciliation" module; writing to SOFTECH is for the admin only.')},
            {'target': 'finance-reconciliation-confidence',
             'label': T('الثقة', 'Confidence'),
             'text': T('عالية، متوسطة، منخفضة، أو تعارض بين أكثر من فاتورة.', 'High, medium, low, or a conflict between several invoices.'),
             'open_hint': T('تبويب «المقترحات».', 'The "Proposals" tab.')},
            {'target': 'finance-reconciliation-strategy',
             'label': T('طريقة المطابقة', 'Matching method'),
             'text': T('كيف وُجد الربط: مباشر، مبلغ فريد، مجموع متتالٍ، أقساط…', 'How the link was found: direct, unique amount, running sum, installments…'),
             'open_hint': T('تبويب «المقترحات».', 'The "Proposals" tab.')},
            {'target': 'finance-reconciliation-view',
             'label': T('العرض', 'View'),
             'text': T('جدول، أو مجمّع حسب الفاتورة، أو حسب السند.', 'Table, grouped by invoice, or grouped by voucher.'),
             'when': T('المجمّع يكشف الفاتورة التي تتجاوز مقترحاتها قيمتها.', 'Grouped view reveals invoices whose proposals exceed their value.'),
             'open_hint': T('تبويب «المقترحات».', 'The "Proposals" tab.')},
            {'target': 'finance-reconciliation-export-review',
             'label': T('⬇ تصدير المتوسطة والمنخفضة للمراجعة', '⬇ Export medium & low for review'),
             'text': T('ملف Excel بالمقترحات التي تحتاج عيناً بشرية.', 'An Excel file of the proposals that need a human eye.'),
             'open_hint': T('تبويب «المقترحات».', 'The "Proposals" tab.')},
            {'target': 'finance-reconciliation-row',
             'label': T('صف المقترح', 'Proposal row'),
             'text': T('اضغطه لترى الفاتورة والسند والمرتجعات والدليل. المربع يحدده لإجراء جماعي.', 'Click to see invoice, voucher, returns and evidence. The box selects it for a bulk action.'),
             'open_hint': T('في عرض «☰ جدول».', 'In the "☰ Table" view.')},
            {'target': 'finance-reconciliation-invoice-items',
             'label': T('📦 أصناف الفاتورة', '📦 Invoice items'),
             'text': T('يقرأ أصناف الفاتورة من SOFTECH عند الضغط فقط.', 'Reads the invoice items from SOFTECH only when pressed.'),
             'open_hint': T('افتح صف مقترح.', 'Open a proposal row.')},
            {'target': 'finance-reconciliation-approve',
             'label': T('✓ اعتماد', '✓ Approve'),
             'text': T('ينشئ الربط في المرآة لدينا فقط ويخفّض «المتبقي».', 'Creates the link in our mirror only and lowers "remaining".'),
             'warn': T('اعتماد ربط خاطئ يُظهر الفاتورة مسددة وهي لا.', 'Approving a wrong link shows the invoice as paid when it is not.'),
             'open_hint': T('افتح صف مقترح بحالة «مقترحة».', 'Open a "proposed" row.')},
            {'target': 'finance-reconciliation-reject',
             'label': T('✕ رفض', '✕ Reject'),
             'text': T('يرفض هذا الربط فلا يُقترح كما هو.', 'Rejects this link so it is not proposed as is.'),
             'warn': T('لا ترفض ربطاً صحيحاً — الفاتورة ستظهر غير مسددة.', 'Do not reject a correct link — the invoice will show unpaid.'),
             'open_hint': T('افتح صف مقترح بحالة «مقترحة».', 'Open a "proposed" row.')},
            {'target': 'finance-reconciliation-approve-group',
             'label': T('✓ اعتماد المجموعة كاملة', '✓ Approve whole group'),
             'text': T('يعتمد كل سندات/فواتير الربط المركّب معاً.', 'Approves every voucher/invoice of a combined link together.'),
             'warn': T('راجع المجموعة كلها أولاً — خطأ واحد يفسدها.', 'Review the whole group first — one mistake spoils it.'),
             'open_hint': T('يظهر على المقترحات المركّبة (ليست مباشرة).', 'Shown on combined (not direct) proposals.')},
            {'target': 'finance-reconciliation-approve-high',
             'label': T('✓ اعتماد كل الثقة العالية', '✓ Approve all high confidence'),
             'text': T('يعتمد كل المقترحات عالية الثقة في النطاق ما عدا المحجوزة للمراجعة.', 'Approves every high-confidence proposal in scope except those held for review.'),
             'warn': T('يشمل كل النطاق المفلتر — ضيّق الفلاتر أولاً لو مش متأكد.', 'It covers the whole filtered scope — narrow the filters first if unsure.'),
             'open_hint': T('اختر الحالة «مقترحة».', 'Pick the "proposed" status.')},
            {'target': 'finance-reconciliation-selection',
             'label': T('شريط المحدد', 'Selection bar'),
             'text': T('شريط ثابت أسفل الجدول: «n محدد» مع إلغاء التحديد، ثم اعتماد، رفض، كتابة، عكس، أو إرسال للمراجعة للصفوف المحددة، مع ملاحظة.',
                       'A sticky bar under the table: "n selected" with Clear selection, then approve, reject, write, reverse or send to review for the ticked rows, with a note.'),
             'more': T('التحديد يبقى لما تنتقل بين الصفحات، ولو في محدد في صفحات تانية بيقولك «(منها k في صفحات تانية)»؛ وتغيير الفلتر بيمسحه. أرقام الأزرار بتتحدّث من حالة الصف الحالية، وزر الكتابة والعكس مقفولين لو مفيش صف معتمد أو مكتوب بين المحدد.',
                       'Ticks stay when you change pages, and ticks on other pages are counted as "(of which k on other pages)"; changing the filter clears them. The button counts follow each row\'s current status, and Write and Reverse are disabled when no ticked row is approved or written.'),
             'warn': T('الكتابة والعكس في SOFTECH تحتاج ضغطة ثانية للتأكيد.', 'Writing and reversing in SOFTECH need a second click to confirm.'),
             'open_hint': T('يظهر أسفل الجدول بعد تحديد صف أو أكثر.', 'Shown under the table after ticking one or more rows.')},
            {'target': 'finance-reconciliation-write-softech',
             'label': T('🖊 كتابة في SOFTECH', '🖊 Write to SOFTECH'),
             'text': T('يسجّل الربط المعتمد كسداد في SOFTECH. للمدير فقط.', 'Records the approved link as a payment in SOFTECH. Admins only.'),
             'warn': T('حين يكون مفعّلاً يغيّر رصيد الفاتورة في SOFTECH. محمي ضد التكرار.', 'When enabled it changes the invoice balance in SOFTECH. Protected against duplicates.'),
             'open_hint': T('افتح صفاً بحالة «معتمدة».', 'Open an "approved" row.')},
            {'target': 'finance-reconciliation-write-softech-all',
             'label': T('🖊 كتابة كل المعتمد في SOFTECH', '🖊 Write all approved to SOFTECH'),
             'text': T('يكتب كل المعتمد في النطاق دفعات متتالية؛ ما ترفضه الحمايات يُتخطّى.', 'Writes all approved links in scope in batches; anything the guards refuse is skipped.'),
             'warn': T('يشمل كل النطاق المفلتر. يُرفض وهو معطّل بإعداد السيرفر.', 'It covers the whole filtered scope. Refused while the server setting is off.'),
             'open_hint': T('اختر الحالة «معتمدة».', 'Pick the "approved" status.')},
            {'target': 'finance-reconciliation-reverse-softech',
             'label': T('↩ عكس من SOFTECH (مطابقة خاطئة)', '↩ Reverse from SOFTECH (wrong match)'),
             'text': T('يلغي الربط المكتوب في SOFTECH فتعود الفاتورة مفتوحة ويُرفض المقترح.', 'Undoes the written link in SOFTECH: the invoice reopens and the proposal is rejected.'),
             'warn': T('للمطابقة الخاطئة فقط — يغيّر رصيد الفاتورة في SOFTECH.', 'Only for a wrong match — it changes the invoice balance in SOFTECH.'),
             'open_hint': T('افتح صفاً بحالة «مكتوبة».', 'Open a "written" row.')},
            {'target': 'finance-reconciliation-exception-type',
             'label': T('النوع · الخطورة', 'Type · Severity'),
             'text': T('صفِّ الاستثناءات: سند مكرر، دفع زائد، مرتجع مستحق، سند بلا فاتورة…', 'Filter exceptions: duplicate voucher, overpayment, open return, orphan voucher…'),
             'when': T('ابدأ بالحرج.', 'Start with critical.'),
             'open_hint': T('تبويب «الاستثناءات».', 'The "Exceptions" tab.')},
            {'target': 'finance-reconciliation-exception-status',
             'label': T('مفتوح · قيد التحقيق · ليس خطأ · تم الحل', 'Review state filter'),
             'text': T('يعرض الاستثناءات حسب حالة المراجعة، ومعها ملاحظة القرار.', 'Shows exceptions by review state, with the decision note.'),
             'open_hint': T('تبويب «الاستثناءات».', 'The "Exceptions" tab.')},
            {'target': 'finance-reconciliation-exception-decide',
             'label': T('قرار جماعي', 'Bulk decision'),
             'text': T('علّم الحالات واكتب ملاحظة، ثم «🔍 قيد التحقيق» أو «✅ تم الحل» أو «🚫 ليس خطأ» أو «↩️ إعادة فتح».',
                       'Tick cases, write a note, then "🔍 Investigating", "✅ Resolved", "🚫 Not an error" or "↩️ Reopen".'),
             'warn': T('«تم الحل» و«ليس خطأ» محتاجين سبب. القرار لا يُفرج عن مطابقة موقوفة — اعتمدها يدوياً.',
                       '"Resolved" and "Not an error" need a reason. A decision does not release a held match — approve it by hand.'),
             'open_hint': T('تبويب «الاستثناءات»، علّم حالة أو أكتر ليظهر شريط القرار أسفل الشاشة.', 'The "Exceptions" tab; tick one or more cases and the decision bar appears at the bottom.')},
            {'target': 'finance-reconciliation-unpaid-filter',
             'label': T('غير مسددة فعلياً · تحت المراجعة · …', 'Truly unpaid · Under review · …'),
             'text': T('اختر أي فواتير تُعرض: بلا سند، تحت المراجعة، كل المفتوح، أو المسددة جزئياً.', 'Choose which invoices show: no voucher, under review, all open, or partly paid.'),
             'open_hint': T('تبويب «غير المسددة (للمالية)».', 'The "Unpaid (for finance)" tab.')},
            {'target': 'finance-reconciliation-unpaid-export',
             'label': T('⬇ تصدير Excel للإدارة المالية', '⬇ Excel export for finance'),
             'text': T('ملف بالفواتير التي ما زال عليها رصيد، لكل مورد.', 'A file of invoices still carrying a balance, per supplier.'),
             'open_hint': T('تبويب «غير المسددة (للمالية)».', 'The "Unpaid (for finance)" tab.')},
            {'target': 'finance-reconciliation-parties-search',
             'label': T('بحث بالكود أو الاسم', 'Search by code or name'),
             'text': T('ابحث عن مورد لعرض حصره.', 'Find a supplier to show its ledger.'),
             'open_hint': T('تبويب «الحصر».', 'The "Parties & ledger" tab.')},
            {'target': 'finance-reconciliation-party',
             'label': T('حصر ›', 'Ledger ›'),
             'text': T('اضغط المورد لفتح كشف حسابه بالرصيد بعد كل حركة.', 'Click the supplier to open its ledger with the balance after each movement.'),
             'open_hint': T('تبويب «الحصر».', 'The "Parties & ledger" tab.'),
             'more': T('كل الصفحة (الفلاتر والكروت والتبويبات) بتتبع الطرف المختار.\n'
                       '• جنبها ملاحظة مهمة: الاعتماد بيعمل ربط داخلي عندنا بس، والكتابة في SOFTECH خطوة منفصلة قابلة للعكس.',
                       'The whole page (filters, cards and tabs) follows the chosen party.\n'
                       '• Next to it is an important note: approving creates an internal link in our system only, and writing to SOFTECH is a separate, reversible step.'),
         },
        ],
        'hints': [
            {'target': 'finance-reconciliation-reject-group', 'label': T('✕ رفض المجموعة', '✕ Reject the group'),
             'text': T('يرفض كل روابط المجموعة المركّبة مرة واحدة، فمتتقترحش كده تاني.', 'Rejects every link of the combined group at once, so it is not proposed like this again.'),
             'when': T('لما المجموعة كلها غلط (مثلاً السندات تخص فواتير تانية).', 'When the whole group is wrong (e.g. the vouchers belong to other invoices).'),
             'warn': T('لو فيها رابط واحد صح، الفاتورة دي هتفضل ظاهرة غير مسددة — استخدم الاختيار بدل رفض الكل.', 'If one link in it is right, that invoice will show unpaid — tick the right ones instead of rejecting all.'),
             'open_hint': T('في عرض «مجمّع» على مقترح جزء من ربط مركّب.', 'In a grouped view, on a proposal that is part of a combined link.')},
            {'target': 'finance-reconciliation-approve-picked', 'label': T('✓ اعتماد المحدد ورفض الباقي', '✓ Approve ticked, reject the rest'),
             'text': T('يعتمد المقترحات اللي علّمت عليها في المجموعة ويرفض باقي مقترحاتها. في المرآة عندنا بس.', 'Approves the proposals you ticked in this group and rejects its others. In our mirror only.'),
             'when': T('لما الفاتورة أو السند ليهم أكتر من مقترح وانت عارف الصح.', 'When an invoice or voucher has several proposals and you know the right ones.'),
             'warn': T('الزائد عن المتبقي مش بيتعتمد، والباقي بيترفض — راجع الاختيار قبل الضغط.', 'Anything above the remaining amount is not approved, and the rest is rejected — check your ticks first.'),
             'open_hint': T('عرض «مجمّع حسب الفاتورة» أو «حسب السند»، ثم علّم مقترح أو أكتر.', 'The grouped by invoice or by voucher view, then tick one or more proposals.')},
            {'target': 'finance-reconciliation-partial-export', 'label': T('⬇ تصدير المدفوعات غير المكتملة', '⬇ Export incomplete payments'),
             'text': T('ملف Excel بالفواتير المسددة جزئياً والسندات اللي فيها فلوس من غير فاتورة، للنطاق المفلتر. استرداد المورد مش بيظهر كدفعة.', 'Excel of partly paid invoices and vouchers holding money with no invoice, for the filtered scope. A supplier refund is never listed as a payment.'),
             'when': T('لمتابعة الاستكمال مع المورد أو الإدارة المالية.', 'To follow up completion with the supplier or the finance office.'),
             'open_hint': T('تبويب «غير المسددة (للمالية)»، ثم «مسددة جزئياً / سندات لم تُستكمل».', 'The "Unpaid (for finance)" tab, then "Partly paid / incomplete vouchers".')},
            {'target': 'finance-reconciliation-returns-export', 'label': T('⬇ المرتجعات وسلاسل التصحيح', '⬇ Returns and correction chains'),
             'text': T('ملف Excel بالمرتجعات المستحقة على المورد وسلاسل تصحيح المدفوعات والمقبوضات.', 'An Excel file of returns owed by suppliers and the payment/receipt correction chains.'),
             'when': T('قبل مطالبة المورد بمرتجع أو مراجعة سند اتصحّح.', 'Before claiming a return from a supplier or reviewing a corrected voucher.'),
             'open_hint': T('تبويب «غير المسددة (للمالية)».', 'The "Unpaid (for finance)" tab.')},
        ],
        'updated': '2026-12-18',
        'change_note': T('شريط تحديد المقترحات بقى بشكل الشريط الموحّد: «n محدد (منها k في صفحات تانية)»، وأرقام الأزرار بتتحدّث بعد كل تحديث، وزر الكتابة والعكس مقفولين لو مفيش ما يُرسل. «كتابة كل المعتمد» بقت تُرسل «الكل» صراحةً والسيرفر بيرفض القائمة الفاضية.', 'The proposals selection bar now looks like the shared bar: "n selected (of which k on other pages)", button counts refresh after every reload, and Write and Reverse are disabled when there is nothing to send. "Write all approved" now sends "all" explicitly and the server refuses an empty list.'),
    },
    {
        'key': 'finance.gl_close',
        'tips': [_COLUMN_DRAG_TIP],
        'routes': ['/finance/close'],
        'title': T('إقفال الفترة', 'Period close'),
        'summary': T('إقفال الشهور واحد واحد: شروط الإقفال، بضاعة آخر المدة من سوفتيك وقيد الإقفال، وإعادة الفتح بسبب مكتوب. وأدوات التسليم: استيراد قيود المالية اليدوية ومطابقة دفاترها مع الدفتر العام.',
                     'Closing the months one by one: the checklist, the closing stock from SOFTECH and the closing entry, and reopening with a written reason. Plus the cutover tools: importing the finance team manual entries and checking their books against the ledger.'),
        'audience': T('المدير المالي (إقفال وإعادة فتح: ledger.finalize) والمحاسبون.', 'The finance manager (close and reopen: ledger.finalize) and accountants.'),
        'tabs': [
            {'key': 'months', 'title': T('الشهور', 'Months'),
             'body': T('اختار الشهر تظهر شروط الإقفال: المانع فيها مرتب الأول وكل شرط ليه رابط للمكان اللي بيتصلح فيه. «إقفال الشهر» بيتفتح لما كل الشروط المانعة تبقى ✓. إعادة الفتح متاحة لآخر شهور مقفولة بعدد الإعداد gl_reopen_window_months (٣ في الأول) وبسبب مكتوب، وبتفتح معاها الشهور اللي بعدها وبتتعكس قيود الإقفال.\n'
                       'حالة الشهر: «مفتوح» بيقبل ترحيل، «جاري الإقفال» الإقفال شغال والاعتماد فيه بيتأجل، «مقفول» مبيقبلش ترحيل. الشهور بتتقفل بالترتيب من أول يناير 2026.\n'
                       'لو الإقفال علّق (السيرفر اتعاد تشغيله مثلاً) والشهر فضل «جاري الإقفال»، تقدر تعيد الإقفال بعد ٣٠ دقيقة والإقفال الجديد بيستلم الشهر. قبل ٣٠ دقيقة بيرد «فيه إقفال شغال».\n'
                       'شروط الإقفال المانعة: الشهر السابق مقفول، مفيش مسودات ولا استثناءات مفتوحة في الشهر، مقارنة سوفتيك محدّثة ولا فيها فروق بدون تفسير في فحص بيمنع الإقفال، ولقطة المخزون من سوفتيك موجودة. فحوصات المقارنة الجاهزة في البداية كلها مبتمنعش الإقفال؛ المالية هي اللي بتفعّل المنع على فحص لما مصدره يطابق رقمها.\n'
                       'يعني المسودات والاستثناءات المفتوحة (ومنها «قيد يدوي مختلط») بتمنع الإقفال، وفروق أرصدة الموردين وتغطية التسجيل الآلي بتظهر تنبيه بس.\n'
                       '«تغييرات متأخرة لسه مش متصححة» تنبيه كمان: عدد صفوف «تغيير في فترة مغلقة» المفتوحة من شهور قبل الشهر ده، ورابطها بيفتح الصفوف دي في الاستثناءات. مبيمنعش الإقفال، بس رقمها لسه مش داخل الدفتر.\n'
                       'العدد ده بيشمل اللي الترحيل لقاه بس: الترحيل المجدول بيبدأ من أقدم شهر مفتوح، فتغيير سوفتيك في شهر مقفول مبيتكشفش غير بإعادة ترحيل تغطي الشهر ده.',
                       'Pick a month to see its checklist: blocking items first, each linking to where it is fixed. "Close the month" unlocks when every blocking item is ✓. Reopening is allowed for the latest closed months, as many as the setting gl_reopen_window_months says (3 at first), with a written reason, and reopens the months after it too and reverses their closing entries.\n'
                       'Month status: "Open" takes postings, "Closing" means a close is running and approvals into it wait, "Closed" takes no postings. Months close in order from January 2026.\n'
                       'If a close got stuck (a server restart, say) and the month stays "Closing", you can retry the close after 30 minutes and the new run takes the month over. Before 30 minutes it answers "a close is running".\n'
                       'Blocking items: the previous month is closed, no drafts and no open exceptions in the month, the SOFTECH comparison is fresh with no unexplained difference on a check that blocks the close, and the SOFTECH stock snapshot is present. The comparison checks as first installed all do not block the close; finance turns blocking on for a check once its source reproduces finance\'s figure.\n'
                       'So drafts and open exceptions (including a "Mixed manual entry") block a close, while supplier-balance differences and the automatic-drafting coverage show a warning only.\n'
                       '"Late changes not corrected yet" is a warning too: the count of open "closed-period change" rows from months before this one, linking to those rows in Exceptions. It does not block the close, but those figures are not in the ledger yet.\n'
                       'That count holds only what a run has raised: the scheduled run starts at the earliest open month, so a SOFTECH change in a closed month is detected only by a redraft covering that month.')},
            {'key': 'stock', 'title': T('بضاعة آخر المدة', 'Closing stock'),
             'body': T('معاينة قيمة المخزون لكل مخزن في آخر الشهر (داخل أو مستبعد) وجدول ربط المخازن بالفروع.\n'
                       'بضاعة آخر المدة بتشمل مخازن الحجر (الكوارنتين) لأغراض المحاسبة بس؛ ده مش معناه إنها متاحة للبيع. المخزن المقفول (زي مخزن 110) بيتستبعد.\n'
                       'المخزن اللي لقطته ناقصة بيمنع الإقفال. لقطات شهور قبل نوفمبر 2026 الناقصة بتتحمل من آخر لقطة قبلها (الإعداد gl_stock_carry_forward_until)، ومن نوفمبر لازم تتشغل تقرير رصيد المخازن في تاريخ من سوفتيك آخر كل شهر. التحميل بيكون من آخر لقطة فيها أصناف للمخزن، واللقطة الفاضية اللي في النص بتتخطى. وصنف في التقرير من غير كمية أو تكلفة بيوقف الفحص وبيسمّي المخزن: صلّحه في سوفتيك.\n'
                       'قيد البضاعة: مدين 1390 ودائن 5302 لكل فرع، وبيتعكس تلقائياً أول الشهر اللي بعده. في ديسمبر بدل العكس بيتقفل حساب السنة على الأرباح المرحلة 2409 وبيتحمل مخزون أول المدة للسنة الجاية. رصيد 2409 لسنة 2026 لكل فرع مش نتيجة فرع مفيدة لأن سطر مخزون أول المدة ما عليهوش فرع.',
                       'A preview of the stock value per store at month-end (included or excluded) and the store-to-branch map.\n'
                       'Closing stock includes the quarantine stores, for accounting only; that does not make them available for sale. A closed store (such as store 110) is excluded.\n'
                       'A store with a missing snapshot blocks the close. Missing snapshots for months before November 2026 are carried from the last earlier snapshot (the setting gl_stock_carry_forward_until); from November, run SOFTECH\'s stock-at-date report at each month-end. The carry uses the last snapshot where the store has lines; an empty report in between is skipped. A report line with no quantity or cost stops the check and names the store: fix it in SOFTECH.\n'
                       'The stock entry is Dr 1390 / Cr 5302 per branch, reversed automatically on the 1st of the next month. In December, instead of the reversal, the year is closed to retained earnings 2409 and next year\'s opening stock is carried. The per-branch 2409 figure for 2026 is not a meaningful branch result, because the opening stock line carries no branch.')},
            {'key': 'cutover', 'title': T('الاستيراد والمطابقة', 'Import and validation'),
             'body': T('رفع دفتر يومية المالية ومعاينته قبل الاستيراد، ثم تقرير مطابقة بالفروق مع الدفتر العام.\n'
                       'حالة «شهره مقفول»: قيد تاريخه في شهر مقفول أو بيتقفل مبيتستوردش، لأن مسودته مش هتتعتمد أبداً. افتح الشهر الأول لو لازم يدخل.\n'
                       'ملف كله قيود مختلطة ينفع يتستورد برضه: اللي مش متحدد منها بيتعلّق في الاستثناءات لحد قرار المحاسب.',
                       'Upload the finance journal and preview it before importing, then a validation report of differences against the ledger.\n'
                       'The status "month closed": an entry dated in a closed or closing month is not imported, because its draft could never be approved. Reopen the month first if it has to go in.\n'
                       'A file of only mixed entries can still be imported: the ones not ticked wait in Exceptions for an accountant\'s decision.')},
        ],
        'tour': [
            {'target': 'finance-gl-close-months', 'label': T('شهور السنة', 'Months of the year'),
             'text': T('كل شهر بحالته (مفتوح، جاري الإقفال، مقفول) ومين أقفله وبضاعة آخر المدة. اضغط شهر تظهر شروطه تحت.', 'Each month with its status (open, closing, closed), who closed it and the closing stock. Click a month to see its checklist below.'),
             'warn': T('الإقفال بيرحّل قيد بضاعة آخر المدة، وإعادة الفتح بتتسجل بسبب.', 'Closing posts the closing-stock entry, and a reopen is logged with its reason.')},
            {'target': 'finance-gl-close-checklist', 'label': T('شروط الإقفال', 'Close checklist'),
             'text': T('المانع فيها ظاهر الأول وكل شرط ليه رابط للمكان اللي بيتصلح فيه. «إعادة الفحص» بيقرأ من سوفتيك.', 'Blocking items come first, each linking to where it is fixed. "Re-check" reads from SOFTECH.'),
             'warn': T('الفحص بيقرأ من سوفتيك وممكن ياخد وقت.', 'The check reads from SOFTECH and can take a while.')},
            {'target': 'finance-gl-close-action', 'label': T('إقفال / إعادة فتح', 'Close / reopen'),
             'text': T('«إقفال الشهر» بيتفتح لما كل المانع يبقى ✓. إعادة الفتح بسبب مكتوب، وبتفتح الشهور اللي بعده.', 'Close unlocks when every blocking item is ✓. Reopening needs a written reason and reopens the later months too.'),
             'warn': T('إقفال ديسمبر بيقفل السنة كمان، وإعادة الفتح متاحة لآخر الشهور المقفولة بس.', 'Closing December also closes the year; reopening is limited to the latest closed months.'),
             'open_hint': T('اختار شهر مفتوح (للإقفال) أو مقفول حديثاً (لإعادة الفتح).', 'Pick an open month (to close) or a recently closed one (to reopen).')},
            {'target': 'finance-gl-close-stock', 'label': T('بضاعة آخر المدة', 'Closing stock'),
             'text': T('قيمة المخزون لكل مخزن في آخر الشهر. «معاينة من سوفتيك» بتقرأ الآن من غير ما تحفظ.', 'Stock value per store at month-end. "Preview from SOFTECH" reads now without saving.'),
             'warn': T('المخزن المستبعد أو الناقص بيغيّر قيد الإقفال.', 'An excluded or missing store changes the closing entry.'),
             'open_hint': T('تبويب «بضاعة آخر المدة».', 'The "Closing stock" tab.')},
            {'target': 'finance-gl-cutover-import', 'label': T('استيراد قيود المالية', 'Import finance entries'),
             'text': T('ارفع دفتر يومية المالية، عاين التجميع بالحالة، حدد المختلط اللي عايزه، واستورد مسودات.', 'Upload the finance journal, preview the grouping by status, tick the mixed groups you want, then import drafts.'),
             'when': T('مرة وقت التسليم، ومرة لو المالية بعتت ملف معدّل.', 'Once at cutover, and again if finance sends a corrected file.'),
             'open_hint': T('تبويب «الاستيراد والمطابقة».', 'The "Import and validation" tab.')},
            {'target': 'finance-gl-cutover-validate', 'label': T('مطابقة الدفاتر', 'Books validation'),
             'text': T('ارفع ملف المالية وهتنزّل تقرير بالفروق مع الدفتر العام، ومعاه عدد الفروق وإجماليها.', 'Upload the finance file to download a report of differences against the ledger, with the count and total.'),
             'open_hint': T('تبويب «الاستيراد والمطابقة».', 'The "Import and validation" tab.')},
        ],
        'updated': '2026-12-17',
        'change_note': T('الأعمدة بقت تتحرك: اسحب عنوان العمود لمكان تاني (أو Alt+←/→) والترتيب بيتحفظ ليك؛ «استعادة الترتيب» يرجّعه للأصل.', 'Columns can now be moved: drag a header to a new place (or Alt+←/→); the order is saved for you, and «استعادة الترتيب» restores it.'),
    },
    {
        'key': 'finance.gl_subledgers',
        'tips': [_COLUMN_DRAG_TIP],
        'routes': ['/finance/subledgers'],
        'title': T('الأستاذ المساعد', 'Sub-ledgers'),
        'summary': T('أرصدة الموردين والدائنين وأوراق الدفع والعملاء والعاملين والشركاء طرف بطرف، مربوطة بحساباتها في الدفتر العام. افتتاحي ومدين ودائن وختامي لأي فترة.',
                     'Balances of suppliers, creditors, notes payable, customers, employees and partners party by party, tied to their ledger accounts. Opening, debit, credit and closing for any period.'),
        'audience': T('المحاسبون والمدير المالي (ledger.view، والتصدير ledger.export).', 'Accountants and the finance manager (ledger.view; export needs ledger.export).'),
        'tabs': [
            {'key': 'suppliers', 'title': T('الموردون', 'Suppliers'),
             'body': T('حساب ٢٣٤١ لكل مورد. «مقارنة بسداد الموردين» تحط رصيد الدفتر جنب رصيد سداد الموردين في آخر الفترة، والفرق بالأحمر.',
                       'Account 2341 per supplier. "Compare with supplier payments" sets the ledger balance beside the supplier-payments balance at the end of the period, with differences in red.')},
            {'key': 'creditors', 'title': T('الدائنون', 'Creditors'),
             'body': T('حساب ٢٣٥١ لكل طرف.', 'Account 2351 per party.')},
            {'key': 'notes_payable', 'title': T('أوراق الدفع', 'Notes payable'),
             'body': T('الشيكات المفتوحة مجمّعة بشهر الاستحقاق. اضغط الشهر تظهر شيكاته.',
                       'Open cheques grouped by the month they fall due. Click a month to see its cheques.')},
            {'key': 'customers', 'title': T('العملاء', 'Customers'),
             'body': T('حساب ١٣٤١ لكل عميل. الصف المربوط بطرف مؤكد فيه رابط لمستحقات التعاقدات.',
                       'Account 1341 per customer. A row tied to a confirmed party links to the contract receivables.')},
            {'key': 'employees', 'title': T('العاملون', 'Employees'),
             'body': T('حساب ١٣٥١ لكل موظف.', 'Account 1351 per employee.')},
            {'key': 'partners', 'title': T('الشركاء', 'Partners'),
             'body': T('جاري الشركاء حساب بحساب (مفيش طرف هنا، كل حساب صف).', 'Partners current accounts, account by account (no party here, each account is a row).')},
        ],
        'tour': [
            {'target': 'finance-gl-subledger-tabs', 'label': T('أنواع الأستاذ المساعد', 'Sub-ledger kinds'),
             'text': T('كل تبويب أستاذ مساعد بحسابه. اختار الفترة فوق تتغير الأرصدة: افتتاحي قبل أول الفترة، وحركة الفترة، وختامي.',
                       'Each tab is one sub-ledger with its account. Pick the period above: opening before the period starts, the period movement, and closing.'),
             'warn': T('صف «بدون طرف» فيه السطور اللي ما اتحددش لها طرف، وبيدخل في الإجمالي.', 'The "no party" row holds lines with no party and is included in the total.')},
            {'target': 'finance-gl-subledger-link', 'label': T('رابط الطرف', 'Party link'),
             'text': T('الطرف المؤكد ليه رابط لسداد الموردين (للمورد) أو لمستحقات التعاقدات (للعميل) على نفس الطرف. اضغط أي صف لفتح كشف حسابه.',
                       'A confirmed party links to supplier payments (supplier) or contract receivables (customer) on the same party. Click any row to open its account statement.'),
             'when': T('لما رصيد طرف محتاج مراجعة بالمستندات.', 'When a party balance needs checking against its documents.'),
             'open_hint': T('تبويب «الموردون» أو «العملاء».', 'The "Suppliers" or "Customers" tab.')},
        ],
        'updated': '2026-12-17',
        'change_note': T('الأعمدة بقت تتحرك: اسحب عنوان العمود لمكان تاني (أو Alt+←/→) والترتيب بيتحفظ ليك؛ «استعادة الترتيب» يرجّعه للأصل.', 'Columns can now be moved: drag a header to a new place (or Alt+←/→); the order is saved for you, and «استعادة الترتيب» restores it.'),
    },
    {
        'key': 'finance.gl_softech_compare',
        'tips': [_COLUMN_DRAG_TIP],
        'routes': ['/finance/softech-compare'],
        'title': T('مقارنة سوفتيك', 'SOFTECH comparison'),
        'summary': T('الدفتر العام جنب سوفتيك لشهر واحد: مبيعات ومشتريات ومصروفات ومخزون وأرصدة الموردين، فرع بفرع. الفرق اللي فوق حد التسامح لازم يتفسّر قبل إقفال الشهر.',
                     'The general ledger beside SOFTECH for one month: sales, purchases, expenses, stock and supplier balances, branch by branch. A difference over its tolerance must be explained before the month closes.'),
        'audience': T('المحاسبون والمدير المالي (التفسير: ledger.approve، وإعدادات الفحوصات: ledger.edit).', 'Accountants and the finance manager (explaining needs ledger.approve; check settings need ledger.edit).'),
        'tour': [
            {'target': 'finance-gl-compare-refresh', 'label': T('تحديث المقارنة', 'Refresh the comparison'),
             'text': T('«تحديث الآن» بيقرأ من سوفتيك ويحسب الفروق في الخلفية، وشريط التقدم بيظهر لحد ما يخلص. الأرقام المعروضة محفوظة من آخر تحديث.',
                       '"Refresh now" reads from SOFTECH and recomputes in the background, with a progress bar until it finishes. The figures shown are stored from the last refresh.'),
             'warn': T('لو فيه تحديث تاني شغال، التحديث ده بيستنى. وبعد أي تعديل في القيود الأرقام بتبقى قديمة لحد التحديث.', 'If another refresh is running this one waits. After entries change the figures are out of date until refreshed.')},
            {'target': 'finance-gl-compare-grid', 'label': T('جدول المقارنة', 'Comparison grid'),
             'text': T('كل صف فحص لفرع أو مورد: الدفتر، سوفتيك، والفرق. الأحمر فرق فوق التسامح ولسه ما اتفسّرش. اضغط صف لتفاصيله.',
                       'One check for a branch or supplier per row: ledger, SOFTECH, difference. Red = over tolerance and unexplained. Click a row for details.'),
             'more': T('• فلتر «كل الفحوصات» يقبل أكثر من فحص معاً.\n• الفحوصات الخمسة (المبيعات والمشتريات والمخزون بالتكلفة والمصروفات وأرصدة الموردين) كلها في البداية مبتمنعش الإقفال، لأن رقم المالية لسه مش بيتطابق مع مصدره في سوفتيك.\n• لما مصدر يطابق رقم المالية، المالية بتفعّل «يمنع الإقفال» على فحصه، وساعتها أي فرق فوق التسامح بدون تفسير يمنع إقفال الشهر.\n• فروق أرصدة الموردين بتظهر تنبيه بس ومبتمنعش أبداً.\n• المقارنة بتتحدّث ليلاً الساعة 3:30 لو الجدولة شغالة. تحديث شهر مقفول بيعيد حساب الأرقام ويسيب التفسيرات، والشهر اللي بيتقفل مبيتحدّثش.',
                       '• The "All checks" filter takes several checks at once.\n• All five checks start out not blocking a close, because finance\'s figure is not yet reproduced from its SOFTECH source.\n• When a source matches finance\'s figure, finance turns "blocks close" on for that check; then an unexplained difference over tolerance stops the month closing.\n• Supplier-balance differences only warn and never block.\n• Nightly refresh at 03:30 when the schedule is on. A closed month can be refreshed (explanations kept); a closing month cannot.'),
             'when': T('قبل إقفال الشهر، أو لما رقم في سوفتيك ما بيطابقش الدفتر.', 'Before closing the month, or when a SOFTECH figure does not match the ledger.')},
            {'target': 'finance-gl-compare-detail', 'label': T('تفاصيل الفرق والتفسير', 'Difference detail and explanation'),
             'text': T('الفرق باليوم، وسطور الدفتر، وسطور سوفتيك، وتحتهم خانة التفسير. التفسير بيحوّل الصف لمفسَّر، ولو الفرق اتغيّر بعده بيرجع يطلب تفسير جديد.',
                       'Difference by day, ledger lines and SOFTECH lines, plus the explanation box. If the difference changes after you explain, it asks again.'),
             'warn': T('التفسير مش بيغيّر أي رقم، بس بيسجّل السبب باسمك وتاريخه.', 'An explanation changes no figure; it records the reason with your name and date.'),
             'open_hint': T('اضغط أي صف في الجدول.', 'Click any row in the grid.')},
        ],
        'updated': '2026-12-17',
        'change_note': T('الأعمدة بقت تتحرك: اسحب عنوان العمود لمكان تاني (أو Alt+←/→) والترتيب بيتحفظ ليك؛ «استعادة الترتيب» يرجّعه للأصل.', 'Columns can now be moved: drag a header to a new place (or Alt+←/→); the order is saved for you, and «استعادة الترتيب» restores it.'),
    },
]
