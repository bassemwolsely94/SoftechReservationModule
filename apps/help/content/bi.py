from . import T

# grid wave 3 (2026-12-17): movable columns — same wording as purchasing._COLUMN_DRAG_TIP
_COLUMN_DRAG_TIP = T(
    'اسحب عنوان أي عمود في الجدول لمكان تاني (أو Alt+← / Alt+→ من الكيبورد) — الترتيب بيتحفظ ليك انت بس، و«استعادة الترتيب» يرجّعه للأصل. ملفات Excel بتفضل بترتيبها الثابت.',
    'Drag any column header in a table to a new place (or Alt+← / Alt+→ on the keyboard) — the order is saved for you only, and «استعادة الترتيب» puts it back. Excel files keep their fixed order.')

_DEBT_TAB = T('افتح تبويب «الديون والنقدية».', 'Open the "Debt & cash" tab.')
_PLANS_TAB = T('افتح تبويب «الخطط» واختر خطة.', 'Open the "Plans" tab and pick a plan.')
_OFFICIAL_TAB = T('افتح تبويب «القوائم الرسمية».', 'Open the "Official statements" tab.')
_TOPUPS_TAB = T('افتح تبويب «مصروفات خارج سوفتيك».', 'Open the "Off-SOFTECH expenses" tab.')
_RECON_TAB = T('افتح تبويب «المطابقة».', 'Open the "Reconciliation" tab.')
_BRANCHES_TAB = T('افتح تبويب «الفروع».', 'Open the "Branches" tab.')
_ACCESS_TAB = T('تبويب «الصلاحيات» يظهر لمن يدير الأذونات فقط.', 'The "Access" tab shows only for those who manage grants.')

MODULE = {
    'key': 'bi', 'group': 'analytics', 'icon': '🧭',
    'brief': T('ذكاء الأعمال للمالك: الأرقام الفعلية شهرياً لكل فرع، والقوائم الرسمية، والمطابقة بينهما.',
               'Owner business intelligence: monthly actuals by branch, the official statements, and the reconciliation between them.'),
    'title': T('ذكاء الأعمال', 'Business intelligence'),
    'summary': T(
        'شاشة للمالك ومن يمنحه المالك إذناً باسمه. تعرض الأرقام الفعلية لكل شهر (النظام من SOFTECH والدفتر المالي) '
        'جنباً إلى جنب مع القوائم الرسمية (المدقّقة أو المقدّمة) التي يدخلها المحاسب، مع مصروفات خارج SOFTECH تُوزَّع على الفروع بقاعدة ثابتة، '
        'وتبويب مطابقة يبيّن الفرق لكل بند ويطلب تفسيره. الأرقام كلها يحسبها السيرفر بقواعد ثابتة؛ الشاشة تعرضها وتحفظ ما تكتبه فقط. '
        'الدخول يحتاج صلاحية الدور وإذناً مسمّى باسمك، والشاشة لا تكتب في SOFTECH أبداً.',
        'A screen for the owner and anyone the owner grants access to by name. It shows each month\'s actuals (the system, from SOFTECH and the '
        'finance ledger) next to the official statements (audited or filed) the accountant enters, plus expenses outside SOFTECH spread across the '
        'branches by a fixed rule, and a reconciliation tab that shows the difference per line and asks for an explanation. '
        'The server calculates every figure with fixed rules; the screen only shows them and saves what you type. '
        'Opening it needs both the role permission and a grant in your name, and the screen never writes to SOFTECH.'),
    'journeys': [
        {'key': 'month_close', 'shell': 'desktop',
         'title': T('مراجعة سنة: من الفعلي إلى المطابقة', 'Reviewing a year: from actuals to reconciliation'),
         'summary': T('اقرأ الفعلي، أدخل الرسمي، ثم فسّر أي فرق.',
                      'Read the actuals, enter the official figures, then explain any difference.'),
         'steps': [
            {'screen': 'bi.main', 'target': 'bi-actuals-grid', 'perm': 'bi',
             'label': T('جدول الأشهر', 'Month grid'),
             'text': T('اختر السنة وتبديل «النظام / الرسمي». الأشهر غير المكتملة عليها «مبدئي».',
                       'Pick the year and the "System / Official" toggle. Months not complete yet carry "Provisional".')},
            {'screen': 'bi.main', 'target': 'bi-official-grid', 'perm': 'bi',
             'label': T('جدول القوائم الرسمية', 'Official statements grid'),
             'text': T('اكتب الرقم الرسمي في خانة البند والسنة؛ يُحفظ عند الخروج من الخانة.',
                       'Type the official figure in the line and year cell; it saves when you leave the cell.'),
             'open_hint': _OFFICIAL_TAB},
            {'screen': 'bi.main', 'target': 'bi-recon-table', 'perm': 'bi',
             'label': T('جدول المطابقة', 'Reconciliation table'),
             'text': T('اكتب سبب كل فرق بين الرسمي والنظام. الملاحظة القديمة تُظلَّل لو تغيّر الفرق.',
                       'Write the reason for each difference between official and system. An old note is highlighted if the difference changed.'),
             'open_hint': _RECON_TAB},
         ]},
    ],
    'flows': [
        {
            'key': 'overview',
            'title': T('جولة في ذكاء الأعمال', 'A tour of Business intelligence'),
            'summary': T('الفعلي شهرياً ← القوائم الرسمية ← المطابقة وتفسير الفروق.',
                         'Monthly actuals → the official statements → the reconciliation and its explanations.'),
            'steps': [
                {'target': 'bi-main-tabs', 'route': '/bi',
                 'text': T('تبويبات الشاشة: الفعلي، الديون والنقدية، القوائم الرسمية، مصروفات خارج سوفتيك، المطابقة، الفروع.',
                           'The screen\'s tabs: Actuals, Debt & cash, Official statements, Off-SOFTECH expenses, Reconciliation, Branches.')},
                {'target': 'bi-actuals-grid', 'route': '/bi',
                 'text': T('الأرقام الفعلية لكل شهر يحسبها السيرفر؛ البنود العريضة إجماليات.',
                           'Each month\'s actuals, calculated by the server; bold lines are totals.')},
                {'target': 'bi-actuals-export', 'route': '/bi',
                 'text': T('تصدير السنة المعروضة إلى Excel، مع ورقة لكل الفروع.',
                           'Export the year shown to Excel, with a sheet for every branch.')},
            ],
        },
    ],
}

SCREENS = [
    {
        'key': 'bi.main',
        'routes': ['/bi'],
        'title': T('ذكاء الأعمال', 'Business intelligence'),
        'summary': T('الفعلي الشهري، القوائم الرسمية، المصروفات خارج سوفتيك، المطابقة، وتواريخ الفروع.',
                     'Monthly actuals, official statements, off-SOFTECH expenses, reconciliation and branch dates.'),
        'audience': T('المالك ومن منحه المالك إذناً باسمه (مع موديول «ذكاء الأعمال للملاك» في «الصلاحيات»). من دون الإذن تظهر رسالة «ليس لديك صلاحية».',
                      'The owner and anyone granted by name (with the "Owner BI" module on Permissions). Without the grant a "no access" message shows.'),
        'tabs': [
            {'key': 'actuals', 'title': T('الفعلي', 'Actuals'),
             'body': T('جدول 12 شهراً لبنود قائمة الدخل. اختر السنة، وبدّل بين «النظام» (من SOFTECH والدفتر) و«الرسمي»، وفلتر الفرع أو «كل الشركة». '
                       'الشهر غير المكتمل عليه شارة «مبدئي». البنود الإجمالية (مجمل الربح، صافي الأرباح) بخط عريض لأن السيرفر يحسبها. '
                       'في عرض «الرسمي» تظهر تحت البنود صفوف «فرق التسوية»: الرسمي − النظام موزّعاً على الأشهر، بجانب الأرقام ولا يُضاف إليها. '
                       'سنة لا توجد لها بيانات في SOFTECH تُعرض في «الرسمي» من القوائم الرسمية موزّعة بالتساوي على الأشهر (النصف الأول على 6 أشهر) وعليها شارة «رسمي»؛ عرض «النظام» يبقى فارغاً لها. '
                       '«تصدير Excel» ينزّل الجدول بنفس الفرع المختار. سطر صغير يبيّن تقدّم الاسترجاع التاريخي للأشهر القديمة. وتحت جدول «النظام» جدول «مجمل الربح بعد خسائر المخزون».',
                       'A 12-month grid of the income-statement lines. Pick the year, switch between "System" (from SOFTECH and the ledger) and "Official", and filter by branch or "Whole company". '
                       'A month that is not complete carries a "Provisional" badge. The total lines (gross profit, net profit) are bold because the server calculates them. '
                       'In the "Official" view, "Reconciliation difference" rows show under the lines: official − system spread over the months, next to the figures and never added to them. '
                       'A year SOFTECH holds no data for is shown in "Official" from the official statements, spread evenly over the months (a first half over 6 months), with an "Official" badge; the "System" view stays empty for it. '
                       '"Export Excel" downloads the grid for the branch you picked. A small line shows the progress of the historical back-fill of old months. Under the "System" grid, a second grid shows gross profit after stock losses.')},
            {'key': 'debt', 'title': T('الديون والنقدية', 'Debt & cash'),
             'body': T('ثلاثة أقسام لسنة واحدة. «التسهيلات البنكية»: جدول بالجهة والنوع والحد والمسحوب والسعر والحالة؛ اضغط أي صف لتفتح لوحة جانبية فيها الشروط وأسعار الفائدة المرجعية وأرقام البنك الشهرية (تُحفظ كل خانة عند الخروج منها) والجدول المتوقع. '
                       'الفائدة الشهرية المتوقعة = الرصيد × السعر السنوي ÷ 12؛ والجدول توقّع فقط، أما الحساب الفعلي فبأرقام البنك التي تدخلها. «تنزيل القالب» و«رفع ملف» لإدخال عدة أشهر دفعة واحدة؛ الرفع يستبدل الصف كله مثل الحفظ اليدوي (الخانة الفارغة = 0)؛ لو فيه أخطاء تظهر السطور المرفوضة ولا يُحفظ شيء. '
                       'لو وُجدت قروض مكتوبة يدوياً في مدخلات النقدية يظهر شريط «تحويل»: اختر التسهيل ثم «تم التحويل إلى تسهيل» فيُوقَف البند اليدوي ويحمل التسهيل جدول سداده (لا يُحسب القرض مرتين). '
                       '«النقدية ورأس المال العامل»: النقدية والمخزون والعملاء والموردون في نهاية كل شهر، وأيام المخزون والتحصيل والسداد ودورة النقدية. مصدر كل رصيد بالترتيب: مدخل ← رسمي ← دفتر الأستاذ (لشهر مقفل) ← لقطة شهرية؛ ويظهر تحت الرقم. '
                       'الرقم المأخوذ من لقطة شهرية مائل وعليه «مبدئي» لأنه لم يُقفل بعد. اكتب رقماً في الخانة ليصير «مدخل» ويتقدّم على غيره؛ امسحه فيعود المصدر التالي. الأيام تُحسب على آخر 3 أشهر. الرقم غير المتاح يظهر «—» ولا يُقدَّر أبداً. '
                       '«النسب البنكية»: DSCR = EBITDA آخر 12 شهراً ÷ (الفوائد + الأصل المسدَّد) في 12 شهراً؛ تغطية الفوائد = (EBITDA − الإهلاك) ÷ الفوائد؛ الدين / EBITDA = الرصيد المسحوب ÷ EBITDA؛ الاستخدام % = المسحوب ÷ الحد × 100؛ ونسبة التداول من الميزانية الرسمية. '
                       'أي نسبة ينقصها مدخل تظهر «—»، والمقام الصفر أو السالب يظهر «غير ذي معنى». حدود التعهّد الافتراضية لكل تسهيل: DSCR لا يقل عن 1.25، والدين / EBITDA لا يزيد على 3.00، والاستخدام لا يزيد على 85%، وتُعدَّل من شروط التسهيل. '
                       'الخلية الحمراء = تجاوز لحدّ أحد التسهيلات (مرّر المؤشر لترى التسهيل والحد والقيمة الدقيقة). «تصدير Excel» ينزّل السنة.',
                       'Three sections for one year. "Bank facilities": a table of lender, type, limit, drawn, rate and status; click a row to open a side panel with the terms, the reference-rate rows, the bank\'s monthly figures (each cell saves when you leave it) and the projected schedule. '
                       'Projected monthly interest = balance x annual rate / 12; the schedule is a projection only, and the actuals use the bank figures you enter. "Download template" and "Upload file" enter several months at once; an upload replaces the whole row like a manual save (a blank cell = 0); if there are errors the rejected rows show and nothing is saved. '
                       'When loans were typed by hand in the cash inputs a "Convert" strip shows: pick the facility and press "Converted to a facility" - the hand-typed row is switched off and the facility carries its repayment schedule (a loan is never counted twice). '
                       '"Cash and working capital": cash, inventory, receivables and payables at each month end, plus stock, receivable and supplier days and the cash cycle. Each balance comes from the first source that has it: entered, then official, then the ledger (a closed month), then a monthly snapshot; the source shows under the figure. '
                       'A figure from a monthly snapshot is italic and marked "Provisional" because the month is not closed yet. Type a number in the cell to make it "Entered", which wins over the others; clear it to go back to the next source. Days use the trailing 3 months. A figure that is not available shows "-" and is never estimated. '
                       '"Bank ratios": DSCR = trailing-12-month EBITDA / (interest + principal paid) over 12 months; interest cover = (EBITDA - depreciation) / interest; debt / EBITDA = drawn balance / EBITDA; utilisation % = drawn / limit x 100; the current ratio comes from the official balance sheet. '
                       'A ratio with a missing input shows "-", and a zero or negative denominator shows "Not meaningful". Default covenants per facility: DSCR at least 1.25, debt / EBITDA at most 3.00, utilisation at most 85%, editable in the facility terms. '
                       'A red cell = a facility limit is breached (hover to see the facility, the limit and the exact value). "Export Excel" downloads the year.')},
            {'key': 'plans', 'title': T('الخطط', 'Plans'),
             'body': T('موازنات وخطط طويلة المدى ودراسات تُبنى على آخر 12 شهراً فعلية قبل «شهر الأساس». «+ خطة جديدة» تفتح صفاً: الاسم والنوع وشهر الأساس والمدة؛ ثم اضغط الخطة في الجدول لتفتح تحته (الرابط يحفظ مكانك). '
                       'للخطة ثلاث حالات: «مسودة» تقبل التعديل، و«معتمدة» للقراءة فقط (يعتمدها المالك بعد تشغيل مطابق للمدخلات الحالية)، و«مقفلة» للقراءة فقط. لتغيير خطة معتمدة اضغط «نسخة معدلة» فتنشأ مسودة جديدة برقم نسخة أعلى تحمل نفس المدخلات؛ واعتماد النسخة الجديدة يقفل القديمة. '
                       '«الرصيد الافتتاحي»: بنود الميزانية في شهر الأساس، تُنسخ من الأرقام الرسمية (شارة «رسمي») ويمكنك تعديلها (شارة «مدخل»)؛ يظهر سطر الأصول والخصوم والملكية والفرق بالأحمر حتى تتوازن. '
                       '«الافتراضات»: جدول لكل مجموعة (المبيعات والهامش، المصروفات والإيرادات بند بند مع طريقة الاحتساب، أيام المخزون والتحصيل والسداد، الضريبة والتضخم) وعمود لكل سنة. اضغط خلية لتكتب القيمة و«لماذا؟» معاً (السبب مطلوب)؛ «+ تخصيص» يضيف قيمة لشهر معيّن أو لفرع معيّن. الخلية الرمادية = لا افتراض مكتوب فتُستخدم القيمة الافتراضية، وتظهر قائمة «افتراضات لم تُكتب» تحت النتائج. '
                       '«الأحداث»: فتح فرع (مبيعات النضج والتكلفة الشهرية)، إغلاق فرع، إنفاق رأسمالي (يُهلك على عمره الإنتاجي)، وسحب تسهيل (النوع والسعر والسداد؛ والمدة لقرض لأجل). لكل حدث تاريخ وسبب. '
                       '«تشغيل» يحسب الخطة على السيرفر؛ نفس المدخلات لا تُحسب مرتين. النتائج: المشاكل أولاً (الأحمر يوقف التشغيل)، ثم تبويب لكل سنة وأربعة جداول شهرية: قائمة الدخل (اختر الإجمالي أو الشركة أو فرعاً)، التدفق النقدي، الميزانية المختصرة، النسب البنكية؛ وسطر «نقطة التعادل» لكل سنة. لو تغيّرت المدخلات بعد التشغيل يظهر «تغيّرت المدخلات — شغّل الخطة لتحديث النتائج». '
                       'قد يُقفل التدفق النقدي والميزانية والنسب مع بيان السبب: إما أن الرصيد الافتتاحي ناقص أو غير متوازن، أو أن أيام المخزون أو التحصيل أو السداد غير متاحة من الأساس؛ لا يُقدَّر رقم ناقص أبداً. '
                       'نسبة الدين / EBITDA تحسب على كل الدين في ميزانية الخطة (قصير وطويل الأجل). فرع جديد بلا «مدة النمو» تُفترض مدته 12 شهراً (وتظهر في قائمة الافتراضات المستخدمة). الخطة المعتمدة تحتفظ بالتشغيل الذي اعتُمدت به فلا تتغير أرقامها ولا يظهر لها زر «تشغيل». المسودة تقبل «حذف» بنقرتين («تأكيد الحذف»)، ولا يمكن تغيير سنة الأساس أو شهره أو المدة بعد إدخال افتراضات أو أحداث أو أرصدة. '
                       '«مسحوبات الملاك»: افتراض بمبلغ شهري بالجنيه على مستوى الشركة (الافتراضي صفر)؛ يخفض النقدية والملكية ولا يغيّر الربح ولا DSCR ولا EBITDA، وليس خدمة دين. '
                       'فرع بدأ البيع داخل الاثني عشر شهراً الأساس وعمل 3 أشهر على الأقل تُملأ أشهره الفارغة بمتوسط أشهر عمله ويُذكر كتقدير؛ وفرع أُغلق داخلها تبقى بنوده صفراً في الخطة كلها. '
                       'لا يُعدّ الفرع مغلقاً إلا إذا سُجّل إغلاقه في «الفروع» أو بلا مبيعات شهرين متتاليين على الأقل في آخر الأساس؛ شهر أخير واحد بلا مبيعات تحذير فقط ويبقى الفرع في الخطة. '
                       'في جدول «منخفض / أساسي / مرتفع» صف «أول شهر بلا تغطية (EBITDA ≤ 0)»: أول شهر يكون فيه EBITDA لآخر 12 شهراً صفراً أو سالباً فتصير DSCR «غير ذات معنى» ولا تُحسب إخلالاً. '
                       '«اختبارات الضغط» (تظهر تحت النتائج بعد التشغيل، وتُحسب من التشغيل الظاهر ولا يُحفظ منها شيء): '
                       '١) «منخفض / أساسي / مرتفع»: جدول بصافي الربح لكل سنة والنقدية الختامية وأدنى نقدية وأدنى DSCR وشهر كل منهما، وأول شهر نقدية سالبة وأول إخلال بتعهد (التسهيل والنسبة والقيمة والحد) أو «—» إن لم يوجد. المنخفض والمرتفع إزاحاتك أنت (تحت الجدول) وتُحفظ بزر «حفظ» وتقبل التعديل في المسودة فقط، وتُنسخ مع «نسخة معدلة». '
                       '٢) «ما الذي يحرّك النتيجة أكثر»: يحرّك كل افتراض وحده لأعلى ولأسفل بخطوة ثابتة ويرتّب الافتراضات بأكبر أثر على المقياس المختار. '
                       '٣) «شبكة افتراضين»: افتراضان مختلفان من −2 إلى +2 خطوة (25 حساباً) والخلية الأساسية بإطار، والأحمر تحت الصفر في مقاييس النقدية. الترتيب والشبكة يُحسبان عند الضغط على «احسب» وقد يستغرقان ثوانٍ. '
                       'أثر سعر الفائدة تقريبي: الفائدة الإضافية = الإزاحة ÷ 100 ÷ 12 × رصيد التسهيل أول الشهر، ولا يُعاد حساب جدول سداد القرض. '
                       'لو شُغّلت الخطة بنسخة أقدم من المحرك يظهر «التعهدات غير مفحوصة — شغّل الخطة من جديد».',
                       'Budgets, long-range plans and studies built on the last 12 actual months before the "base month". "+ New plan" opens a row: name, kind, base month and horizon; then click the plan in the table and it opens below (the link keeps your place). '
                       'A plan has three statuses: "Draft" can be edited, "Approved" is read-only (the owner approves it after a run that matches the current inputs), and "Locked" is read-only. To change an approved plan press "Revised copy": a new draft with a higher version number and the same inputs is created; approving it locks the old one. '
                       '"Opening balance": the balance-sheet lines at the base month, copied from the official figures ("Official" badge) and editable ("Entered" badge); the assets, liabilities, equity and difference line stays red until the sheet balances. '
                       '"Assumptions": one table per group (sales and margin, expense and income lines with their mode, stock / receivable / supplier days, tax and inflation) with one column per year. Click a cell to type the value and the "Why?" note together (the reason is required); "+ Override" adds a value for one month or one branch. A grey cell = no assumption written, so the default is used, and the "defaults used" list shows under the results. '
                       '"Events": open a branch (mature sales and monthly cost), close a branch, capital spend (depreciated over its life) and a facility draw (kind, rate and repayment; the tenor for a term loan). Each event has a date and a reason. '
                       '"Run" calculates the plan on the server; the same inputs are never calculated twice. Results: problems first (red stops the run), then a tab per year and four monthly tables: income statement (pick the total, the company or a branch), cash flow, short balance sheet and bank ratios; plus a "Break-even" line per year. If the inputs change after a run the line "Inputs changed - run the plan to refresh the results" shows. '
                       'The cash flow, balance sheet and ratios can be locked with the reason shown: either the opening balance is incomplete or unbalanced, or the stock, receivable or supplier days are not available from the base; a missing figure is never estimated. '
                       'Debt / EBITDA uses all the debt on the plan\'s balance sheet (short and long term). A new branch without a ramp length is assumed to take 12 months (listed under the defaults used). An approved plan keeps the run it was approved with: its figures do not change and it has no "Run" button. A draft can be deleted with two clicks ("Confirm delete"), and the base year, base month or horizon cannot change once assumptions, events or opening balances exist. '
                       'Owner drawings: an assumption of a monthly EGP amount at company level (default zero); it lowers cash and equity and changes neither profit nor DSCR nor EBITDA, and is not debt service. '
                       'A branch that started selling inside the 12 base months and traded at least 3 months has its empty months filled with the average of its trading months and is listed as an estimate; a branch that closed inside them stays at zero for the whole plan. '
                       'A branch counts as closed only if its closure is recorded under "Branches" or it has at least two trailing months without sales; a single last month without sales is only a warning and the branch stays in the plan. '
                       'The "Low / Base / High" table has a row "First month without cover (EBITDA <= 0)": the first month in which trailing-12-month EBITDA is zero or negative, so DSCR is "not meaningful" and is not counted as a breach. '
                       '"Stress tests" (under the results once the plan has run; calculated from the run on screen, nothing is stored): '
                       '1) "Low / Base / High": a table of net profit per year, closing cash, lowest cash and lowest DSCR with their months, the first negative-cash month and the first covenant breach (facility, ratio, value and limit) or "-" when none. Low and high are your own shifts (under the table), saved with "Save", editable on a draft only, and copied with "Revised copy". '
                       '2) "What moves the result most": moves each assumption alone up and down by a fixed step and ranks them by the largest effect on the chosen metric. '
                       '3) "Two-assumption grid": two different assumptions from -2 to +2 steps (25 runs), the base cell outlined, red below zero for cash metrics. The ranking and the grid are calculated when you press "Calculate" and can take a few seconds. '
                       'The rate shock is approximate: extra interest = shift / 100 / 12 x the facility balance at the start of the month, and the loan repayment schedule is not recalculated. '
                       'A plan run on an older engine shows "Covenants not checked - run the plan again".')},
            {'key': 'official', 'title': T('القوائم الرسمية', 'Official statements'),
             'body': T('بنود × سنوات لقائمة الدخل والميزانية. اختر «السنة كاملة» أو «النصف الأول»، واكتب الرقم في الخانة فيُحفظ عند الخروج منها. '
                       'البنود الإجمالية (مجمل الربح، صافي الأرباح) أرقام رسمية أيضاً: تُكتب كما في القائمة المعتمدة وتظهر بخط عريض. في الميزانية تظهر شارة «متوازنة / غير متوازنة» لكل سنة. '
                       '«تنزيل القالب» ثم «رفع ملف» لإدخال عدة سنوات دفعة واحدة؛ لو فيه أخطاء تظهر أرقام السطور المرفوضة ولا يُحفظ شيء.',
                       'Lines × years for the income statement and the balance sheet. Pick "Full year" or "First half", then type a number in the cell and it saves when you leave it. '
                       'Total lines (gross profit, net profit) are official figures too: type them as in the approved statement; they show in bold. On the balance sheet each year shows a "Balanced / Not balanced" badge. '
                       '"Download template" then "Upload file" enters several years at once; if there are errors the rejected row numbers show and nothing is saved.')},
            {'key': 'topups', 'title': T('مصروفات خارج سوفتيك', 'Off-SOFTECH expenses'),
             'body': T('مصروفات يسجّلها المحاسب ولا توجد في SOFTECH. اختر السنة والشهر (فارغ = السنة كلها) والبند والمبلغ وقاعدة التوزيع: '
                       'حسب حصة المبيعات، المركز الرئيسي فقط، بالتساوي على الفروع العاملة، أو توزيع ثابت لكل فرع. '
                       'كل تعديل أو حذف يُعيد حساب الأشهر المتأثرة فوراً. البنود الإجمالية لا تُضاف عليها مصروفات. '
                       'مبلغ سطر «توزيع ثابت» لا يُعدَّل وحده: احذف السطر وأضفه بالمبلغ والتوزيع الجديدين.',
                       'Expenses the accountant records that are not in SOFTECH. Pick the year and month (blank = whole year), the line, the amount and the spreading rule: '
                       'by sales share, head office only, equally across live branches, or a fixed amount per branch. '
                       'Every change or delete rebuilds the affected months at once. Total lines take no top-ups. '
                       'The amount of a "fixed split" row is not edited alone: delete the row and add it again with the new amount and split.')},
            {'key': 'recon', 'title': T('المطابقة', 'Reconciliation'),
             'body': T('لكل بند في السنة المختارة: النظام، الرسمي، والفرق (الرسمي − النظام). اكتب تفسير الفرق في الخانة. '
                       'لو تغيّر الفرق بعد كتابة الملاحظة تُظلَّل وتظهر «الملاحظة قديمة» لتراجعها.',
                       'For each line of the chosen year: system, official and the difference (official − system). Type the explanation of the difference in the cell. '
                       'If the difference changed after you wrote the note it is highlighted and shows "Note is out of date" so you review it.')},
            {'key': 'branches', 'title': T('الفروع', 'Branches'),
             'body': T('شهر افتتاح وإغلاق كل فرع، ويحدد عدد الفروع العاملة والتوزيع بالتساوي. التعديل هنا يضع المصدر «يدوي» ويُعيد حساب الأشهر المتأثرة. '
                       'أرقام الكول سنتر تظهر على مستوى الشركة لا كفرع، لأنه طاقم وليس فرعاً.',
                       'The opening and closing month of each branch; it sets the live-branch count and the equal spreads. Editing here sets the source to "Manual" and rebuilds the affected months. '
                       'The call centre\'s figures show at company level, not as a branch, because it is a crew, not a branch.')},
            {'key': 'access', 'title': T('الصلاحيات', 'Access'),
             'body': T('من يملك إذناً مسمّى بفتح الشاشة. اختر الموظف واكتب سبب المنح ثم «منح الوصول»، و«سحب» لإلغائه. يبقى الإذن المسحوب في السجل. للمدير ومن يدير الأذونات فقط.',
                       'Who holds a named grant to open the screen. Pick the employee, type the reason and press "Grant access", and "Revoke" to remove it. A revoked grant stays in the log. Only for the manager and those who manage grants.')},
        ],
        'steps': [
            T('ابدأ من «الفعلي» لترى أرقام السنة، ثم أدخل الرسمي في «القوائم الرسمية»، وفسّر الفروق في «المطابقة».',
              'Start on "Actuals" to see the year, enter the official figures in "Official statements", and explain differences in "Reconciliation".'),
            T('كل خانة تُحفظ عند الخروج منها أو الضغط Enter، ورفض السيرفر يظهر تحت الخانة.',
              'Each cell saves when you leave it or press Enter; a server refusal shows under the cell.'),
        ],
        'tips': [_COLUMN_DRAG_TIP,
            T('تكلفة المبيعات في الفعلي (شهور سوفتيك) هي تكلفة سوفتيك نفسها للمباع ناقص المرتجع، مش المشتريات. شهر مالوش تكلفة سوفتيك بيتعلّم «بلا تكلفة» ومجمل الربح وصافي الربح بتوعه (وإجمالي السنة) فاضيين — مش المبيعات كلها ربح. شغّل gl_sync_branch_cost للشهر وبعدين أعد البناء.',
              "Cost of sales in Actuals (SOFTECH months) is SOFTECH's own cost of goods sold minus returned, not purchases. A month without SOFTECH cost is marked \"No cost\" and its gross and net profit (and the year total) are blank — never all sales as profit. Run gl_sync_branch_cost for it, then rebuild."),
            T('الأرقام المعروضة يحسبها السيرفر؛ الشاشة لا تجمع ولا تحسب شيئاً.', 'The server calculates every figure shown; the screen adds and calculates nothing.'),
            T('الشاشة لا تكتب في SOFTECH أبداً، وكل تعديل يُسجّل في سجل المراجعة.', 'The screen never writes to SOFTECH, and every change is logged in the audit log.'),
            T('الشهر «مبدئي» قد يتغير حتى يكتمل: لا تعتمد عليه كرقم نهائي.', 'A "Provisional" month can still change until it is complete: do not treat it as final.'),
        ],
        'related': [],
        'tour': [
            {'target': 'bi-main-tabs', 'label': T('الفعلي · القوائم الرسمية · المطابقة', 'Actuals · Official · Reconciliation'),
             'text': T('تبويبات الشاشة. تبويب «الصلاحيات» يظهر لمن يدير الأذونات فقط.',
                       'The screen\'s tabs. The "Access" tab shows only for those who manage grants.'),
             'more': T('• «الفعلي»: أرقام الأشهر.\n• «القوائم الرسمية»: ما يدخله المحاسب.\n• «مصروفات خارج سوفتيك»: مصروفات توزَّع على الفروع.\n• «المطابقة»: الفرق وتفسيره.\n• «الفروع»: تواريخ الافتتاح والإغلاق.',
                       '• "Actuals": the monthly figures.\n• "Official statements": what the accountant enters.\n• "Off-SOFTECH expenses": expenses spread across branches.\n• "Reconciliation": the difference and its explanation.\n• "Branches": opening and closing dates.')},
            {'target': 'bi-actuals-filters', 'label': T('السنة · النظام/الرسمي · الفرع', 'Year · System/Official · Branch'),
             'text': T('اختر السنة، وبدّل بين رقم النظام والرقم الرسمي، وضيّق على فرع.',
                       'Pick the year, switch between the system and official figures, and narrow to one branch.')},
            {'target': 'bi-actuals-grid', 'label': T('جدول الأشهر', 'Month grid'),
             'text': T('بنود قائمة الدخل في 12 شهراً. «مبدئي» = لم يكتمل بعد. «بلا تكلفة» = تكلفة سوفتيك لم تُزامن، فالربح فاضي. العريض يحسبه السيرفر.',
                       'Income-statement lines over 12 months. "Provisional" = not complete yet. "No cost" = SOFTECH cost not synced, so profit is blank. Bold = server-calculated.')},
            {'target': 'bi-actuals-nocost', 'label': T('التكلفة لم تُزامن بعد', 'Cost not synced yet'),
             'text': T('أشهر «بلا تكلفة»: مجمل الربح وصافي الربح فاضيين لحد ما تكلفة المبيعات من سوفتيك تتزامن ويتعاد بناء الشهر.',
                       '"No cost" months: gross and net profit stay blank until the SOFTECH cost of sales is synced and the month is rebuilt.'),
             'open_hint': T('يظهر تحت الجدول لما يكون فيه شهر من غير تكلفة.', 'Shown under the grid when a month has no cost.')},
            {'target': 'bi-losses-grid', 'label': T('مجمل الربح بعد خسائر المخزون', 'Gross profit after stock losses'),
             'text': T('ينزل من مجمل الربح للي بقي فعلاً: كوبونات النقاط والمصروفات، فرق الجرد، الهالك، ومرتجع الموردين. السالب خسارة.',
                       'From gross profit to what was really kept: points coupons and expenses, count differences, write-offs and supplier returns. Negative is a loss.'),
             'more': T('• شهر فاضي = حركات المخزون أو التكلفة مش متاحة له، أو الشهر مقفل من الدفاتر وتكلفته شاملة الخسائر بالفعل.\n'
                       '• الإجمالي للأشهر المعروضة بس.\n'
                       '• «منتهي الصلاحية ولسه على الدفاتر» رصيد بحد أدنى، مش مخصوم.\n'
                       '• الجدول ده للعلم: مش بيغيّر «الفعلي» ولا الخطط، ومش داخل في ملف Excel.',
                       '• An empty month has no stock movements or cost available, or it was closed from the books and its cost already includes the losses.\n'
                       '• The total covers the months shown only.\n'
                       '• "Expired and still on the books" is a balance and a minimum; it is not deducted.\n'
                       '• For information: it changes neither the actuals nor the plans, and is not in the Excel file.'),
             'open_hint': T('يظهر تحت الجدول في عرض «النظام».', 'Shown under the grid in the "System" view.')},
            {'target': 'bi-actuals-export', 'label': T('⬇ تصدير Excel', '⬇ Export Excel'),
             'text': T('ينزّل جدول السنة المعروض كملف Excel.', 'Downloads the year shown as an Excel file.')},
            {'target': 'bi-facilities-table', 'label': T('التسهيلات البنكية', 'Bank facilities'),
             'text': T('كل تسهيل في صف: الجهة والنوع والحد والمسحوب والسعر والحالة. اضغط الصف لتفتح لوحته الجانبية.',
                       'One row per facility: lender, type, limit, drawn, rate and status. Click a row to open its side panel.'),
             'open_hint': _DEBT_TAB},
            {'target': 'bi-facility-add', 'label': T('+ تسهيل جديد', '+ New facility'),
             'text': T('يفتح اللوحة الجانبية فارغة لتسجّل شروط تسهيل جديد (الجاري المدين، القرض لأجل…).',
                       'Opens the side panel empty so you can record the terms of a new facility (overdraft, term loan…).'),
             'open_hint': _DEBT_TAB},
            {'target': 'bi-facility-files', 'label': T('⬇ تنزيل القالب · ⬆ رفع ملف', '⬇ Download template · ⬆ Upload file'),
             'text': T('قالب Excel لأرقام البنك الشهرية لعدة تسهيلات. لو الملف فيه أخطاء لا يُحفظ شيء وتظهر السطور المرفوضة تحت الأزرار.',
                       'An Excel template for the bank\'s monthly figures across facilities. If the file has errors nothing is saved and the rejected rows show under the buttons.'),
             'open_hint': _DEBT_TAB},
            {'target': 'bi-cash-grid', 'label': T('النقدية ورأس المال العامل', 'Cash and working capital'),
             'text': T('أرصدة نهاية الشهر ومصدر كل رقم. «مبدئي» مائل = لقطة شهرية لم تُقفل. اكتب رقماً في الخانة ليصير «مدخل».',
                       'Month-end balances and the source of each figure. Italic "Provisional" = a monthly snapshot not closed yet. Type a number in a cell to make it "Entered".'),
             'open_hint': _DEBT_TAB},
            {'target': 'bi-ratios-grid', 'label': T('النسب البنكية', 'Bank ratios'),
             'text': T('DSCR وتغطية الفوائد والدين / EBITDA والاستخدام ودورة النقدية ونسبة التداول. الأحمر = تجاوز لحدّ تعهّد. «—» = رقم ناقص.',
                       'DSCR, interest cover, debt / EBITDA, utilisation, cash cycle and current ratio. Red = a covenant limit is breached. "-" = a missing figure.'),
             'open_hint': _DEBT_TAB},
            {'target': 'bi-plan-run', 'label': T('تشغيل', 'Run'),
             'text': T('يحسب الخطة على السيرفر. نفس المدخلات لا تُحسب مرتين؛ الاعتماد يحتاج تشغيلاً مطابقاً للمدخلات الحالية.',
                       'Calculates the plan on the server. The same inputs are never calculated twice; approval needs a run that matches the current inputs.'),
             'open_hint': _PLANS_TAB},
            {'target': 'bi-plan-opening', 'label': T('الرصيد الافتتاحي', 'Opening balance'),
             'text': T('ميزانية شهر الأساس: رسمي أو مدخل. السطر الأحمر = لم تتوازن بعد.',
                       'The base-month balance sheet: official or entered. A red line = not balanced yet.'),
             'open_hint': _PLANS_TAB},
            {'target': 'bi-plan-assumptions', 'label': T('جدول الافتراضات', 'Assumptions tables'),
             'text': T('اضغط خلية لتكتب القيمة وسببها. الرمادي = قيمة افتراضية. «+ تخصيص» لشهر أو فرع.',
                       'Click a cell to type the value and its reason. Grey = a default. "+ Override" for a month or branch.'),
             'open_hint': _PLANS_TAB},
            {'target': 'bi-plan-years', 'label': T('سنوات النتائج', 'Result years'),
             'text': T('اختر السنة لترى جداولها الشهرية: الدخل والتدفق النقدي والميزانية والنسب.',
                       'Pick a year to see its monthly tables: income, cash flow, balance sheet and ratios.'),
             'open_hint': _PLANS_TAB},
            {'target': 'bi-official-files', 'label': T('⬇ تنزيل القالب · ⬆ رفع ملف', '⬇ Download template · ⬆ Upload file'),
             'text': T('قالب Excel لإدخال عدة سنوات دفعة واحدة. لو الملف فيه أخطاء لا يُحفظ شيء وتظهر السطور المرفوضة.',
                       'An Excel template to enter several years at once. If the file has errors nothing is saved and the rejected rows show.'),
             'open_hint': _OFFICIAL_TAB},
            {'target': 'bi-official-grid', 'label': T('جدول القوائم الرسمية', 'Official statements grid'),
             'text': T('اكتب الرقم الرسمي لكل بند وسنة. يُحفظ عند الخروج من الخانة.', 'Type the official figure for each line and year. It saves when you leave the cell.'),
             'open_hint': _OFFICIAL_TAB},
            {'target': 'bi-official-balance', 'label': T('متوازنة / غير متوازنة', 'Balanced / Not balanced'),
             'text': T('في الميزانية: هل الأصول = الخصوم + الملكية لهذه السنة. يحسبه السيرفر.',
                       'On the balance sheet: whether assets = liabilities + equity for this year. The server works it out.'),
             'open_hint': T('اختر «الميزانية» في تبويب «القوائم الرسمية».', 'Pick "Balance sheet" in the "Official statements" tab.')},
            {'target': 'bi-topups-new', 'label': T('+ إضافة', '+ Add'),
             'text': T('سجّل مصروفاً خارج سوفتيك: السنة، الشهر، البند، المبلغ، وقاعدة التوزيع. يُعاد حساب الأشهر فوراً.',
                       'Record an expense outside SOFTECH: year, month, line, amount and spreading rule. The months are rebuilt at once.'),
             'open_hint': _TOPUPS_TAB},
            {'target': 'bi-topups-rule', 'label': T('قاعدة التوزيع', 'Spreading rule'),
             'text': T('كيف يوزَّع المبلغ على الفروع: حسب المبيعات، المركز فقط، بالتساوي، أو مبلغ ثابت لكل فرع.',
                       'How the amount is spread over the branches: by sales, head office only, equally, or a fixed amount per branch.'),
             'open_hint': _TOPUPS_TAB},
            {'target': 'bi-recon-table', 'label': T('جدول المطابقة', 'Reconciliation table'),
             'text': T('النظام والرسمي والفرق لكل بند. اكتب تفسير الفرق؛ الملاحظة القديمة تُظلَّل.',
                       'System, official and the difference per line. Write the explanation; an old note is highlighted.'),
             'open_hint': _RECON_TAB},
            {'target': 'bi-branches-table', 'label': T('شهر الافتتاح والإغلاق', 'Opening and closing month'),
             'text': T('عدّل الشهر وسيُعاد حساب الأشهر المتأثرة. المصدر يصير «يدوي».',
                       'Edit the month and the affected months are rebuilt. The source becomes "Manual".'),
             'open_hint': _BRANCHES_TAB},
            {'target': 'bi-access-new', 'label': T('منح الوصول', 'Grant access'),
             'text': T('أعطِ موظفاً إذناً باسمه لفتح الشاشة. «سحب» في الجدول يلغيه.',
                       'Give an employee a grant in their name to open the screen. "Revoke" in the table removes it.'),
             'open_hint': _ACCESS_TAB},
        ],
        'updated': '2026-12-18',
        'change_note': T('جديد في «الفعلي»: جدول «مجمل الربح بعد خسائر المخزون» تحت أرقام الأشهر.', 'New in "Actuals": a "Gross profit after stock losses" grid under the monthly figures.'),
    },
]
