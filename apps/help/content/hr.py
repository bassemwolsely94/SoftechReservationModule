from . import T

# grid wave 3 (2026-12-17): movable columns — same wording as purchasing._COLUMN_DRAG_TIP
_COLUMN_DRAG_TIP = T(
    'اسحب عنوان أي عمود في الجدول لمكان تاني (أو Alt+← / Alt+→ من الكيبورد) — الترتيب بيتحفظ ليك انت بس، و«استعادة الترتيب» يرجّعه للأصل. ملفات Excel بتفضل بترتيبها الثابت.',
    'Drag any column header in a table to a new place (or Alt+← / Alt+→ on the keyboard) — the order is saved for you only, and «استعادة الترتيب» puts it back. Excel files keep their fixed order.')

_FORM = T('اضغط «+ طلب إجازة جديد» يظهر النموذج.', 'Press "+ New leave request" to show the form.')
_DECIDE = T('اضغط «اتخاذ قرار» على أي طلب في «بانتظار القرار».', 'Press "Decide" on any request under "Waiting for decision".')
_SHEET = T('اضغط «اعتماد» أو «رفض» على أي كارت تظهر النافذة.', 'Press "Approve" or "Reject" on any card to open the sheet.')
_QA_FORM = T('اضغط زر «+» العائم أسفل الشاشة.', 'Press the floating "+" button at the bottom.')
_QA_OPEN = T('افتح مراجعة «مسودة» من القائمة.', 'Open a "Draft" inspection from the list.')

MODULE = {
    'key': 'hr', 'group': 'hr', 'icon': '👥',
    'brief': T('طلبات الإجازة والأذونات والسلف واعتمادها، والحضور، ومراجعات الجودة.',
               'Leave, permits and advances and their approval, attendance, and quality inspections.'),
    'title': T('الموارد البشرية والموافقات والجودة', 'HR, approvals & quality'),
    'summary': T(
        'طلبات الموظفين (إجازة، إذن مأمورية أو تعديل شيفت، ساعات إضافية، سلفة، مطالبة مصروفات) تمر بمحرك موافقات موحّد: كل نوع طلب له خطوات اعتماد محددة '
        '(دور معيّن أو شخص، وقد تكون مقصورة على فرع الطالب)، والقرار من «صندوق الموافقات». ومعها الحضور والانصراف بالموقع (GPS) ومراجعات الجودة للفروع من الموبايل.',
        'Employee requests (leave, errand or shift-change permit, overtime, salary advance, expense claim) go through one approval engine: each request type has defined approval steps '
        '(a role or a named person, possibly limited to the requester\'s branch), decided from the "Approvals inbox". Plus GPS clock in/out and branch quality inspections on the phone.'),
    'workflows': [{
        'title': T('مراحل طلب الموافقة', 'Approval request stages'),
        'model': 'approvals.ApprovalRequest', 'field': 'status',
        'states': [
            {'key': 'draft', 'label': T('مسودة', 'Draft'), 'desc': T('لم يُقدَّم بعد.', 'Not submitted yet.'), 'next': ['pending', 'cancelled']},
            {'key': 'pending', 'label': T('في الانتظار', 'Pending'), 'desc': T('ينتظر المعتمد في الخطوة الحالية.', 'Waiting for the approver at the current step.'), 'next': ['in_review', 'approved', 'rejected', 'cancelled', 'expired']},
            {'key': 'in_review', 'label': T('قيد المراجعة', 'In review'), 'desc': T('اعتُمدت خطوة وينتقل للخطوة التالية.', 'A step was approved; moving to the next step.'), 'next': ['approved', 'rejected', 'expired']},
            {'key': 'approved', 'label': T('معتمد', 'Approved'), 'desc': T('اعتُمد في كل الخطوات.', 'Approved at every step.')},
            {'key': 'rejected', 'label': T('مرفوض', 'Rejected'), 'desc': T('رُفض في إحدى الخطوات (مع سبب).', 'Rejected at a step (with a reason).')},
            {'key': 'cancelled', 'label': T('ملغي', 'Cancelled'), 'desc': T('ألغاه مقدّمه.', 'Cancelled by the requester.')},
            {'key': 'expired', 'label': T('منتهي الصلاحية', 'Expired'), 'desc': T('تجاوز الوقت المسموح للقرار.', 'Passed the allowed decision time.')},
        ],
    }],
    'journeys': [
        {'key': 'leave_request', 'shell': 'desktop',
         'title': T('طلب إجازة: من التقديم للاعتماد', 'A leave request: from submitting to approval'),
         'summary': T('الموظف يقدّم طلب الإجازة ويختار المعتمدين، والمدير يقرر من «صندوق الموافقات».',
                      'The employee submits a leave request and picks approvers; the manager decides in the "Approvals inbox".'),
         'steps': [
            {'screen': 'hr.requests', 'target': 'hr-requests-tabs', 'perm': 'hr',
             'label': T('🏖️ الإجازات', '🏖️ Leave'),
             'text': T('ابدأ من تبويب الإجازات. نفس الخطوات تنفع للأذونات والإضافي والسلف والمصروفات.',
                       'Start on the Leave tab. The same steps work for permits, overtime, advances and expenses.')},
            {'screen': 'hr.requests', 'target': 'hr-requests-balances', 'perm': 'hr',
             'label': T('متبقٍ من … يوم', '… left of … days'),
             'text': T('بص على رصيدك المتبقي قبل ما تطلب.', 'Check your remaining balance before you ask.'),
             'open_hint': T('الرصيد يظهر لو فيه أرصدة متسجلة ليك.', 'The balance shows when balances are recorded for you.')},
            {'screen': 'hr.requests', 'target': 'hr-requests-new', 'perm': 'hr',
             'label': T('+ طلب إجازة جديد', '+ New leave request'),
             'text': T('افتح نموذج الطلب.', 'Open the request form.')},
            {'screen': 'hr.requests', 'target': 'hr-requests-form', 'perm': 'hr',
             'label': T('نوع الإجازة · من · إلى · عدد الأيام', 'Leave type · from · to · days'),
             'text': T('اختار النوع واكتب التواريخ وعدد الأيام ويوم العودة والسبب.',
                       'Pick the type and write the dates, number of days, return day and reason.'),
             'open_hint': _FORM},
            {'screen': 'hr.requests', 'target': 'hr-requests-approvers', 'perm': 'hr',
             'label': T('المعتمِدون المختارون', 'Chosen approvers'),
             'text': T('علّم معتمد واحد أو أكتر. يكفي اعتماد أي واحد منهم، وموافقة المدير المباشر مطلوبة دائماً.',
                       'Tick one or more approvers. Any one of them is enough; the direct manager\'s approval is always required too.'),
             'open_hint': _FORM},
            {'screen': 'hr.requests', 'target': 'hr-requests-submit', 'perm': 'hr',
             'label': T('تقديم الطلب', 'Submit request'),
             'text': T('ابعت الطلب لمسار الموافقات. حالته تبقى «بانتظار الموافقة».',
                       'Send the request to the approval flow. Its status becomes "Awaiting approval".'),
             'warn': T('راجع التواريخ وعدد الأيام قبل التقديم — المعتمد بيقرر على اللي مكتوب.',
                       'Check the dates and days before submitting — the approver decides on what is written.'),
             'open_hint': _FORM},
            {'screen': 'hr.approvals', 'target': 'hr-approvals-tabs', 'perm': 'approvals',
             'label': T('بانتظار القرار', 'Waiting for decision'),
             'text': T('دلوقتي دور المعتمد: الطلب بيظهر عنده هنا.', 'Now it is the approver\'s turn: the request shows up here.')},
            {'screen': 'hr.approvals', 'target': 'hr-approvals-decide', 'perm': 'approvals',
             'label': T('اتخاذ قرار', 'Decide'),
             'text': T('افتح نافذة القرار للطلب.', 'Open the decision window for the request.'),
             'open_hint': T('لازم يكون فيه طلب مستني قرارك.', 'There must be a request waiting for your decision.')},
            {'screen': 'hr.approvals', 'target': 'hr-approvals-decision', 'perm': 'approvals',
             'label': T('✅ موافقة · ❌ رفض', '✅ Approve · ❌ Reject'),
             'text': T('اختار القرار واكتب ملاحظة، خصوصاً مع الرفض.', 'Choose the decision and write a note, especially when rejecting.'),
             'open_hint': _DECIDE},
            {'screen': 'hr.approvals', 'target': 'hr-approvals-confirm', 'perm': 'approvals',
             'label': T('تأكيد القرار', 'Confirm decision'),
             'text': T('يسجّل القرار. لو فيه خطوة تانية الطلب ينتقل لمعتمدها، ولو آخر خطوة يبقى «معتمد».',
                       'Records the decision. With another step the request moves to its approver; at the last step it becomes "Approved".'),
             'warn': T('القرار نهائي لهذه الخطوة. ولا يمكن اعتماد طلب قدّمته بنفسك.',
                       'The decision is final for this step. You cannot approve a request you submitted yourself.'),
             'open_hint': _DECIDE},
         ]},
        {'key': 'mobile_day', 'shell': 'mobile',
         'title': T('يومك من الموبايل: حضور وموافقات وانصراف', 'Your day on the phone: clock in, approvals, clock out'),
         'summary': T('سجّل حضورك بالموقع، خلّص الموافقات المستنية، وسجّل انصرافك.',
                      'Clock in with your location, clear waiting approvals, and clock out.'),
         'steps': [
            {'screen': 'hr.attendance', 'target': 'hr-attendance-check-in', 'perm': 'hr',
             'label': T('📍 تسجيل الحضور', '📍 Clock in'),
             'text': T('اضغط وانت جوه الفرع. الموقع بيتبعت ويتأكد إنك ضمن 200 متر.',
                       'Tap while inside the branch. Your location is sent and checked within 200 m.'),
             'warn': T('من غير إذن الموقع الحضور يتسجّل «الموقع غير مُتحقق».', 'Without location permission it is recorded as "location unverified".'),
             'open_hint': T('يظهر لو لسه ما سجّلتش حضور النهارده.', 'Shown if you have not clocked in today.')},
            {'screen': 'hr.mobile_approvals', 'target': 'hr-mobile-approvals-tabs', 'perm': 'approvals',
             'label': T('تشغيلية · HR', 'Operational · HR'),
             'text': T('بدّل بين الموافقات التشغيلية وطلبات الموارد البشرية.', 'Switch between operational approvals and HR requests.')},
            {'screen': 'hr.mobile_approvals', 'target': 'hr-mobile-approvals-card', 'perm': 'approvals',
             'label': T('كارت الطلب', 'Request card'),
             'text': T('اقرا النوع والتفاصيل والخطوة ومين طلب. «متأخر» بالأحمر يتقرر الأول.',
                       'Read the type, details, step and requester. Red "Late" ones go first.'),
             'open_hint': T('يظهر لو فيه طلبات بانتظارك.', 'Shown when requests are waiting for you.')},
            {'screen': 'hr.mobile_approvals', 'target': 'hr-mobile-approvals-approve', 'perm': 'approvals',
             'label': T('اعتماد', 'Approve'),
             'text': T('يفتح نافذة التأكيد للموافقة.', 'Opens the confirmation sheet to approve.'),
             'warn': T('اعتماد «تغيير سعر/خصم» بيتنفّذ في SOFTECH باسمك ويوصل كل الفروع.',
                       'Approving a "price/discount change" is executed in SOFTECH under your name and reaches every branch.'),
             'open_hint': T('يظهر على كل كارت طلب.', 'Shown on every request card.')},
            {'screen': 'hr.mobile_approvals', 'target': 'hr-mobile-approvals-confirm', 'perm': 'approvals',
             'label': T('تأكيد', 'Confirm'),
             'text': T('ينفّذ القرار والكارت يختفي من القائمة.', 'Carries out the decision and the card leaves the list.'),
             'warn': T('مافيش تراجع بعد التأكيد.', 'There is no undo after confirming.'),
             'open_hint': _SHEET},
            {'screen': 'hr.attendance', 'target': 'hr-attendance-check-out', 'perm': 'hr',
             'label': T('🚪 تسجيل الانصراف', '🚪 Clock out'),
             'text': T('آخر اليوم سجّل انصرافك من جوه الفرع.', 'At the end of the day clock out from inside the branch.'),
             'open_hint': T('يظهر بعد تسجيل الحضور.', 'Shown after you clock in.')},
         ]},
        {'key': 'qa_inspection', 'shell': 'mobile',
         'roles': ['admin', 'quality_manager', 'supervisor', 'pharmacist'],
         'title': T('جولة جودة في الفرع', 'A branch quality walk-through'),
         'summary': T('ابدأ مراجعة بقالب، قيّم كل بند، واحفظ أو ابعت عشان الدرجة تتحسب.',
                      'Start an inspection from a template, grade every item, then save or submit to compute the score.'),
         'steps': [
            {'screen': 'hr.qa', 'target': 'hr-qa-new', 'perm': 'hr',
             'label': T('+', '+'),
             'text': T('الزر العائم يبدأ «مراجعة جديدة».', 'The floating button starts a "New inspection".')},
            {'screen': 'hr.qa', 'target': 'hr-qa-new-form', 'perm': 'hr',
             'label': T('القالب · الفرع', 'Template · branch'),
             'text': T('اختار القالب والفرع اللي بتراجعه.', 'Choose the template and the branch you are inspecting.'),
             'open_hint': _QA_FORM},
            {'screen': 'hr.qa', 'target': 'hr-qa-start', 'perm': 'hr',
             'label': T('ابدأ المراجعة', 'Start inspection'),
             'text': T('ينشئ المراجعة ويفتح قائمة البنود على طول.', 'Creates the inspection and opens the checklist straight away.'),
             'open_hint': _QA_FORM},
            {'screen': 'hr.qa', 'target': 'hr-qa-result', 'perm': 'hr',
             'label': T('مطابق · مخالفة · لا ينطبق', 'Compliant · violation · N/A'),
             'text': T('قيّم كل بند. مع «مخالفة» اكتب ملاحظة توضح المشكلة.', 'Grade every item. With "Violation" write a note explaining the problem.'),
             'open_hint': _QA_OPEN},
            {'screen': 'hr.qa', 'target': 'hr-qa-submit', 'perm': 'hr',
             'label': T('✅ إرسال', '✅ Submit'),
             'text': T('يحسب الدرجة = المطابق ÷ (المطابق + المخالفة). «لا ينطبق» مش محسوب.',
                       'Computes the score = compliant ÷ (compliant + violations). "N/A" does not count.'),
             'warn': T('بعد الإرسال المراجعة تتقفل ومش ممكن تتعدّل.', 'After submitting the inspection is locked and cannot be edited.'),
             'open_hint': _QA_OPEN},
         ]},
    ],

    'flows': [
        {
            'key': 'request',
            'title': T('طلب إجازة أو إذن', 'A leave or permission request'),
            'summary': T('إزاي تقدّم طلب وتتابع حالته لحد القرار.',
                         'How to submit a request and follow it until a decision.'),
            'steps': [
                {'target': 'nav-hr', 'nav': '/hr',
                 'text': T('«الإجازات والطلبات» من القائمة.',
                           '"Leave & requests" from the menu.'),
                 'more': T('دي الشاشة اللي كل موظف بيقدّم منها طلباته، أياً كان دوره.\n'
                           '• من هنا بتطلب إجازة أو إذن أو إضافي أو سلفة أو مصروفات.\n'
                           '• كل طلب تقدّمه بيروح لوحده لمسار الموافقات، والمعتمد بيشوفه في «صندوق الموافقات».',
                           'This is the screen every employee submits requests from, whatever their role.\n'
                           '• From here you request leave, a permit, overtime, an advance or expenses.\n'
                           '• Every request you submit goes to the approval flow by itself, and the approver sees it in the "Approvals inbox".')},
                {'target': 'hr-requests-tabs', 'route': '/hr',
                 'text': T('اختار نوع الطلب: إجازة، إذن، إضافي، سلفة، مصروف.',
                           'Choose the request type: leave, permission, overtime, advance, expense.'),
                 'more': T('كل تبويب له نموذج وجدول خاص بيه:\n'
                           '• «الإجازات» و«الأذونات» (مأمورية أو تعديل شيفت) و«الإضافي».\n'
                           '• «السلف» على الراتب و«المصروفات» (مواصلات، وجبات، مأمورية…).\n'
                           'اختار التبويب الصح الأول، عشان كل نوع له حقوله وخطوات اعتماده.',
                           'Each tab has its own form and table:\n'
                           '• "Leave", "Permits" (errand or shift change) and "Overtime".\n'
                           '• Salary "Advances" and "Expenses" (transport, meals, errand…).\n'
                           'Pick the right tab first, because each type has its own fields and approval steps.')},
                {'target': 'hr-requests-balances', 'route': '/hr',
                 'text': T('رصيد إجازاتك المتبقي.',
                           'Your remaining leave balance.'),
                 'more': T('بطاقة لكل نوع إجازة: الأيام المتبقية من إجمالي المستحق في السنة.\n'
                           'بصّ عليها قبل ما تطلب، عشان تعرف عندك كام يوم.\n'
                           'البطاقات بتظهر بس لو ليك أرصدة مسجّلة.',
                           'A card per leave type: the days left out of the yearly entitlement.\n'
                           'Check it before you request, so you know how many days you have.\n'
                           'The cards only show if balances are recorded for you.')},
                {'target': 'hr-requests-new', 'route': '/hr',
                 'text': T('اضغط «+ طلب إجازة جديد» يفتح النموذج.',
                           'Click "+ New leave request" to open the form.'),
                 'more': T('الزرار بيفتح نموذج الطلب تحت الأرصدة مباشرة، ولو ضغطته تاني بيقفله.\n'
                           'فتح النموذج مش بيسجّل أي حاجة — الطلب مش بيتحفظ غير بـ«تقديم الطلب».',
                           'The button opens the request form right under the balances; pressing it again closes it.\n'
                           'Opening the form saves nothing — the request is only saved with "Submit request".')},
                {'target': 'hr-requests-form', 'route': '/hr',
                 'text': T('النوع والتواريخ والسبب.',
                           'Type, dates and reason.'),
                 'more': T('اختار نوع الإجازة والسبب، ومن تاريخ لتاريخ وعدد الأيام ويوم العودة (اسم اليوم بيظهر تحت التاريخ).\n'
                           '• «الطلب باسم»: نفسك، أو زميل، أو موظف بدون حساب.\n'
                           '• «كود الموارد البشرية» إجباري.\n'
                           '• «المعتمِدون المختارون»: يكفي اعتماد واحد منهم، وموافقة المدير المباشر مطلوبة دايماً.',
                           'Choose the leave type and reason, from–to dates, number of days and return date (the weekday shows under the date).\n'
                           '• "Request for": yourself, a colleague, or an employee without an account.\n'
                           '• "HR code" is required.\n'
                           '• "Chosen approvers": one of them approving is enough, and the direct manager\'s approval is always required.')},
                {'target': 'hr-requests-submit', 'route': '/hr',
                 'text': T('«تقديم الطلب» يبعته لمسار الموافقات. (في الجولة مش هنقدّم.)',
                           '"Submit request" sends it to the approval flow. (In this tour we will not submit.)'),
                 'more': T('بيحفظ الطلب ويبعته للمعتمد في أول خطوة، والنموذج بيتقفل والطلب يظهر في الجدول «بانتظار الموافقة».\n'
                           'لو فيه حقل ناقص أو غلط، رسالة الخطأ بتظهر فوق الزرار والطلب مش بيتسجّل.',
                           'It saves the request and sends it to the first-step approver; the form closes and the request shows in the table as "Awaiting approval".\n'
                           'If a field is missing or wrong, the error shows above the button and nothing is saved.')},
                {'target': 'hr-requests-table', 'route': '/hr',
                 'text': T('طلباتك وحالتها — الحالة بتتغير مع كل قرار وبيوصلك إشعار.',
                           'Your requests and their status — it changes with each decision and you are notified.'),
                 'more': T('هنا بتتابع كل طلب لحد القرار النهائي.\n'
                           '• لما يتعتمد أو يترفض بيوصلك إشعار والحالة تتغير هنا.\n'
                           '• 🖨️ بتطبع الطلب، و«إلغاء» متاح بس طول ما الطلب مسودة أو بانتظار الموافقة.',
                           'Here you follow each request until the final decision.\n'
                           '• When it is approved or rejected you get a notification and the status changes here.\n'
                           '• 🖨️ prints the request; "Cancel" is only available while it is a draft or awaiting approval.')},
            ],
        },
        {
            'key': 'approvals',
            'title': T('الموافقة على طلبات الفريق', 'Approving the team\'s requests'),
            'summary': T('فين تلاقي الطلبات اللي مستنية قرارك، وإزاي تقرر.',
                         'Where to find requests waiting for your decision, and how to decide.'),
            'roles': ['admin', 'supervisor', 'pharmacist', 'quality_manager', 'purchasing'],
            'steps': [
                {'target': 'nav-approvals', 'nav': '/approvals',
                 'text': T('«صندوق الموافقات» من القائمة.',
                           '"Approvals inbox" from the menu.'),
                 'more': T('صندوق واحد لكل الطلبات اللي مستنية قرارك: طلبات الموظفين، وعزل الدفعات، وغيرها.\n'
                           'بيظهر في القائمة للأدوار اللي بتعتمد حاجة، ولما طلب يوصل لخطوتك بيجيلك إشعار.',
                           'One inbox for every request waiting for your decision: employee requests, batch quarantine and more.\n'
                           'It shows in the menu for roles that approve something, and you are notified when a request reaches your step.')},
                {'target': 'hr-approvals-tabs', 'route': '/approvals',
                 'text': T('«بانتظار القرار» للجديد، و«السجل» للطلبات المقفولة.',
                           '"Awaiting decision" for new ones, "History" for closed requests.'),
                 'more': T('• «بانتظار القرار»: الطلبات اللي الخطوة الحالية فيها عندك، ومنها بتقرر.\n'
                           '• «السجل»: الطلبات اللي اتقفلت (معتمد، مرفوض، ملغى، منتهي الصلاحية) — للعرض بس.',
                           '• "Awaiting decision": requests whose current step is yours; you decide from here.\n'
                           '• "History": closed requests (approved, rejected, cancelled, expired) — view only.')},
                {'target': 'hr-approvals-table', 'route': '/approvals',
                 'text': T('الطلبات اللي عليها الدور عندك في مسار الموافقة.',
                           'The requests whose current approval step is yours.'),
                 'more': T('لكل طلب: العنوان، النوع (مسار الموافقة)، مقدّم الطلب، الحالة والتاريخ.\n'
                           'لو الصندوق فاضي هتلاقي «لا توجد طلبات بانتظار القرار».',
                           'For each request: title, type (approval flow), requester, status and date.\n'
                           'If the inbox is empty you see "No requests awaiting decision".')},
                {'target': 'hr-approvals-decide', 'route': '/approvals',
                 'text': T('«اتخاذ قرار»: موافقة أو رفض مع ملاحظة — بيتسجّل وبيوصل لمقدّم الطلب.',
                           '"Decide": approve or reject with a note — it is recorded and reaches the requester.'),
                 'more': T('بيفتح نافذة: اختار «✅ موافقة» أو «❌ رفض»، واكتب ملاحظة (اختيارية بس مهمة مع الرفض)، وبعدين «تأكيد القرار».\n'
                           '• لو فيه خطوة تالية الطلب بيروح لمعتمدها، ولو دي الأخيرة مقدّم الطلب بيوصله إشعار بالنتيجة.\n'
                           '• السيرفر بيتأكد إنك المعتمد الصح للخطوة دي.',
                           'It opens a window: choose "✅ Approve" or "❌ Reject", add a note (optional, but important when rejecting), then "Confirm decision".\n'
                           '• If there is a next step the request moves to its approver; if this was the last, the requester is notified of the result.\n'
                           '• The server checks you are the right approver for this step.')},
            ],
        },
        {
            'key': 'mobile_approvals',
            'title': T('الموافقات من الموبايل', 'Approvals on mobile'),
            'summary': T('قرّر الطلبات من الموبايل.',
                         'Decide requests on mobile.'),
            'roles': ['admin', 'supervisor', 'purchasing'],
            'mobile': True,
            'steps': [
                {'target': 'mshell-tabs',
                 'text': T('الشاشات في الشريط اللي تحت. اللي مش ظاهر تلاقيه في «المزيد».',
                           'Screens are in the bottom bar. Anything not shown is under "More".'),
                 'more': T('على الموبايل التنقل كله من الشريط اللي تحت.\n'
                           '«الموافقات» بتظهر للمدير والمشرف والمشتريات، ولو مش في الشريط هتلاقيها في «المزيد».',
                           'On the phone all navigation is from the bottom bar.\n'
                           '"Approvals" shows for admins, supervisors and purchasing; if it is not in the bar, find it under "More".')},
                {'target': 'hr-mobile-approvals-tabs', 'route': '/m/approvals',
                 'text': T('«تشغيلية» أو «HR».',
                           '"Operational" or "HR".'),
                 'more': T('• «تشغيلية»: الموافقات التشغيلية + طلبات تغيير السعر/الخصم.\n'
                           '• «HR»: إجازات، أذونات، إضافي، سلف، مصروفات.\n'
                           'بدّل بينهم عشان تخلّص كل نوع لوحده.',
                           '• "Operational": operational approvals + price/discount change requests.\n'
                           '• "HR": leave, permits, overtime, advances, expenses.\n'
                           'Switch between them to clear each kind on its own.')},
                {'target': 'hr-mobile-approvals-list', 'route': '/m/approvals',
                 'text': T('الطلبات من الأحدث.',
                           'The requests, newest first.'),
                 'more': T('كل كارت فيه عنوان الطلب وتفاصيله، والخطوة الحالية، ومقدّم الطلب وإمتى اتقدّم.\n'
                           'في طلبات تغيير السعر هتلاقي القيمة القديمة ← الجديدة والسبب.',
                           'Each card shows the request title and details, the current step, the requester and when it was submitted.\n'
                           'For price changes you see the old → new value and the reason.')},
                {'target': 'hr-mobile-approvals-tag', 'route': '/m/approvals',
                 'text': T('نوع الطلب، و«متأخر» لو عدّى موعده.',
                           'The request type, and "Overdue" when late.'),
                 'more': T('الشارة بتقول نوع الطلب (مسار الموافقة أو «تغيير سعر/خصم»).\n'
                           'كلمة «متأخر» بالأحمر معناها إن الطلب عدّى المهلة المحددة للقرار — ابدأ بيه.',
                           'The badge shows the request type (approval flow, or "Price/discount change").\n'
                           'A red "Overdue" means the request passed its decision deadline — start with it.')},
                {'target': 'hr-mobile-approvals-decide', 'route': '/m/approvals',
                 'text': T('«اعتماد» أو «رفض» مع ملاحظة — حسب صلاحيتك وبيتسجّل.',
                           '"Approve" or "Reject" with a note — per your permission; it is recorded.'),
                 'more': T('الضغط بيفتح نافذة تأكيد من تحت فيها ملاحظة (سبب الرفض مستحسن)، والقرار مش بيتنفذ غير بـ«تأكيد».\n'
                           'بعدها الطلب بيختفي من القائمة، ولو السيرفر رفض (مش صلاحيتك مثلاً) الرسالة بتظهر في النافذة.',
                           'Tapping opens a confirmation sheet with a note (a rejection reason is recommended); nothing happens until "Confirm".\n'
                           'Then the request leaves the list; if the server refuses (not your permission, for example) the message shows in the sheet.')},
            ],
        },
    ],
}

SCREENS = [
    {
        'key': 'hr.requests',
        'routes': ['/hr'],
        'title': T('الموارد البشرية', 'Human resources'),
        'summary': T('تقديم ومتابعة طلبات الموظفين وطباعتها. كل طلب يُقدَّم يذهب تلقائياً لمسار الموافقات.', 'Submit, follow and print employee requests. Every submitted request goes to the approval flow automatically.'),
        'audience': T('كل الموظفين (طلباتهم)، والمديرون (طلبات فرقهم).', 'Every employee (their own requests), and managers (their teams\').'),
        'tabs': [
            {'key': 'leave', 'title': T('🏖️ الإجازات', '🏖️ Leave'), 'body': T('طلب إجازة: النوع، السبب، من-إلى وعدد الأيام وتاريخ العودة. يظهر رصيدك المتبقي لكل نوع.', 'A leave request: type, reason, from–to, number of days and return date. Your remaining balance per type is shown.')},
            {'key': 'permits', 'title': T('📝 الأذونات', '📝 Permits'), 'body': T('إذن مأمورية أو إذن تعديل شيفت: التاريخ، من الساعة حتى الساعة، والجهة.', 'An errand or shift-change permit: date, from–to time, and the destination.')},
            {'key': 'overtime', 'title': T('⏱️ الإضافي', '⏱️ Overtime'), 'body': T('طلب ساعات إضافية: التاريخ وعدد الساعات والسبب.', 'An overtime request: date, hours and reason.')},
            {'key': 'advances', 'title': T('💵 السلف', '💵 Advances'), 'body': T('طلب سلفة على الراتب: المبلغ وتاريخ السداد والسبب.', 'A salary advance: amount, repayment date and reason.')},
            {'key': 'expenses', 'title': T('🧾 المصروفات', '🧾 Expenses'), 'body': T('مطالبة مصروفات (مواصلات، وجبات، إقامة، قرطاسية، معدات، مأمورية…) ولو مأمورية: الوجهة والغرض والمغادرة والعودة والمسافة والبدل.', 'An expense claim (transport, meals, lodging, stationery, equipment, errand…) and for an errand: destination, purpose, departure, return, distance and allowance.')},
        ],
        'tips': [_COLUMN_DRAG_TIP, T('الطلب «المسودة» لا يصل لأحد — قدّمه.', 'A "draft" request reaches nobody — submit it.'),
                 T('زرار الطلب الجديد بيظهر بس لو عندك صلاحية «إنشاء» في الموارد البشرية؛ اللي عنده «عرض» بس يشوف طلباته من غير ما يقدّم.',
                   'The new-request button shows only if you hold «create» on HR; with «view» only you see your requests but cannot file one.'),
                 T('لا يمكنك اختيار نفسك (ولا صاحب الطلب) ضمن الموافقين على الطلب.',
                   'You cannot pick yourself (or the employee the request is about) as one of its approvers.')],
        'related': ['hr.approvals', 'hr.attendance'],
        'tour': [
            {'target': 'hr-requests-tabs', 'label': T('تبويبات أنواع الطلبات', 'Request-type tabs'),
             'text': T('خمس أنواع: الإجازات، الأذونات، الإضافي، السلف، المصروفات. كل تبويب له نموذج وجدول.',
                       'Five types: leave, permits, overtime, advances, expenses. Each tab has its own form and table.'),
             'when': T('اختار نوع طلبك الأول. الخطوات الجاية واحدة في كل التبويبات.', 'Pick your request type first. The next steps are the same on every tab.'),
             'more': T('كل تبويب له نموذج وجدول طلبات خاص بيه.\n'
                       '• «الأذونات»: إذن مأمورية (لازم الجهة) أو إذن تعديل شيفت، بالتاريخ ومن الساعة لحد الساعة.\n'
                       '• «المصروفات»: لو الفئة «مأمورية» بتظهر حقول الوجهة والمغادرة والعودة والمسافة والبدل.',
                       'Each tab has its own form and request table.\n'
                       '• "Permits": an errand permit (destination required) or a shift-change permit, with date and from–to time.\n'
                       '• "Expenses": if the category is "Errand", fields for destination, departure, return, distance and allowance appear.'),
         },
            {'target': 'hr-requests-balances', 'label': T('متبقٍ من … يوم', '… left of … days'),
             'text': T('رصيدك المتبقي من كل نوع إجازة لهذه السنة.', 'Your remaining balance of each leave type for this year.'),
             'when': T('بص عليه قبل ما تطلب عدد أيام.', 'Check it before asking for a number of days.'),
             'open_hint': T('في تبويب «الإجازات»، ويظهر لو فيه أرصدة متسجلة ليك.', 'On the "Leave" tab, when balances are recorded for you.'),
             'more': T('بطاقة لكل نوع إجازة فيها الأيام المتبقية من المستحق في السنة.\n'
                       'راجعها قبل ما تطلب إجازة عشان تعرف رصيدك. البطاقات بتظهر بس لو ليك أرصدة مسجّلة.',
                       'A card per leave type with the days left out of the yearly entitlement.\n'
                       'Check it before requesting leave so you know your balance. The cards only show if balances are recorded for you.'),
         },
            {'target': 'hr-requests-new', 'label': T('+ طلب إجازة جديد', '+ New leave request'),
             'text': T('يفتح نموذج الطلب، ونفس الزر يقفله لو ضغطته تاني.', 'Opens the request form; pressing it again closes it.'),
             'when': T('في كل تبويب زر مشابه: «+ طلب إضافي جديد» وهكذا.', 'Every tab has a similar button: "+ New overtime request" and so on.'),
             'more': T('بيفتح نموذج الطلب تحت الأرصدة، والضغط تاني بيقفله.\n'
                       'في التبويبات التانية هتلاقي زرار مشابه: «+ إذن جديد»، «+ طلب إضافي جديد»، «+ طلب سلفة جديدة»، «+ مطالبة جديدة».',
                       'It opens the request form under the balances; pressing again closes it.\n'
                       'Other tabs have a similar button: "+ New permit", "+ New overtime request", "+ New advance request", "+ New claim".'),
         },
            {'target': 'hr-requests-form', 'label': T('نوع الإجازة · من · إلى · عدد الأيام', 'Leave type · from · to · days'),
             'text': T('اختار النوع واكتب السبب والتواريخ وعدد الأيام ويوم العودة للعمل.',
                       'Pick the type and write the reason, dates, number of days and return-to-work day.'),
             'when': T('عدد الأيام بيقبل نص يوم (0.5).', 'Days accept a half day (0.5).'),
             'open_hint': _FORM,
             'more': T('املا نوع الإجازة والسبب والتواريخ وعدد الأيام ويوم العودة.\n'
                       '• «الطلب باسم»: نفسك أو زميل أو موظف بدون حساب (وقتها اكتب اسمه).\n'
                       '• «كود الموارد البشرية» إجباري.\n'
                       '• اختار «المعتمِدون»: يكفي اعتماد واحد منهم، وموافقة المدير المباشر مطلوبة دايماً.',
                       'Fill the leave type, reason, dates, number of days and return date.\n'
                       '• "Request for": yourself, a colleague or an employee without an account (then type their name).\n'
                       '• "HR code" is required.\n'
                       '• Choose "Approvers": one of them approving is enough; the direct manager\'s approval is always required.'),
         },
            {'target': 'hr-requests-subject', 'label': T('الطلب باسم', 'Request on behalf of'),
             'text': T('«نفسي»، أو موظف تاني، أو «موظف بدون حساب» تكتب اسمه يدوي. كود الموارد البشرية مطلوب.',
                       '"Myself", another employee, or "employee without an account" with a typed name. The HR code is required.'),
             'when': T('المدير بيقدّم بالنيابة عن موظف ماعندوش حساب على النظام.', 'A manager submits for an employee who has no system account.'),
             'open_hint': _FORM},
            {'target': 'hr-requests-approvers', 'label': T('المعتمِدون المختارون', 'Chosen approvers'),
             'text': T('ابحث وعلّم المعتمدين. يكفي اعتماد أي واحد منهم، وموافقة المدير المباشر مطلوبة دائماً.',
                       'Search and tick the approvers. Any one of them is enough; the direct manager\'s approval is always required too.'),
             'warn': T('مش ممكن تختار نفسك ولا صاحب الطلب معتمد.', 'You cannot pick yourself or the request\'s employee as an approver.'),
             'open_hint': _FORM},
            {'target': 'hr-requests-submit', 'label': T('تقديم الطلب', 'Submit request'),
             'text': T('يبعت الطلب لمسار الموافقات وحالته تبقى «بانتظار الموافقة».',
                       'Sends the request to the approval flow; its status becomes "Awaiting approval".'),
             'when': T('المعتمد بيوصله في «صندوق الموافقات» أو على الموبايل.', 'The approver gets it in the "Approvals inbox" or on the phone.'),
             'warn': T('راجع التواريخ وعدد الأيام — المعتمد بيقرر على اللي مكتوب.', 'Check dates and days — the approver decides on what is written.'),
             'open_hint': _FORM,
             'more': T('بيحفظ الطلب ويبعته للمعتمد في أول خطوة، والنموذج بيتقفل والطلب يظهر في الجدول «بانتظار الموافقة».\n'
                       'لو فيه حقل ناقص رسالة الخطأ بتظهر فوق الزرار والطلب مش بيتسجّل. «إلغاء» جنبه بيقفل النموذج من غير حفظ.',
                       'It saves the request and sends it to the first-step approver; the form closes and the request shows in the table as "Awaiting approval".\n'
                       'If a field is missing, the error shows above the button and nothing is saved. "Cancel" next to it closes the form without saving.'),
         },
            {'target': 'hr-requests-table', 'label': T('جدول الطلبات', 'Requests table'),
             'text': T('طلباتك: الموظف، الكود، النوع، التواريخ، الأيام والحالة (بانتظار الموافقة، موافق عليه، مرفوض…).',
                       'Your requests: employee, code, type, dates, days and status (awaiting approval, approved, rejected…).'),
             'when': T('تابع الحالة هنا بعد التقديم.', 'Follow the status here after submitting.'),
             'more': T('كل طلب بحالته: بانتظار الموافقة، موافق عليه، مرفوض، مدفوع/تمت التسوية، ملغى.\n'
                       '• 🖨️ بتطبع الطلب ورقياً.\n'
                       '• «إلغاء» بيظهر بس طول ما الطلب مسودة أو بانتظار الموافقة — بعد القرار مش هينفع.',
                       'Each request with its status: awaiting approval, approved, rejected, paid/settled, cancelled.\n'
                       '• 🖨️ prints the request on paper.\n'
                       '• "Cancel" only shows while the request is a draft or awaiting approval — not after a decision.'),
         },
            {'target': 'hr-requests-print', 'label': T('🖨️', '🖨️'),
             'text': T('يطبع الطلب على النموذج الورقي المعتمد.', 'Prints the request on the approved paper form.'),
             'when': T('لما الشئون محتاجة نسخة موقّعة.', 'When HR needs a signed copy.'),
             'open_hint': T('يظهر في آخر كل صف في الجدول.', 'Shown at the end of every table row.')},
            {'target': 'hr-requests-cancel', 'label': T('إلغاء', 'Cancel'),
             'text': T('يسحب الطلب طالما لسه «مسودة» أو «بانتظار الموافقة».', 'Withdraws the request while it is still "Draft" or "Awaiting approval".'),
             'warn': T('الإلغاء فوري ومن غير تأكيد — الطلب مش هيرجع؛ هتقدّم طلب جديد.',
                       'Cancelling is instant with no confirmation — the request will not come back; you submit a new one.'),
             'open_hint': T('يظهر بس على الطلبات اللي لسه ما اتقررتش.', 'Shown only on requests not decided yet.')},
        ],
        'updated': '2026-12-17',
    
        'change_note': T('الأعمدة بقت تتحرك: اسحب عنوان العمود لمكان تاني (أو Alt+←/→) والترتيب بيتحفظ ليك؛ «استعادة الترتيب» يرجّعه للأصل.', 'Columns can now be moved: drag a header to a new place (or Alt+←/→); the order is saved for you, and «استعادة الترتيب» restores it.'),
    },
    {
        'key': 'hr.approvals',
        'routes': ['/approvals'],
        'title': T('صندوق الموافقات', 'Approvals inbox'),
        'summary': T('كل الطلبات التي تنتظر قرارك من كل مسارات الموافقة (طلبات الموظفين، عزل الدفعات، وغيرها)، وسجل القرارات.', 'Every request waiting for your decision across all approval flows (employee requests, batch quarantine and more), and the decision history.'),
        'audience': T('المعتمدون: المدير، المشرف، الصيادلة المسؤولون، الجودة، المشتريات.', 'Approvers: admins, supervisors, responsible pharmacists, quality, purchasing.'),
        'tabs': [
            {'key': 'pending', 'title': T('بانتظار القرار', 'Waiting for decision'), 'body': T('افتح الطلب ← «اتخاذ قرار» ← موافقة أو رفض مع ملاحظة. أو علّم أكثر من طلب وقرّر لهم مرة واحدة من شريط «موافقة على المحدد».', 'Open the request → "Decide" → approve or reject with a note. Or tick several requests and decide them at once from the "Approve selected" bar.')},
            {'key': 'history', 'title': T('السجل', 'History'), 'body': T('القرارات السابقة.', 'Past decisions.')},
        ],
        'tips': [_COLUMN_DRAG_TIP, T('علّم الطلبات بالمربع أو مسافة، وShift+نقر (أو Shift+↑/↓) يعلّم مدى كامل؛ المربع في العنوان يعلّم الكل أو يلغي التحديد. الشريط تحت الجدول فيه الملاحظة وأزرار القرار، والطلب اللي اتقرر بيفضل مكانه باهت ومعاه النتيجة.', 'Tick requests with the box or Space; Shift+click (or Shift+↑/↓) ticks a whole range; the header box ticks all or clears. The bar under the table holds the note and the decision buttons, and a decided request stays in place, faded, with its result.'),
                 T('السيرفر يتحقق أنك المعتمد المختص بهذه الخطوة؛ ظهور الطلب لا يعني دائماً أنك صاحب القرار.', 'The server checks that you are the right approver for this step; seeing a request does not always mean the decision is yours.'),
                 T('لا يمكن اعتماد طلب قدّمته بنفسك (فصل المهام)، مهما كان دورك.', 'You cannot approve a request you submitted yourself (separation of duties), whatever your role.'),
                 T('الكيبورد في الجدول: ↑↓ تنقّل، مسافة تعلّم الطلب، Ctrl+A تعلّم الكل، Enter يفتح نافذة القرار وEnter تاني يؤكد «موافقة»، وEsc يقفلها.', 'Keyboard in the table: ↑↓ move, Space ticks a request, Ctrl+A ticks all, Enter opens the decision window and Enter again confirms "Approve", Esc closes it.'),
                 T('القرار الجماعي بيبعت كل طلب لوحده، فالسيرفر بيتحقق من كل واحد. الطلب اللي اترفض قراره بيفضل معلّم ومعاه السبب.', 'A bulk decision sends each request on its own, so the server checks every one. A request whose decision was refused stays ticked with the reason.')],
        'related': ['hr.mobile_approvals', 'pricing.approvals'],
        'tour': [
            {'target': 'hr-approvals-header', 'label': T('صندوق الموافقات', 'Approvals inbox'),
             'text': T('مكان واحد لكل الطلبات اللي مستنية قرارك: طلبات الموظفين وعزل الدفعات وغيرها.',
                       'One place for every request waiting for your decision: employee requests, batch quarantine and more.'),
             'when': T('افتحه أول اليوم وآخره عشان محدش يستنى.', 'Open it at the start and end of the day so nobody waits.'),
             'more': T('صندوق واحد لكل مسارات الموافقة: طلبات الموظفين، عزل الدفعات، وغيرها.\n'
                       'لما طلب يوصل لخطوتك بيجيلك إشعار، وتقرر من هنا أو من الموبايل.',
                       'One inbox for every approval flow: employee requests, batch quarantine and more.\n'
                       'When a request reaches your step you are notified, and you decide here or on the phone.'),
         },
            {'target': 'hr-approvals-tabs', 'label': T('بانتظار القرار · السجل', 'Waiting for decision · History'),
             'text': T('«بانتظار القرار» الطلبات اللي عليك دلوقتي، و«السجل» الطلبات المقفولة.',
                       '"Waiting for decision" is what is on you now; "History" shows closed requests.'),
             'when': T('ارجع للسجل لو حد سأل عن قرار قديم.', 'Go to History when someone asks about an old decision.'),
             'more': T('• «بانتظار القرار»: الطلبات اللي الخطوة الحالية فيها عندك (حتى لو متعددة الخطوات).\n'
                       '• «السجل»: الطلبات المقفولة — معتمد، مرفوض، ملغى، منتهي الصلاحية — للعرض بس.',
                       '• "Awaiting decision": requests whose current step is yours (even multi-step ones).\n'
                       '• "History": closed requests — approved, rejected, cancelled, expired — view only.'),
         },
            {'target': 'hr-approvals-table', 'label': T('جدول الطلبات', 'Requests table'),
             'text': T('العنوان، النوع (مسار الموافقة)، مقدم الطلب، الحالة والتاريخ.', 'Title, type (approval flow), requester, status and date.'),
             'when': T('«قيد المراجعة» يعني خطوة اعتُمدت والطلب في خطوة تالية.', '"In review" means a step was approved and the request is at a later step.'),
             'open_hint': T('يظهر لو فيه طلبات.', 'Shown when there are requests.'),
             'more': T('لكل طلب: العنوان، النوع (اسم مسار الموافقة)، مقدّم الطلب، الحالة والتاريخ.\n'
                       'الجدول بيظهر لما يكون فيه طلبات؛ لو فاضي هتلاقي «لا توجد طلبات بانتظار القرار».',
                       'For each request: title, type (approval flow name), requester, status and date.\n'
                       'The table shows when there are requests; if empty you see "No requests awaiting decision".'),
         },
            {'target': 'hr-approvals-bulk', 'label': T('موافقة على المحدد · رفض المحدد', 'Approve selected · Reject selected'),
             'text': T('علّم الطلبات (المربع أو مسافة أو Ctrl+A) وقرّر لها مرة واحدة. الرفض محتاج سبب في الملاحظة.',
                       'Tick requests (the box, Space or Ctrl+A) and decide them at once. Rejecting needs a reason in the note.'),
             'when': T('لما عندك طلبات كتير متشابهة، زي إجازات يوم واحد.', 'When you have many similar requests, like one-day leaves.'),
             'warn': T('القرار نهائي لكل طلب في خطوته — راجع المعلّم قبل الضغط.', 'Final for each request at its step — check what is ticked before pressing.'),
             'open_hint': T('في تبويب «بانتظار القرار»: الشريط يظهر أسفل الجدول لما تعلّم طلب أو أكتر.', 'In the "Waiting for decision" tab: the bar appears at the bottom of the table once you tick one or more requests.')},
            {'target': 'hr-approvals-decide', 'label': T('اتخاذ قرار', 'Decide'),
             'text': T('يفتح نافذة القرار للطلب.', 'Opens the decision window for the request.'),
             'when': T('اقرا العنوان والنوع ومقدم الطلب الأول.', 'Read the title, type and requester first.'),
             'open_hint': T('في تبويب «بانتظار القرار» على كل طلب.', 'On every request in the "Waiting for decision" tab.'),
             'more': T('بيفتح نافذة: «✅ موافقة» أو «❌ رفض» + ملاحظة اختيارية، وبعدين «تأكيد القرار».\n'
                       '• الموافقة بتنقل الطلب للخطوة التالية أو تقفله «موافق عليه»، والرفض بيقفله.\n'
                       '• مقدّم الطلب بيوصله إشعار بالنتيجة، والقرار متسجّل باسمك.',
                       'It opens a window: "✅ Approve" or "❌ Reject" + an optional note, then "Confirm decision".\n'
                       '• Approval moves the request to the next step or closes it as "Approved"; rejection closes it.\n'
                       '• The requester is notified of the result, and the decision is recorded under your name.'),
         },
            {'target': 'hr-approvals-decision', 'label': T('✅ موافقة · ❌ رفض', '✅ Approve · ❌ Reject'),
             'text': T('اختار القرار. الاختيار المبدئي «موافقة».', 'Choose the decision. The default choice is "Approve".'),
             'warn': T('اتأكد إنك اخترت «رفض» لو ناوي ترفض — الافتراضي موافقة.', 'Make sure you picked "Reject" if you mean to reject — the default is approve.'),
             'open_hint': _DECIDE},
            {'target': 'hr-approvals-notes', 'label': T('ملاحظات (اختياري)...', 'Notes (optional)...'),
             'text': T('سبب القرار. بيتسجل في سجل الطلب ويوصل لصاحبه.', 'The reason for the decision. Saved in the request log and visible to its owner.'),
             'when': T('مع الرفض اكتب السبب دايماً.', 'Always write the reason when rejecting.'),
             'open_hint': _DECIDE},
            {'target': 'hr-approvals-confirm', 'label': T('تأكيد القرار', 'Confirm decision'),
             'text': T('يسجّل قرارك. لو فيه خطوة تانية الطلب ينتقل لمعتمدها، ولو آخر خطوة يبقى «معتمد».',
                       'Records your decision. With another step the request moves to its approver; at the last step it becomes "Approved".'),
             'warn': T('القرار نهائي للخطوة. والسيرفر يرفض لو مش انت المعتمد المختص أو الطلب بتاعك.',
                       'Final for the step. The server refuses if you are not the right approver or the request is yours.'),
             'open_hint': _DECIDE},
        ],
        'updated': '2026-12-18',
        'change_note': T('الأعمدة بقت تتحرك: اسحب عنوان العمود لمكان تاني (أو Alt+←/→) والترتيب بيتحفظ ليك؛ «استعادة الترتيب» يرجّعه للأصل.', 'Columns can now be moved: drag a header to a new place (or Alt+←/→); the order is saved for you, and «استعادة الترتيب» restores it.'),
    },
    {
        'key': 'hr.mobile_approvals',
        'routes': ['/m/approvals'],
        'title': T('الموافقات (موبايل)', 'Approvals (mobile)'),
        'summary': T('قرار سريع من الموبايل بتبديل بين «تشغيلية» (موافقات تشغيلية + طلبات تغيير السعر/الخصم) و«HR» (إجازات، إضافي، سلف، مصروفات). الطلب المتأخر عليه علامة.',
                     'Quick decisions on the phone with a toggle between "Operational" (operational approvals + price/discount change requests) and "HR" (leave, overtime, advances, expenses). Late requests are flagged.'),
        'audience': T('الأدمن والمشرفون والمشتريات والصيادلة ومدير الجودة.', 'Admins, supervisors, purchasing, pharmacists and the quality manager.'),
        'tabs': [
            {'key': 'operational', 'title': T('تشغيلية', 'Operational'), 'body': T('الموافقات التشغيلية وطلبات تغيير الأسعار.', 'Operational approvals and price change requests.')},
            {'key': 'hr', 'title': T('HR', 'HR'), 'body': T('طلبات الموارد البشرية.', 'HR requests.')},
        ],
        'related': ['hr.approvals'],
        'tour': [
            {'target': 'hr-mobile-approvals-tabs', 'label': T('تشغيلية · HR', 'Operational · HR'),
             'text': T('«تشغيلية»: الموافقات التشغيلية وطلبات تغيير السعر/الخصم. «HR»: إجازات وإضافي وسلف ومصروفات.',
                       '"Operational": operational approvals and price/discount changes. "HR": leave, overtime, advances, expenses.'),
             'when': T('خلّص التبويبين قبل ما تقفل.', 'Clear both tabs before you finish.'),
             'more': T('• «تشغيلية»: الموافقات التشغيلية + طلبات تغيير سعر أو خصم صنف.\n'
                       '• «HR»: إجازات، أذونات، إضافي، سلف، مصروفات.\n'
                       'القسمين منفصلين عشان تخلّص كل نوع لوحده بسرعة.',
                       '• "Operational": operational approvals + item price or discount change requests.\n'
                       '• "HR": leave, permits, overtime, advances, expenses.\n'
                       'The two are separate so you can clear each kind quickly.'),
         },
            {'target': 'hr-mobile-approvals-decide',
             'label': T('اعتماد / رفض', 'Approve / Reject'),
             'when': T('بعد قراءة تفاصيل الطلب.', 'After reading the request details.'),
             'text': T('«اعتماد» أو «رفض» يفتح تأكيداً مع ملاحظة؛ القرار حسب صلاحيتك ويُسجَّل.',
                                              '"Approve" or "Reject" opens a confirmation with a note; it depends on your permission and is recorded.'),
             'more': T('بتفتح نافذة من تحت فيها ملاحظة (مع الرفض: سبب الرفض مستحسن)، والقرار مش بيتنفذ غير بـ«تأكيد».\n'
                       'بعد التنفيذ الطلب بيختفي من القائمة، ولو السيرفر رفض (مش خطوتك أو مش صلاحيتك) الرسالة بتظهر في النافذة.',
                       'A sheet opens with a note (when rejecting, a reason is recommended); nothing happens until "Confirm".\n'
                       'After it runs the request leaves the list; if the server refuses (not your step or permission) the message shows in the sheet.')},
            {'target': 'hr-mobile-approvals-tag',
             'label': T('نوع الطلب / متأخر', 'Request type / Overdue'),
             'when': T('ابدأ بالطلبات المكتوب عليها «متأخر».', 'Start with the requests marked "Overdue".'),
             'text': T('نوع الطلب، وعلامة «متأخر» لو تأخر عن موعده.',
                                              'The request type, and a "Late" mark if it is overdue.'),
             'more': T('الشارة الزرقا بتقول مسار الموافقة، والبنفسجي «تغيير سعر/خصم».\n'
                       '«متأخر» بالأحمر معناها إن الطلب عدّى المهلة المحددة لقراره — اديله أولوية.',
                       'The blue badge shows the approval flow; purple means "Price/discount change".\n'
                       'A red "Late" means the request passed its decision deadline — give it priority.')},
            {'target': 'hr-mobile-approvals-list',
             'label': T('قائمة الطلبات', 'Request list'),
             'when': T('كل يوم: راجع الطلبات اللي بانتظار قرارك.', 'Every day: go through the requests awaiting your decision.'),
             'text': T('الطلبات من الأحدث، بمقدّم الطلب والتفاصيل والخطوة الحالية؛ تظهر عند وجود طلبات.',
                                              'Requests newest first, with requester, details and current step; shown when requests exist.'),
             'more': T('كل كارت: عنوان الطلب وتفاصيله، «الخطوة» الحالية، مقدّم الطلب وإمتى اتقدّم.\n'
                       'في طلبات تغيير السعر بتشوف القيمة القديمة ← الجديدة و«السبب»، فتقرر من غير ما تفتح شاشة تانية.',
                       'Each card: request title and details, current "Step", the requester and when it was submitted.\n'
                       'For price changes you see the old → new value and the "Reason", so you can decide without opening another screen.')},
            {'target': 'hr-mobile-approvals-header',
             'label': T('موافقات الموارد البشرية', 'HR approvals'),
             'when': T('لمعرفة كام طلب بانتظارك قبل ما تبدأ.', 'To see how many requests await you before you start.'),
             'text': T('عدد الطلبات اللي بانتظار قرارك في القسم الحالي.',
                                              'How many requests await your decision in this section.'),
             'more': T('العنوان بيقولك إنت في أنهي قسم، والرقم جنبه «بانتظارك» هو عدد الطلبات اللي مستنية قرارك فيه.\n'
                       'لو صفر هتلاقي «لا توجد موافقات بانتظارك».',
                       'The title tells you which section you are in, and the number "awaiting you" next to it is how many requests need your decision.\n'
                       'If zero you see "No approvals awaiting you".')},
            {'target': 'hr-mobile-approvals-count', 'label': T('… بانتظارك', '… waiting for you'),
             'text': T('عدد الطلبات اللي مستنية قرارك في التبويب ده.', 'How many requests in this tab wait for your decision.')},
            {'target': 'hr-mobile-approvals-card', 'label': T('كارت الطلب', 'Request card'),
             'text': T('النوع، العنوان، التفاصيل (أو السعر القديم ← الجديد)، الخطوة، مقدم الطلب ومن إمتى.',
                       'Type, title, details (or old → new price), step, requester and how long ago.'),
             'when': T('اللي عليه «متأخر» بالأحمر عدّى وقته — قرره الأول.', 'Red "Late" ones are overdue — decide them first.'),
             'open_hint': T('يظهر لو فيه طلبات بانتظارك.', 'Shown when requests are waiting for you.')},
            {'target': 'hr-mobile-approvals-approve', 'label': T('اعتماد', 'Approve'),
             'text': T('يفتح نافذة «اعتماد الطلب؟» للتأكيد.', 'Opens the "Approve the request?" sheet to confirm.'),
             'warn': T('اعتماد «تغيير سعر/خصم» بيتنفّذ في SOFTECH باسمك ويوصل كل الفروع.',
                       'Approving a "price/discount change" is executed in SOFTECH under your name and reaches every branch.'),
             'open_hint': T('على كل كارت طلب.', 'On every request card.')},
            {'target': 'hr-mobile-approvals-reject', 'label': T('رفض', 'Reject'),
             'text': T('يفتح نافذة «رفض الطلب؟» مع خانة السبب.', 'Opens the "Reject the request?" sheet with a reason box.'),
             'warn': T('اكتب سبب الرفض — صاحب الطلب محتاج يعرف يصلّح إيه.', 'Write the reason — the requester needs to know what to fix.'),
             'open_hint': T('على كل كارت طلب.', 'On every request card.')},
            {'target': 'hr-mobile-approvals-notes', 'label': T('ملاحظة / سبب الرفض', 'Note / rejection reason'),
             'text': T('ملاحظة اختيارية مع الاعتماد، وسبب مستحسن مع الرفض.', 'An optional note when approving, a recommended reason when rejecting.'),
             'open_hint': _SHEET},
            {'target': 'hr-mobile-approvals-confirm', 'label': T('تأكيد', 'Confirm'),
             'text': T('ينفّذ القرار والكارت يختفي من القائمة.', 'Carries out the decision and the card leaves the list.'),
             'warn': T('مافيش تراجع بعد التأكيد. «إلغاء» يقفل النافذة من غير قرار.', 'No undo after confirming. "Cancel" closes the sheet without a decision.'),
             'open_hint': _SHEET},
        ],
        'updated': '2026-11-19',
    
        'change_note': T('التبويب يظهر الآن لكل من له صلاحية الموافقات في مصفوفة الصلاحيات', 'The tab now shows for everyone the permission matrix gives approvals access'),
    },
    {
        'key': 'hr.attendance',
        'routes': ['/m/attendance'],
        'title': T('الحضور والانصراف', 'Attendance'),
        'summary': T('تسجيل الحضور والانصراف بضغطة من الموبايل؛ يُرسل موقعك (GPS) ويتحقق السيرفر أنك داخل 200 متر من فرعك («ضمن نطاق الفرع»). بدون موقع يُسجَّل «غير مُتحقق».',
                     'Clock in and out with one tap on the phone; your GPS location is sent and the server checks you are within 200 m of your branch ("within branch range"). Without location it is recorded as "unverified".'),
        'audience': T('كل الموظفين.', 'Every employee.'),
        'tips': [T('اسمح للمتصفح بالوصول للموقع حتى يُحتسب الحضور «ضمن النطاق».', 'Allow the browser to use your location so attendance counts as "within range".')],
        'workflows': [],
        'tour': [
            {'target': 'hr-attendance-status', 'label': T('حالة اليوم', 'Today\'s status'),
             'text': T('«لم تسجّل الحضور بعد» أو «أنت مسجّل حضور الآن» أو «أنهيت يومك»، مع وقت الحضور والانصراف.',
                       '"Not clocked in yet", "You are clocked in now" or "Day finished", with the in and out times.'),
             'when': T('جنب كل وقت علامة: «✓ ضمن نطاق الفرع» أو «⚠ خارج النطاق» أو «الموقع غير مُتحقق».',
                       'Each time has a tag: "✓ within branch range", "⚠ out of range" or "location unverified".'),
             'more': T('• 🕐 «لم تسجّل الحضور بعد»: أول ما توصل الفرع سجّل حضورك.\n'
                       '• 🟢 «أنت مسجّل حضور الآن»: يومك مفتوح لحد ما تسجّل انصراف.\n'
                       '• ✅ «أنهيت يومك»: الحضور والانصراف متسجّلين.',
                       '• 🕐 "Not checked in yet": check in as soon as you reach the branch.\n'
                       '• 🟢 "You are checked in now": your day is open until you check out.\n'
                       '• ✅ "Day finished": both check-in and check-out are recorded.'),
         },
            {'target': 'hr-attendance-times',
             'label': T('حضور: / انصراف:', 'Check-in: / Check-out:'),
             'when': T('بعد التسجيل: اتأكد إنه «✓ ضمن نطاق الفرع».', 'After recording: make sure it says "✓ within branch range".'),
             'text': T('وقت الحضور والانصراف، وهل كان «ضمن نطاق الفرع» أو خارجه؛ يظهر بعد التسجيل.',
                                              'Check-in and check-out times and whether each was "within branch range"; shown after you check in.'),
             'more': T('جنب كل وقت علامة:\n'
                       '• «✓ ضمن نطاق الفرع»: كنت على بُعد 200 متر أو أقل من الفرع.\n'
                       '• «⚠ خارج النطاق» ومعاها المسافة بالمتر.\n'
                       '• «الموقع غير مُتحقق»: الموقع ما اتبعتش أو الفرع ملوش إحداثيات.',
                       'Next to each time is a mark:\n'
                       '• "✓ Within branch range": you were 200 m or less from the branch.\n'
                       '• "⚠ Out of range" with the distance in metres.\n'
                       '• "Location unverified": no location was sent, or the branch has no coordinates.')},
            {'target': 'hr-attendance-check-in', 'label': T('📍 تسجيل الحضور', '📍 Clock in'),
             'text': T('يحدد موقعك ويسجّل الحضور. السيرفر يحسب المسافة من فرعك.', 'Finds your location and clocks you in. The server measures the distance to your branch.'),
             'when': T('اضغط وانت جوه الفرع، واستنى «جارٍ تحديد الموقع...».', 'Tap while inside the branch and wait for "Locating...".'),
             'warn': T('لو رفضت إذن الموقع الحضور يتسجّل «الموقع غير مُتحقق».', 'If you deny location access it is recorded as "location unverified".'),
             'open_hint': T('يظهر لو لسه ما سجّلتش حضور النهارده.', 'Shown if you have not clocked in today.'),
             'more': T('الضغط بيطلب موقعك من الموبايل («جارٍ تحديد الموقع...») وبعدين يسجّل وقت الحضور.\n'
                       'لو رفضت إذن الموقع الحضور بيتسجّل برضه بس «غير مُتحقق»، فاسمح بالموقع.\n'
                       'الحضور مش بيتمنع لو كنت خارج النطاق — بيتسجّل كده.',
                       'Tapping asks the phone for your location ("Locating...") then records the check-in time.\n'
                       'If you refuse location access it is still recorded but "unverified", so allow location.\n'
                       'Check-in is not blocked when out of range — it is recorded as such.'),
         },
            {'target': 'hr-attendance-check-out', 'label': T('🚪 تسجيل الانصراف', '🚪 Clock out'),
             'text': T('يسجّل انصرافك بنفس طريقة التحقق من الموقع.', 'Clocks you out with the same location check.'),
             'warn': T('سجّل الانصراف مرة واحدة آخر اليوم — بعدها مفيش تسجيل تاني النهارده.',
                       'Clock out once at the end of the day — no more entries after that today.'),
             'open_hint': T('يظهر بعد تسجيل الحضور.', 'Shown after you clock in.'),
             'more': T('بيبعت موقعك تاني ويسجّل وقت الانصراف، وبعدها الحالة تبقى «أنهيت يومك».\n'
                       'سجّله وإنت لسه في الفرع عشان يتحسب «ضمن النطاق». مش هينفع تسجّل حضور جديد قبل ما تقفل اللي مفتوح.',
                       'It sends your location again and records the check-out time; then the status becomes "Day finished".\n'
                       'Do it while still at the branch so it counts "within range". You cannot check in again while a check-in is open.'),
         },
            {'target': 'hr-attendance-range', 'label': T('ضمن ٢٠٠ متر', 'Within 200 m'),
             'text': T('الموقع بيتقارن بإحداثيات فرعك في الإعدادات (نطاق 200 متر).', 'Your location is compared with your branch\'s coordinates in settings (200 m range).'),
             'when': T('لو دايماً «خارج النطاق» وانت جوه، اطلب من المدير يراجع إحداثيات الفرع.',
                       'If it always says "out of range" while you are inside, ask the admin to check the branch coordinates.'),
             'more': T('السيرفر بيحسب المسافة بين موقعك وإحداثيات فرعك المسجّلة في الإعدادات.\n'
                       'لو الفرع ملوش إحداثيات، كل التسجيلات هتطلع «غير مُتحقق» — بلّغ المدير يضيفها من «الإعدادات» ← «الفروع».',
                       'The server measures the distance between you and your branch coordinates saved in settings.\n'
                       'If the branch has no coordinates every record shows "unverified" — ask an admin to add them in "Settings" → "Branches".'),
         },
        ],
        'updated': '2026-10-30',
    
        'change_note': T('شرح أوضح لكل زر في جولة «اعرض لي»', 'Clearer explanation of every button in the "Show me" tour'),
    },
    {
        'key': 'hr.attendance_zk',
        'routes': ['/hr/attendance'],
        'title': T('الحضور والبصمة', 'Attendance and fingerprints'),
        'summary': T('بصمات ماكينات ZK في الفروع تُجمع تلقائياً وتظهر هنا: ملخص الشهر لكل موظف، تفاصيل كل يوم، ومشاكل تحتاج قراراً (أرقام غير معروفة، تعارض أسماء، ساعة ماكينة غير مضبوطة). الشاشة للقراءة والمراجعة فقط ولا تحسب تأخيراً ولا جزاءات ولا رواتب.',
                     'Punches from the ZK machines in the branches are collected automatically and shown here: a month summary per employee, each day in detail, and problems that need a decision (unknown IDs, name conflicts, a machine clock off). The screen is for reading and review only; it does not calculate lateness, penalties or salaries.'),
        'audience': T('رئيس الموارد البشرية وفريقه، بصلاحية «الحضور والبصمة» من الأدمن. الأدمن وحده يرى تبويب «الصلاحيات» وعناوين الماكينات.',
                      'The HR head and team, with the "Attendance and fingerprints" access granted by the admin. Only the admin sees the "Permissions" tab and the machine addresses.'),
        'tabs': [
            {'key': 'month', 'title': T('📅 الشهر', '📅 Month'), 'body': T('صف لكل موظف في الشهر: الرقم الوظيفي والاسم والقسم وأيام بها بصمات وساعات العمل والساعات المتوقعة والأيام التي تحتاج مراجعة والأيام بدون بصمات. اختر الشهر وفلتر الموظفين (على رأس العمل أو تركوا العمل أو الكل). اضغط على الصف لفتح أيامه. زر «تصدير Excel» يطلع ملفاً لكل من يرى الشاشة (العرض يشمل التصدير). أثناء تجربة لينكد جيتس يظهر عمودان للساعات: «نظامنا» (جلسات العمل من بصمات الماكينات ولينكد جيتس معاً) و«لينكد جيتس» (قواعده هو على بصماته فقط)، وعلامة «المعتمد» على العمود الذي يُعتمد الآن، وهو أول عمود أرقام في ملف Excel. الموظف بلا «بداية يوم عمل» تُجمع بصماته في «جلسات عمل»: فجوة أكثر من 6 ساعات تبدأ جلسة جديدة.', 'One row per employee for the month: employee number, name, department, days with punches, worked hours, expected hours, days needing review and days without punches. Pick the month and filter employees (active, left or all). Click a row to open its days. The "Export Excel" button produces a file for anyone who can see the screen (View includes export). During the Linked Gates trial there are two hours columns: "Ours" (work sessions from the machine and Linked Gates punches together) and "Linked Gates" (its own rules on its punches only). "Official" marks the column that counts now, and it is the first figure column in the Excel file. An employee with no "work day start" has their punches grouped into "work sessions": a gap of more than 6 hours starts a new session.')},
            {'key': 'days', 'title': T('🗓️ الأيام', '🗓️ Days'), 'body': T('أيام موظف واحد: أول بصمة وآخر بصمة والساعات وعدد البصمات والماكينة والملاحظات. اضغط على اليوم لرؤية كل البصمات الخام (المكررة مشطوبة)، وللموظف بلا بداية يوم ثابتة «جلسات عمل» اليوم: الدخول والخروج وساعات كل جلسة، و«تحتاج مراجعة» لجلسة بعدد بصمات فردي أو بزوج أطول من 12 ساعة (غالباً بصمة منسية). في الجلسات البصمات المكررة خلال دقيقتين تُدمج في بصمة واحدة فلا تظهر مشطوبة. اليوم بدون بصمات يظهر «بدون بصمات» وليس غياباً. الإجازة أو الإذن المعتمد يظهر بجانبه.', 'One employee\'s days: first and last punch, hours, punch count, machine and notes. Click a day to see every raw punch (duplicates struck through) and, for an employee with no fixed day start, the work sessions of that day: in, out and hours of each, with "Needs review" on a session with an odd punch count or a pair longer than 12 hours (usually a missed punch). In sessions, punches within two minutes are merged into one, so none show struck through. A day without punches shows "No punches", not absence. An approved leave or permit is shown beside it.')},
            {'key': 'issues', 'title': T('⚠️ مشاكل', '⚠️ Issues'), 'body': T('تعارض أسماء على نفس رقم البصمة، أرقام بصمة غير معروفة (إضافة كموظف أو تجاهل بسبب)، بصمات معلّقة بقرار، بصمات موظف خارج تاريخ بدايته أو نهايته (صحّح التاريخ في «الموظفون»)، بصمات بتاريخ غير ممكن، وماكينات ساعتها غير مضبوطة. الأرقام المستبعدة بقرار تظهر في قائمة أسفل الصفحة مع سببها وزر «إلغاء التجاهل». القرارات تحتاج صلاحية الإدارة.', 'Name conflicts on one fingerprint ID, unknown IDs (add as employee or ignore with a reason), punches held by a decision, an employee\'s punches outside their start or end date (fix the date on "Employees"), impossible dates, and machines with a wrong clock. Ignored IDs are listed at the bottom with their reason and an "Undo ignore" button. Decisions need the manage permission.')},
            {'key': 'employees', 'title': T('👥 الموظفون', '👥 Employees'), 'body': T('الموظفون وأسماؤهم على الأجهزة وربط كل رقم بصمة بموظف: اقتراحات للربط، «ليس هو»، «حساب مشترك»، فك الربط، والتعليق بسبب. لا يُربط حساب مشترك بشخص واحد إلا بقرار مكتوب. استيراد ملف الموظفين يحفظ تاريخًا مؤرخًا لوظيفة كل موظف وفرعه (من – إلى)، تستخدمه الأطقم لمعرفة من كان أين في أي يوم.', 'Employees, their names on the machines and linking each fingerprint ID to an employee: link suggestions, "not them", "shared account", unlink, and hold with a reason. A shared account is never linked to one person without a written decision. Importing the employee file keeps a dated history of each employee’s job and branch (from – to), which crews use to know who was where on any day.')},
            {'key': 'devices', 'title': T('🖐️ الماكينات', '🖐️ Machines'), 'body': T('حالة ماكينات البصمة: المكان والفرع وآخر اتصال وفرق الساعة عن ساعة السيرفر وآخر تجميع. تنبيه للإدارة إذا لم ينجح تجميع ماكينة 30 ساعة، أو صمت برنامج التجميع 3 ساعات، أو انحرفت ساعة ماكينة أو ساعة جهاز البرنامج أكثر من 5 دقائق. «تجميع الآن» (للإدارة) يطلب قراءة فورية. الأدمن يعدّل الماكينة ويصدر سراً جديداً لبرنامج التجميع أو يلغي البرنامج.', 'The state of the fingerprint machines: location, branch, last contact, clock drift and last collection. The HR managers are alerted if a machine has not been collected successfully for 30 hours, the collection agent has been silent for 3 hours, or a machine\'s or the agent PC\'s clock is off by more than 5 minutes. "Collect now" (manage access) asks for an immediate read. The admin edits a machine and issues or revokes the agent secret.')},
            {'key': 'lg-compare', 'title': T('🔀 مقارنة لينكد جيتس', '🔀 Linked Gates comparison'), 'body': T(
                'فترة التجربة: نقرأ بصمات برنامج لينكد جيتس (قراءة فقط) ونقارنها ببصماتنا. الجدول الأول لكل ماكينة ويوم: «متطابقة» (نفس الشخص في المصدرين بفرق دقيقتين أو أقل)، «يدوي في لينكد جيتس» (بصمة كُتبت باليد بلا ماكينة)، «ناقصة من سحبنا» (في لينكد جيتس وليست عندنا = مشكلة تجميع)، «لم تصل لينكد جيتس بعد» (عندنا وعمرها أقل من 24 ساعة)، «ناقصة في لينكد جيتس» (عندنا وأقدم من 24 ساعة). '
                'الجدول الثاني: الأيام التي تختلف فيها أرقام لينكد جيتس عن أرقامنا مع السبب: «قسم وردية ليلية على يومين»، «تجاهل بصمة خارج مواعيده» (مثلاً بين 2 و7 صباحاً)، «بصمة بعد الظهر أخفت انصرافاً بعد منتصف الليل»، «بلا نوع وردية» (لينكد جيتس لا يعطيه أياماً)، «أكثر من حضور في يوم»، «بصمة ناقصة» (في مصدر واحد أو بلا انصراف). '
                'إذا لم يظهر سبب فراجع البصمات: مثلاً فترات الراحة، نحن نجمع الفترات ولينكد جيتس يحسب من أول حضور لآخر انصراف. الأسهم تتنقل وEnter يفتح أيام الموظف. «تصدير Excel» يطلع الجدولين. '
                'قسم «ربط الماكينات» (للإدارة) يربط كل ماكينة في لينكد جيتس بماكينة عندنا، وكل تغيير يُسجَّل. إذا كان مفتاح لينكد جيتس مغلقاً يظهر التبويب فارغاً وتُحسب الأيام من ماكيناتنا فقط.',
                'Trial period: we read the Linked Gates punches (read only) and compare them with ours. The first table is per machine and day: "Matched" (same person in both sources within 2 minutes), "Typed in Linked Gates" (entered by hand, no machine), "Missing from our pull" (in Linked Gates but not ours = a collection problem), "Not yet in Linked Gates" (ours, under 24 hours old), "Missing in Linked Gates" (ours, older than 24 hours). '
                'The second table lists the days where Linked Gates\' figures differ from ours, with the reason: "split a night shift across two days", "ignored a punch outside its time windows" (e.g. 02:00-07:00), "an afternoon punch hid an after-midnight out", "no shift type" (Linked Gates gives that person no days), "several ins on one day", "a punch is missing" (in one source only, or no out). '
                'If no reason shows, look at the punches: for example breaks, where we add up the pairs and Linked Gates counts first in to last out. Arrows move and Enter opens the employee\'s days. "Export Excel" downloads both tables. '
                'The "Machine mapping" section (manage access) ties each Linked Gates machine to one of ours; every change is recorded. With the Linked Gates switch off the tab is empty and days come from our machines only.')},
            {'key': 'access', 'title': T('🔑 الصلاحيات (أدمن)', '🔑 Permissions (admin)'), 'body': T('الأدمن فقط: يعطي رئيس الموارد البشرية وفريقه مستوى (عرض ويشمل التصدير، أو إدارة) ويسحبه. الصلاحية لا تُمنح من أي مكان آخر.', 'Admin only: grants the HR head and team an access level (view, which includes export, or manage) and revokes it. Access cannot be granted anywhere else.')},
        ],
        'tips': [_COLUMN_DRAG_TIP,
            T('البصمات تُجمع مرة كل ليلة (بين 2 و5 صباحاً) حتى لا تُشغل الماكينات وقت العمل؛ شريط «حداثة البيانات» أعلى الشاشة يوضح آخر تحديث، وزر «تجميع الآن» في «الماكينات» لقراءة فورية أثناء اليوم.',
              'Punches are collected once a night (between 2 and 5 am) so the machines are not busy during work hours; the freshness bar at the top shows the last update, and "Collect now" on "Machines" reads at once during the day.'),
            T('اليوم بدون بصمات ليس غياباً: قد يكون إجازة أو يوم راحة أو جهاز متوقف. راجع «مشاكل» و«الماكينات» قبل أي استنتاج.',
              'A day without punches is not absence: it may be leave, a day off or a machine that was down. Check "Issues" and "Machines" before concluding.'),
            T('لا تحذف شيئاً من جهاز البصمة ولا تغيّر ساعته من هنا؛ البرنامج يقرأ فقط.',
              'Never clear a machine or change its clock from here; the agent only reads.'),
        ],
        'faq': [
            {'q': T('لماذا لا يظهر تأخير أو جزاء؟', 'Why is there no lateness or penalty?'),
             'a': T('المرحلة الأولى تجمع البصمات وتعرضها فقط. التأخير والجزاءات (المرحلة الثانية) والرواتب (المرحلة الثالثة) تحتاج قالب حضور معبأ وملف بصمات خام من برنامج ZK.',
                    'Stage 1 only collects and shows punches. Lateness and penalties (stage 2) and salaries (stage 3) need a filled attendance template and a raw ZK export.')},
        ],
        'related': ['hr.requests', 'hr.attendance'],
        'tour': [
            {'target': 'hr-attendance-tabs', 'label': T('تبويبات الحضور', 'Attendance tabs'),
             'text': T('الشهر، الأيام، مشاكل، الموظفون، الماكينات، ولدى الأدمن «الصلاحيات». ابدأ بالشهر ثم انزل للتفاصيل.',
                       'Month, Days, Issues, Employees, Machines, and "Permissions" for the admin. Start with the month, then drill down.'),
             'when': T('رقم عند «مشاكل» = عدد المشاكل المفتوحة.', 'A number on "Issues" is the count of open issues.')},
            {'target': 'hr-attendance-month-filters', 'label': T('الشهر · الموظفون', 'Month · employees'),
             'text': T('اختر الشهر وصفِّ الصفوف: على رأس العمل أو تركوا العمل أو الكل.', 'Pick the month and filter rows: active, left or all.'),
             'when': T('بداية كل مراجعة شهرية.', 'The start of every monthly review.'),
             'more': T('الشهر الحالي هو الافتراضي. فلتر الموظفين يعرض من على رأس العمل أو من تركوا العمل أو الكل. الجدول كله قابل للترتيب بالضغط على عنوان العمود، والترتيب يتم في السيرفر على كل الصفوف.',
                       'The current month is the default. The employee filter shows active staff, those who left, or all. The whole table sorts by clicking a column title, and sorting is done on the server across all rows.')},
            {'target': 'hr-attendance-month-grid', 'label': T('جدول الشهر', 'Month table'),
             'text': T('موظف في كل صف: أيام بها بصمات وساعات العمل والساعات المتوقعة وأيام تحتاج مراجعة وأيام بدون بصمات. اضغط على الصف لفتح أيامه.',
                       'One employee per row: days with punches, worked and expected hours, days needing review and days without punches. Click a row to open its days.'),
             'when': T('لا يظهر هنا تأخير ولا جزاء.', 'No lateness or penalty is shown here.'),
             'more': T('الأرقام مبنية على البصمات المقبولة فقط. البصمات المعلّقة أو بتاريخ غير ممكن أو المكررة لا تدخل الحساب وتظهر في «مشاكل». الضغط على الصف يفتح تبويب «الأيام» لنفس الموظف والشهر.',
                       'Numbers are built from accepted punches only. Held punches, impossible dates and duplicates stay out of the count and appear under "Issues". Clicking a row opens the "Days" tab for the same employee and month.')},
            {'target': 'hr-attendance-export', 'label': T('تصدير Excel', 'Export Excel'),
             'text': T('يحمّل جدول الشهر كملف Excel.', 'Downloads the month table as an Excel file.'),
             'when': T('يظهر لكل من يرى الشاشة؛ العرض يشمل التصدير.', 'Shown to everyone who can see the screen; View includes export.'),
             'warn': T('الملف فيه أسماء موظفين؛ احفظه في مكان خاص بالموارد البشرية.', 'The file has employee names; keep it somewhere private to HR.'),
             'open_hint': T('تبويب «الشهر».', '"Month" tab.')},
            {'target': 'hr-attendance-days-filters', 'label': T('الموظف · الشهر', 'Employee · month'),
             'text': T('اختر الموظف والشهر لعرض أيامه.', 'Pick the employee and month to see their days.'),
             'open_hint': T('افتح تبويب «الأيام» أو اضغط صفاً من «الشهر».', 'Open the "Days" tab or click a row in "Month".')},
            {'target': 'hr-attendance-days-summary', 'label': T('ملخص الموظف', 'Employee summary'),
             'text': T('أيام بها بصمات وإجمالي الساعات (من الساعات المتوقعة) والأيام التي تحتاج مراجعة للشهر.', 'Days with punches, total hours (of the expected hours) and days needing review for the month.'),
             'open_hint': T('يظهر بعد اختيار موظف.', 'Shown once an employee is selected.')},
            {'target': 'hr-attendance-days-grid', 'label': T('جدول الأيام', 'Days table'),
             'text': T('كل يوم: أول وآخر بصمة، الساعات، عدد البصمات، الماكينة وملاحظات. الإجازة أو الإذن المعتمد بجانب اليوم.',
                       'Each day: first and last punch, hours, punch count, machine and notes. An approved leave or permit is beside the day.'),
             'when': T('اليوم بدون بصمات يظهر «بدون بصمات» وليس غياباً.', 'A day without punches reads "No punches", not absence.'),
             'open_hint': T('تبويب «الأيام» بعد اختيار موظف.', '"Days" tab after selecting an employee.')},
            {'target': 'hr-attendance-days-raw', 'label': T('البصمات الخام', 'Raw punches'),
             'text': T('كل بصمات اليوم كما جاءت من الجهاز، والمكررة مشطوبة. في «جلسات عمل» المكررة مدموجة فلا تظهر مشطوبة.', 'Every punch of the day as it came from the machine, duplicates struck through. In work-session mode duplicates are merged, so none show struck through.'),
             'when': T('استخدمها عند أي شك في أول أو آخر بصمة.', 'Use it whenever the first or last punch looks doubtful.'),
             'open_hint': T('اضغط على صف يوم في الجدول لفتحه.', 'Click a day row in the table to open it.')},
            {'target': 'hr-attendance-days-sessions', 'label': T('جلسات العمل', 'Work sessions'),
             'text': T('لموظف بلا بداية يوم ثابتة: كل جلسة في اليوم بدخولها وخروجها وساعاتها.',
                       'For an employee with no fixed day start: each session of the day with its in, out and hours.'),
             'when': T('«تحتاج مراجعة» على جلسة: عدد بصمات فردي أو زوج أطول من 12 ساعة، غالباً بصمة منسية.',
                       '"Needs review" on a session: an odd punch count or a pair longer than 12 hours, usually a missed punch.'),
             'open_hint': T('اضغط على صف يوم في «الأيام» لموظف «جلسات عمل».', 'Click a day row on "Days" for a "work sessions" employee.')},
            {'target': 'hr-attendance-employees-filters', 'label': T('بحث وتصفية الموظفين', 'Employee search and filters'),
             'text': T('ابحث بالاسم أو رقم البصمة وصفِّ حسب حالة الربط.', 'Search by name or fingerprint ID and filter by link state.'),
             'open_hint': T('افتح تبويب «الموظفون».', 'Open the "Employees" tab.')},
            {'target': 'hr-attendance-employees-grid', 'label': T('جدول الموظفين', 'Employees table'),
             'text': T('اسم الموظف وأسماؤه على الأجهزة وحالة الربط. الأسهم تتنقل، وEnter يربط أول اقتراح.',
                       'The employee, their machine names and link state. Arrows move, Enter links the first suggestion.'),
             'when': T('اربط رقم البصمة بالموظف الصحيح قبل الاعتماد على أي رقم.', 'Link each fingerprint ID to the right employee before relying on any figure.'),
             'warn': T('الحساب المشترك لا يُربط بشخص إلا بقرار مكتوب وسبب.', 'A shared account is linked to a person only with a written decision and reason.'),
             'open_hint': T('تبويب «الموظفون».', '"Employees" tab.'),
             'more': T('كل صف يعرض اقتراحات: «ربط» لتأكيد الشخص، «ليس هو» لاستبعاد اقتراح، «حساب مشترك» لحساب تسجل عليه أكثر من شخص. «فك الربط» و«تعليق» يطلبان سبباً ويُسجَّلان. التعديل أسفل الصف لمن عنده صلاحية الإدارة.',
                       'Each row shows suggestions: "Link" to confirm the person, "Not them" to rule one out, "Shared account" for an ID several people use. "Unlink" and "Hold" ask for a reason and are recorded. The edit row below needs the manage permission.')},
            {'target': 'hr-attendance-employee-edit', 'label': T('تعديل الموظف', 'Edit employee'),
             'text': T('يعدّل بيانات الموظف في صف مفتوح تحت الجدول بدون نافذة.', 'Edits the employee in an inline row under the table, no popup.'),
             'open_hint': T('بصلاحية الإدارة، اضغط تعديل على صف موظف.', 'With manage access, press edit on an employee row.')},
            {'target': 'hr-attendance-devices-grid', 'label': T('جدول الماكينات', 'Machines table'),
             'text': T('كل ماكينة: المكان، الفرع، آخر اتصال، فرق الساعة وآخر تجميع. العنوان والبرنامج وأخطاء التجميع للأدمن فقط.',
                       'Each machine: location, branch, last contact, clock drift and last collection. The address, agent and collection errors are admin-only.'),
             'when': T('الماكينات تُقرأ ليلاً، فآخر اتصال من الليلة الماضية طبيعي؛ ماكينة بلا اتصال أكثر من 30 ساعة تعني أن البرنامج أو الماكينة متوقفة.', 'Machines are read at night, so a last contact from last night is normal; a machine silent for more than 30 hours means the agent or the machine is down.'),
             'open_hint': T('افتح تبويب «الماكينات».', 'Open the "Machines" tab.')},
            {'target': 'hr-attendance-collect', 'label': T('تجميع الآن', 'Collect now'),
             'text': T('يطلب من البرنامج قراءة الماكينات فوراً بدل انتظار تجميع الليل، ويعرض شريط تقدم.',
                       'Asks the agent to read the machines at once instead of waiting for the nightly collection, with a progress bar.'),
             'when': T('بعد تصحيح مشكلة أو لرؤية بصمات الآن.', 'After fixing an issue or to see punches now.'),
             'warn': T('يعمل فقط إذا كان البرنامج شغالاً على كمبيوتر المكتب.', 'Works only while the agent is running on the office PC.'),
             'open_hint': T('تبويب «الماكينات» وصلاحية الإدارة.', '"Machines" tab with manage access.')},
            {'target': 'hr-attendance-device-edit', 'label': T('تعديل الماكينة', 'Edit machine'),
             'text': T('الأدمن يغيّر اسم الماكينة وعنوان IP والمنفذ والطراز والمكان والفرع وبرنامج التجميع المسؤول عنها، ويوقفها أو يفعّلها.', 'The admin changes a machine\'s name, IP address, port, model, location, branch and responsible agent, and can deactivate or reactivate it.'),
             'open_hint': T('للأدمن فقط: اضغط «تعديل…» على صف ماكينة.', 'Admin only: press edit on a machine row.')},
            {'target': 'hr-attendance-agents', 'label': T('برامج التجميع', 'Collection agents'),
             'text': T('الأدمن يصدر سراً جديداً لبرنامج تجميع أو يلغي برنامجاً قديماً. كل برنامج له سر خاص.', 'The admin issues a new agent or revokes an old one. Each agent has its own secret.'),
             'warn': T('إلغاء برنامج يوقف جمع بصمات ماكيناته فوراً.', 'Revoking an agent stops collection from its machines at once.'),
             'open_hint': T('للأدمن فقط في تبويب «الماكينات».', 'Admin only, on the "Machines" tab.')},
            {'target': 'hr-attendance-agent-secret', 'label': T('السر الخاص بالبرنامج', 'Agent secret'),
             'text': T('يظهر مرة واحدة فقط بعد الإصدار. انسخه إلى agent.ini على كمبيوتر المكتب.', 'Shown once after issuing. Copy it into agent.ini on the office PC.'),
             'warn': T('لا يُرسل بالبريد أو واتساب ولا يُحفظ في أي مكان آخر.', 'Never send it by email or WhatsApp or keep it anywhere else.'),
             'open_hint': T('يظهر مباشرة بعد إصدار برنامج جديد.', 'Appears right after issuing a new agent.')},
            {'target': 'hr-attendance-access', 'label': T('الصلاحيات', 'Permissions'),
             'text': T('الأدمن يمنح رئيس الموارد البشرية وفريقه «عرض» (يرى ويصدّر) أو «إدارة» (يقرر الربط والأرقام المجهولة والتجميع)، ويسحبها.', 'The admin grants the HR head and team "View" (sees and exports) or "Manage" (decides links, unknown IDs and collection), and revokes it.'),
             'open_hint': T('للأدمن فقط: تبويب «الصلاحيات».', 'Admin only: the "Permissions" tab.')},
            {'target': 'hr-attendance-lg-machines', 'label': T('البصمات حسب الماكينة', 'Punches by machine'),
             'text': T('لكل ماكينة ويوم: كم بصمة متطابقة بين نظامنا ولينكد جيتس، وكم ناقصة من أي جهة.',
                       'For each machine and day: how many punches match between ours and Linked Gates, and how many are missing on either side.'),
             'when': T('«ناقصة من سحبنا» تعني مشكلة في التجميع: راجع «الماكينات».', '"Missing from our pull" means a collection problem: check "Machines".'),
             'open_hint': T('تبويب «مقارنة لينكد جيتس».', '"Linked Gates comparison" tab.')},
            {'target': 'hr-attendance-lg-days', 'label': T('الأيام المختلفة', 'Days that differ'),
             'text': T('كل يوم تختلف فيه أرقام لينكد جيتس عن أرقامنا، جنباً إلى جنب، مع السبب بكلام واضح.',
                       "Every day where Linked Gates' figures differ from ours, side by side, with the reason in plain words."),
             'when': T('بلا سبب؟ راجع البصمات، مثل فترات الراحة.', 'No reason? Look at the punches, for example breaks.'),
             'open_hint': T('تبويب «مقارنة لينكد جيتس».', '"Linked Gates comparison" tab.')},
            {'target': 'hr-attendance-lg-map', 'label': T('ربط الماكينات', 'Machine mapping'),
             'text': T('يربط كل ماكينة في لينكد جيتس بماكينة عندنا حتى تُقارن البصمات على نفس الماكينة. اختر الماكينة ثم «حفظ» (أو Enter)، و«تراجع» يلغي الاختيار. كل تغيير يُسجَّل.',
                       'Ties each Linked Gates machine to one of ours for the comparison. Pick one, then "Save" (or Enter); "Undo" drops it. Every change is recorded.'),
             'open_hint': T('تبويب «مقارنة لينكد جيتس» بصلاحية الإدارة.', '"Linked Gates comparison" tab with manage access.')},
        ],
        'updated': '2026-12-17',
        'change_note': T('الأعمدة بقت تتحرك: اسحب عنوان العمود لمكان تاني (أو Alt+←/→) والترتيب بيتحفظ ليك؛ «استعادة الترتيب» يرجّعه للأصل.', 'Columns can now be moved: drag a header to a new place (or Alt+←/→); the order is saved for you, and «استعادة الترتيب» restores it.'),
    },
    {
        'key': 'hr.qa',
        'routes': ['/m/qa', '/m/qa/:id'],
        'tips': [T('زر «+» (مراجعة جديدة) يظهر فقط لمن له صلاحية كتابة في الموارد البشرية ودوره من أدوار مراجعة الجودة.', 'The «+» (new visit) shows only to a role with an HR write grant that is one of the quality-review roles.'),
                 T('تعديل زيارة الجودة بعد حفظها لمن يملك صلاحية «تعديل» في الموارد البشرية.', 'Editing a saved quality visit needs the HR «edit» permission.')],
        'title': T('مراجعات الجودة للفروع', 'Branch quality inspections'),
        'summary': T('جولة جودة في الفرع من الموبايل: «مراجعة جديدة» باختيار القالب والفرع ← لكل بند: مطابق / مخالفة (مع ملاحظة) / لا ينطبق ← «حفظ كمسودة» أو «إرسال» فتُحسب الدرجة.',
                     'A quality walk-through at the branch on the phone: "New inspection" with a template and branch → per item: compliant / violation (with a note) / not applicable → "Save draft" or "Submit" to compute the score.'),
        'audience': T('مدير الجودة والمشرفون والصيادلة.', 'The quality manager, supervisors and pharmacists.'),
        'workflows': [],
        'tour': [
            {'target': 'hr-qa-fridge-link', 'label': T('🌡️ سجل حرارة الثلاجة', '🌡️ Fridge temperature log'),
             'text': T('يفتح سجل الثلاجة: قراءتين يومياً وورقة الشهر للطباعة.', 'Opens the fridge log: two readings a day and the printable month sheet.')},
            {'target': 'hr-qa-new', 'label': T('+', '+'),
             'text': T('الزر العائم يفتح نموذج «مراجعة جديدة».', 'The floating button opens the "New inspection" form.'),
             'when': T('أول ما توصل الفرع للجولة.', 'As soon as you arrive at the branch for the walk-through.'),
             'open_hint': T('في قائمة المراجعات.', 'On the inspections list.'),
             'more': T('الزرار العايم تحت بيفتح نموذج «مراجعة جديدة» فوق القائمة.\n'
                       'استخدمه أول ما تبدأ جولة جودة في الفرع، والمراجعة مش بتتعمل غير لما تضغط «ابدأ المراجعة».',
                       'The floating button opens the "New inspection" form above the list.\n'
                       'Use it when you start a quality walk-through at a branch; nothing is created until you press "Start inspection".'),
         },
            {'target': 'hr-qa-new-form', 'label': T('القالب · الفرع *', 'Template · Branch *'),
             'text': T('اختار قالب المراجعة والفرع. الصيدلي يراجع فرعه بس؛ الأدوار اللي ليها صلاحية كل الفروع (المدير والجودة والمشرف) يختاروا أي فرع.',
                       'Pick the template and branch. A pharmacist inspects their own branch; roles with all-branch access (admin, quality, supervisors) pick any.'),
             'open_hint': _QA_FORM,
             'more': T('• «القالب»: قائمة البنود اللي هتراجعها.\n'
                       '• «الفرع»: حسب دورك يا إما تختار الفرع من القائمة، يا إما بيتحدد فرعك تلقائياً.\n'
                       '«ابدأ المراجعة» بينشئ مسودة ويفتح بنودها على طول.',
                       '• "Template": the list of items you will check.\n'
                       '• "Branch": depending on your role you either pick the branch from the list, or your own branch is set automatically.\n'
                       '"Start inspection" creates a draft and opens its items straight away.'),
         },
            {'target': 'hr-qa-status',
             'label': T('مسودة / الدرجة %', 'Draft / Score %'),
             'when': T('المسودة لسه محتاجة تكملة وإرسال.', 'A draft still needs finishing and submitting.'),
             'text': T('«مسودة» أو الدرجة % بعد الإرسال.',
                                              '"Draft", or the score % once submitted.'),
             'more': T('الدرجة = البنود المطابقة ÷ (المطابقة + المخالفات)، و«لا ينطبق» مش بيتحسب.\n'
                       'اللون: أخضر 90% وأكتر، أصفر من 70%، أحمر أقل من 70%.',
                       'Score = compliant items ÷ (compliant + violations); "Not applicable" is not counted.\n'
                       'Colour: green 90% and above, amber from 70%, red below 70%.')},
            {'target': 'hr-qa-list',
             'label': T('قائمة المراجعات', 'Review list'),
             'when': T('لفتح مراجعة سابقة أو تكملة مسودة.', 'To open an earlier review or finish a draft.'),
             'text': T('المراجعات الأخيرة بالفرع والقالب والمراجِع والتاريخ؛ اضغط مراجعة لفتحها.',
                                              'Recent inspections with branch, template, inspector and date; tap one to open it.'),
             'more': T('آخر المراجعات من الأحدث. اضغط على أي واحدة:\n'
                       '• لو مسودة: تكمّل تعبئة البنود.\n'
                       '• لو مُرسَلة: تشوف النتيجة والملاحظات للعرض بس.',
                       'Latest inspections, newest first. Tap any one:\n'
                       '• If a draft: continue filling the items.\n'
                       '• If submitted: see the result and notes, view only.')},
            {'target': 'hr-qa-start', 'label': T('ابدأ المراجعة', 'Start inspection'),
             'text': T('ينشئ المراجعة «مسودة» ويفتح قائمة البنود.', 'Creates the inspection as "Draft" and opens the checklist.'),
             'open_hint': _QA_FORM},
            {'target': 'hr-qa-card', 'label': T('كارت المراجعة', 'Inspection card'),
             'text': T('الفرع، القالب، المراجِع والتاريخ، والدرجة % (أخضر ≥90، أصفر ≥70، أحمر أقل) أو «مسودة».',
                       'Branch, template, inspector and date, and the score % (green ≥90, amber ≥70, red below) or "Draft".'),
             'when': T('اضغطه تكمّل مسودة أو تشوف مراجعة مُرسَلة.', 'Tap it to continue a draft or view a submitted one.'),
             'open_hint': T('يظهر لو فيه مراجعات سابقة.', 'Shown when there are past inspections.')},
            {'target': 'hr-qa-progress', 'label': T('أُجيب … من …', '… of … answered'),
             'text': T('عدد البنود اللي قيّمتها من الإجمالي، والدرجة بعد الإرسال.', 'How many items you graded out of the total, and the score after submitting.'),
             'open_hint': _QA_OPEN},
            {'target': 'hr-qa-result', 'label': T('مطابق · مخالفة · لا ينطبق', 'Compliant · violation · N/A'),
             'text': T('قيّم كل بند. مع «مخالفة» تظهر خانة «ملاحظة المخالفة...».', 'Grade every item. "Violation" shows a "Violation note..." box.'),
             'when': T('اكتب في الملاحظة اللي شفته بالظبط عشان الفرع يصلّحه.', 'Write exactly what you saw so the branch can fix it.'),
             'open_hint': _QA_OPEN,
             'more': T('اختار نتيجة كل بند وإنت ماشي في الفرع. «مخالفة» بتفتح خانة «ملاحظة المخالفة» — اكتب فيها اللي شفته بالظبط.\n'
                       'فوق هتلاقي عدّاد «أُجيب كذا من كذا» عشان تعرف فاضلك كام بند.',
                       'Pick each item\'s result as you walk the branch. "Violation" opens a "Violation note" box — write exactly what you saw.\n'
                       'At the top an "answered X of Y" counter shows how many items are left.'),
         },
            {'target': 'hr-qa-save',
             'label': T('حفظ كمسودة / ✅ إرسال', 'Save as draft / ✅ Submit'),
             'when': T('بعد الإجابة على البنود؛ «✅ إرسال» يحتاج إجابة واحدة على الأقل.', 'After answering the items; "✅ Submit" needs at least one answer.'),
             'text': T('داخل المراجعة: «حفظ كمسودة» أو «✅ إرسال» لحساب الدرجة.',
                                              'Inside the inspection: "Save draft" or "✅ Submit" to compute the score.'),
             'more': T('• «حفظ كمسودة»: بيحفظ اللي عملته وتقدر تكمّل بعدين.\n'
                       '• «✅ إرسال»: بيحسب الدرجة ويقفل المراجعة — بعده مفيش تعديل.\n'
                       'الإرسال مش متاح غير لما تجاوب على بند واحد على الأقل.',
                       '• "Save draft": saves your work so you can continue later.\n'
                       '• "✅ Submit": computes the score and locks the inspection — no edits after that.\n'
                       'Submit is only available once at least one item is answered.')},
            {'target': 'hr-qa-notes', 'label': T('ملاحظات عامة', 'General notes'),
             'text': T('ملاحظات على الجولة كلها.', 'Notes about the whole walk-through.'),
             'open_hint': _QA_OPEN},
            {'target': 'hr-qa-save-draft', 'label': T('حفظ كمسودة', 'Save draft'),
             'text': T('يحفظ اللي قيّمته وتقدر تكمّل بعدين.', 'Saves what you graded so you can continue later.'),
             'when': T('لو الجولة طويلة أو اتقطعت.', 'When the walk-through is long or interrupted.'),
             'open_hint': _QA_OPEN},
            {'target': 'hr-qa-submit', 'label': T('✅ إرسال', '✅ Submit'),
             'text': T('يقفل المراجعة ويحسب الدرجة = المطابق ÷ (المطابق + المخالفة)؛ «لا ينطبق» مش محسوب.',
                       'Locks the inspection and computes the score = compliant ÷ (compliant + violations); "N/A" does not count.'),
             'warn': T('بعد الإرسال مش ممكن تعدّل. ولازم بند واحد على الأقل متقيّم.', 'No edits after submitting. At least one item must be graded.'),
             'open_hint': _QA_OPEN},
        ],
        'updated': '2026-11-20',
        'change_note': T('زر «+» بقى يظهر بس للي السيرفر يسمح له يبدأ مراجعة · جديد: قالب «تجهيز زيارة هيئة الدواء» وزرار «سجل حرارة الثلاجة» فوق القائمة · اختيار الفرع لأي دور له صلاحية كل الفروع',
                         '«+» now shows only to those the server lets start a visit · New: the "EDA visit readiness" template and a "Fridge temperature log" button above the list · Any role with all-branch access picks the branch'),
    },
    {
        'key': 'hr.qa_fridge',
        'routes': ['/m/qa/fridge'],
        'title': T('سجل حرارة الثلاجة', 'Fridge temperature log'),
        'summary': T('قراءتين يومياً لكل ثلاجة دوا في الفرع (صباحاً قبل 12 الظهر ومساءً قبل 8 بالليل): الدرجة الحالية وأقل وأعلى درجة من آخر قراءة والتوقيع. '
                     'القراءة برة النطاق (2–8 °م افتراضياً) أو الفايتة بتنبّه الفرع، وورقة الشهر بتتطبع زي سجل الهيئة.',
                     'Two readings a day per medicine fridge (morning before 12:00, evening before 20:00): current, lowest and highest since the last reading, and initials. '
                     'An out-of-range (2–8 °C by default) or missed reading alerts the branch, and the month sheet prints like the EDA log.'),
        'audience': T('صيادلة الفرع ومدير الجودة والمشرفين.', 'Branch pharmacists, the quality manager and supervisors.'),
        'workflows': [],
        'tips': [
            T('القراءة مش بتتعدّل ولا تتمسح بعد الحفظ — لو غلطت اكتب التصحيح في ملاحظة القراءة الجاية.',
              'A reading cannot be edited or deleted once saved — if you made a mistake, write the correction in the note of the next reading.'),
            T('ممكن تسجّل قراءة النهارده أو امبارح بس؛ المتأخرة بتظهر «متأخر» في ورقة الشهر.',
              'You can record today or yesterday only; a late one shows "late" on the month sheet.'),
            T('نطاق الحرارة بيتحدد عند تسجيل الثلاجة ومش بيتغيّر من الشاشة.', 'The temperature range is set when the fridge is registered and cannot be changed from the screen.'),
        ],
        'tour': [
            {'target': 'hr-qa-fridge-pick', 'label': T('الفرع · الثلاجة · إضافة', 'Branch · Fridge · Add'),
             'text': T('اختار الثلاجة. لو مش موجودة اكتب اسمها واضغط «إضافة» (النطاق 2–8 °م).',
                       'Pick the fridge. If it is not there, type its name and press "Add" (range 2–8 °C).'),
             'when': T('المدير والجودة والمشرف يختاروا الفرع؛ الصيدلي بيشوف فرعه بس.', 'Admin, quality and supervisors pick the branch; a pharmacist sees their own.')},
            {'target': 'hr-qa-fridge-form', 'label': T('صباحاً/مساءً · الحالية · أقل · أعلى', 'AM/PM · Current · Min · Max'),
             'text': T('الفترة بتتحدد لوحدها حسب الساعة. اكتب الدرجة من الترمومتر وأقل وأعلى من آخر قراءة والتوقيع.',
                       'The slot is picked from the time of day. Enter the thermometer reading, the min and max since the last reading, and initials.'),
             'open_hint': T('اختار ثلاجة الأول.', 'Pick a fridge first.')},
            {'target': 'hr-qa-fridge-save', 'label': T('تسجيل القراءة', 'Record reading'),
             'text': T('يحفظ القراءة مرة واحدة للفترة. لو برة النطاق الفرع بيتنبّه على طول.',
                       'Saves one reading per slot. If it is out of range the branch is alerted at once.'),
             'warn': T('مفيش تعديل بعد الحفظ — راجع الأرقام قبل ما تضغط.', 'No edits after saving — check the numbers before pressing.'),
             'open_hint': T('اختار ثلاجة الأول.', 'Pick a fridge first.')},
            {'target': 'hr-qa-fridge-sheet', 'label': T('ورقة الشهر · 🖨️ طباعة', 'Month sheet · 🖨️ Print'),
             'text': T('كل يوم بقراءتين: ✗ = فايتة، الأحمر = برة النطاق. فوق: نسبة الاكتمال وعدد القراءات برة النطاق.',
                       'Each day with its two readings: ✗ = missed, red = out of range. On top: completeness % and out-of-range count.'),
             'when': T('اطبعها قبل زيارة الهيئة أو آخر كل شهر.', 'Print it before an EDA visit or at the end of each month.')},
        ],
        'updated': '2026-11-20',
        'change_note': T('شاشة جديدة: سجل حرارة الثلاجة وطباعة الشهر.', 'New screen: fridge temperature log and month print.'),
    },
]
