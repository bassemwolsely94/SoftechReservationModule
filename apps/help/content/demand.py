from . import T

# grid wave 2 (2026-12-17): movable columns — same wording as purchasing._COLUMN_DRAG_TIP
_COLUMN_DRAG_TIP = T(
    'اسحب عنوان أي عمود في الجدول لمكان تاني (أو Alt+← / Alt+→ من الكيبورد) — الترتيب بيتحفظ ليك انت بس، و«استعادة الترتيب» يرجّعه للأصل. ملفات Excel بتفضل بترتيبها الثابت.',
    'Drag any column header in a table to a new place (or Alt+← / Alt+→ on the keyboard) — the order is saved for you only, and «استعادة الترتيب» puts it back. Excel files keep their fixed order.')

# Longer explanations ("more") shared by the screen tours and the module tours.
DM_MORE_NEW = T(
    'استخدمه كل مرة عميل يطلب صنف مش قادرين نصرفه دلوقتي (نفد، قليل، مش متخزّن، أو بيسأل على السعر) — حتى لو العميل ماشي.\n'
    '• بيفتح نافذة «تسجيل طلب عميل جديد»: بيانات العميل، الفرع والمصدر والأولوية، والأصناف.\n'
    '• الطلب بيتسجّل «جديد» وبعدها بتتفتح صفحته، ولازم يتعيّن لموظف خلال 10 دقايق.',
    'Use it every time a customer asks for an item we cannot dispense right now (out, low, not stocked, or a price check) — even if the customer is leaving.\n'
    '• It opens the "Record a new customer request" window: customer data, branch, source and priority, and the items.\n'
    '• The request is saved as "New" and its page opens; it must be assigned to an employee within 10 minutes.')
DM_MORE_TABS = T(
    'كل تبويب بيعرض الطلبات اللي في المرحلة دي: جديد، مُعيَّن، متابعة، انتظار المخزون، للمشتريات، بيع ضائع، تم التسليم — و«الكل».\n'
    '• ابدأ بـ «جديد» عشان محدش يتعدى عليه وقت الـ SLA.\n'
    '• جنب البحث فيه فلتر «⚠ SLA تجاوز فقط» للطلبات المتأخرة.',
    'Each tab shows the requests at that stage: new, assigned, follow-up, waiting for stock, to purchasing, lost sale, fulfilled — and "All".\n'
    '• Start with "New" so nothing passes its SLA time.\n'
    '• Next to search there is an "⚠ SLA breached only" filter for late requests.')
DM_MORE_SEARCH = T(
    'اكتب رقم تليفون العميل أو اسمه أو كود PIC أو اسم الصنف.\n'
    '• مفيد لما العميل يتصل يسأل على طلبه، أو قبل ما تسجّل طلب جديد تتأكد إنه مش متسجّل.\n'
    '• جنبه فلترا الأولوية والفرع: علّم أكثر من اختيار في كل واحد (لا شىء معلّم = الكل)، و«مسح» يرجّع كل الفلاتر.',
    'Type the customer\'s phone, name, PIC code or the item name.\n'
    '• Useful when a customer calls about their request, or to check a request is not already recorded before logging a new one.\n'
    '• Next to it are the priority and branch filters: tick several in each (nothing ticked = all), and "Clear" resets them all.')
DM_MORE_TABLE = T(
    'كل صف: رقم الطلب، العميل، الفرع، الأصناف، الحالة، الأولوية، وقت الـ SLA، ومين مسؤول.\n'
    '• اضغط الصف عشان تفتح الطلب وتتابعه.\n'
    '• علّم أكتر من طلب بمربع الاختيار فيظهر شريط تحت الجدول لتعيين جماعي لموظف، أو إرسال للمشتريات، أو إلغاء.',
    'Each row: request number, customer, branch, items, status, priority, SLA time and owner.\n'
    '• Click a row to open the request and follow it.\n'
    '• Tick several requests and a bar appears under the table to assign them to an employee, send them to purchasing, or cancel them.')
DM_MORE_OPEN = T(
    'افتح أي طلب عشان تكمّل الجولة على صفحة تفاصيله (العميل، الأصناف، المتابعات، والسجلات).\n'
    '• لو القائمة فاضية اضغط «إنهاء».',
    'Open any request to continue the tour on its detail page (customer, items, follow-ups and logs).\n'
    '• If the list is empty, press "End".')
DM_MORE_RECOVERY = T(
    'بيفتح «قائمة الاسترداد»: عملاء طلبوا أصناف نفدت والمزامنة لقت إنها رجعت للمخزون.\n'
    '• الرقم الأحمر على الزر هو عدد الفرص المفتوحة.\n'
    '• اتصل بالعميل من هناك وحوّل الطلب لحجز أو سجّل البيعة المستردة.',
    'Opens the "Recovery queue": customers who asked for items that ran out and the sync found back in stock.\n'
    '• The red number on the button is how many opportunities are open.\n'
    '• Contact the customer from there and turn it into a reservation or record the recovered sale.')
DM_MORE_CUSTOMER = T(
    'ابحث عن العميل بالاسم أو الهاتف أو كود PIC عشان بياناته تتملي لوحدها، أو اكتبها يدوي.\n'
    '• رقم الهاتف إجباري: موبايل 11 رقم بيبدأ بـ 01، أو أرضي بكود المحافظة.\n'
    '• من غير رقم صحيح مش هنعرف نبلّغه لما الصنف يرجع.',
    'Search the customer by name, phone or PIC code to fill their data automatically, or type it in.\n'
    '• The phone is required: an 11-digit mobile starting 01, or a landline with its area code.\n'
    '• Without a valid number we cannot tell them when the item is back.')
DM_MORE_DETAILS = T(
    '• «الفرع» (إجباري): الفرع اللي العميل طلب منه.\n'
    '• «مصدر الطلب»: حضر للفرع، اتصال، واتساب، تطبيق توصيل، موقع، مركز الاتصالات.\n'
    '• «الأولوية»: منخفض، عادي، عالٍ، عاجل، أو «مزمن 💊».',
    '• "Branch" (required): the branch the customer asked at.\n'
    '• "Request source": walk-in, call, WhatsApp, delivery app, website, call center.\n'
    '• "Priority": low, normal, high, urgent, or "chronic 💊".')
DM_MORE_ITEMS = T(
    'ابحث بالاسم أو الكود أو الباركود (القارئ شغال) وضيف كل صنف بكميته.\n'
    '• لو الصنف مش في الكتالوج: «+ إضافة صنف غير مكوَّد (يدوي)» واكتب اسمه وسعر تقديري (مش من SOFTECH).\n'
    '• لو ظهر بديل بنفس المادة الفعّالة ممكن تعرضه على العميل — القرار للصيدلي، مفيش استبدال تلقائي.',
    'Search by name, code or barcode (the scanner works) and add each item with its quantity.\n'
    '• If the item is not in the catalog: "+ Add an uncoded item (manual)" and type its name and an estimated price (not from SOFTECH).\n'
    '• If an alternative with the same active ingredient shows, you may offer it — the pharmacist decides; there is no automatic substitution.')
DM_MORE_SUBMIT = T(
    'بيحفظ الطلب «جديد» ويفتح صفحة تفاصيله على طول.\n'
    '• الزر مقفول لحد ما تضيف صنف واحد على الأقل.\n'
    '• بعد الحفظ النظام بيدوّر على العميل في الـ ERP تلقائياً.',
    'Saves the request as "New" and opens its detail page straight away.\n'
    '• The button stays disabled until you add at least one item.\n'
    '• After saving, the system looks the customer up in the ERP automatically.')
DM_MORE_DHEADER = T(
    'رقم الطلب وحالته وأولويته، و«⚠ SLA تجاوز» لو اتأخر.\n'
    '• تحتهم اسم العميل والفرع من إمتى، وجنبهم عدّاد الـ SLA: أخضر لسه فيه وقت، أصفر قرب يخلص، أحمر اتعدّى.',
    'The request number, status and priority, and "⚠ SLA breached" if it is late.\n'
    '• Below them the customer, branch and how long ago, and next to them the SLA timer: green has time, amber is nearly out, red has passed.')
DM_MORE_DTABS = T(
    '• «📋 التفاصيل»: بيانات العميل وربطه بـ SOFTECH وتفاصيل الطلب.\n'
    '• «💊 الأصناف»: الكميات والمخزون في الفرع والبدائل.\n'
    '• «🔔 المتابعات»: مهام تواصل مجدولة بتاريخ.\n'
    '• «💬 السجلات»: ملاحظات واتصالات وتغييرات الحالة.',
    '• "📋 Details": customer data, SOFTECH link and request details.\n'
    '• "💊 Items": quantities, branch stock and alternatives.\n'
    '• "🔔 Follow-ups": scheduled contact tasks with a date.\n'
    '• "💬 Logs": notes, calls and status changes.')
DM_MORE_DCONTENT = T(
    'هنا محتوى التبويب اللي فاتحه.\n'
    '• في «المتابعات» تقدر تجدول تذكير بالتواصل الجاي وتقفله بملاحظة لما تنفّذه.\n'
    '• في «السجلات» اكتب ملاحظة أو سجل اتصال وابعته بـ Ctrl+Enter.',
    'This is the content of the open tab.\n'
    '• In "Follow-ups" you can schedule a reminder for the next contact and close it with a note when done.\n'
    '• In "Logs" write a note or a call log and send it with Ctrl+Enter.')
DM_MORE_DACTIONS = T(
    'الأزرار بتتغيّر حسب المرحلة والصلاحية:\n'
    '• «👤 تعيين» (للطلب الجديد) تختار الموظف المسؤول.\n'
    '• «📞 تواصلت مع العميل»، «⏳ ينتظر المخزون»، «تم التوريد»، «بيع ضائع» بسبب إجباري، و«إلغاء الطلب».\n'
    '• «بحث في ERP» يربط العميل بكوده في SOFTECH. كل تغيير حالة بيتسجّل في السجلات.',
    'The buttons change with the stage and your permission:\n'
    '• "👤 Assign" (for a new request) picks the responsible employee.\n'
    '• "📞 Contacted the customer", "⏳ Waiting for stock", "Supplied", "Lost sale" with a required reason, and "Cancel request".\n'
    '• "Search ERP" links the customer to their SOFTECH code. Every status change is recorded in the logs.')
DM_MORE_CONTACT = T(
    'بعد ما تكلّم العميل، اضغطه واكتب نتيجة المكالمة ثم «تأكيد».\n'
    '• الطلب بيتنقل لـ «متابعة» والملاحظة بتتسجّل في السجلات.\n'
    '• بيظهر بعد التعيين — الطلب «الجديد» لازم يتعيّن الأول.',
    'After calling the customer, press it, write the call outcome, then "Confirm".\n'
    '• The request moves to "Follow-up" and the note is saved in the logs.\n'
    '• It shows after assignment — a "New" request must be assigned first.')
DM_MORE_FULFILL = T(
    'لما العميل ياخد الصنف فعلاً: اضغطه، اكتب رقم الفاتورة (اختياري) و«تأكيد».\n'
    '• الطلب بيقفل «تم التسليم» والأصناف اللي لسه مستنية بتتعلّم مُسلَّمة.\n'
    '• مرحلة نهائية، ومحتاج صلاحية الإنهاء. مش بيكتب في SOFTECH.',
    'When the customer actually gets the item: press it, enter the invoice number (optional) and "Confirm".\n'
    '• The request closes as "Fulfilled" and the still-pending items are marked fulfilled.\n'
    '• A final stage that needs the finalize permission. It does not write to SOFTECH.')
DB_MORE_DAYS = T(
    'كل الأرقام والقوائم تحت بتتحسب على الفترة دي.\n'
    '• 7 أو 14 يوم للمتابعة الأسبوعية، 30 لـ 90 يوم لقرارات الشراء.',
    'All figures and lists below are calculated over this period.\n'
    '• 7 or 14 days for weekly follow-up, 30 to 90 days for purchasing decisions.')
DB_MORE_NEW = T(
    'بيوديك لشاشة الطلب الضائع عشان تسجّل طلب عميل من هناك بـ «+ تسجيل طلب جديد».\n'
    '• اللوحة نفسها للتحليل بس.',
    'Takes you to the lost-demand screen to record a customer request there with "+ Log new request".\n'
    '• The dashboard itself is for analysis only.')
DB_MORE_KPIS = T(
    '• إجمالي الطلبات، ونسبة «تم التوريد»، و«بيع ضائع» ونسبته، و«قيمة مؤكدة ضائعة».\n'
    '• الصف التاني: النشط دلوقتي، الإيراد المُسترَد، المتابعات المتأخرة، وفرص الاسترداد المفتوحة.\n'
    'المتابعات المتأخرة والفرص المفتوحة هي شغلك النهارده.',
    '• Total requests, the "Fulfilled" rate, "Lost sales" and their share, and "Confirmed lost value".\n'
    '• Second row: active now, recovered revenue, overdue follow-ups and open recovery opportunities.\n'
    'Overdue follow-ups and open opportunities are today\'s work.')
DB_MORE_TOP = T(
    'قائمتين: الأصناف اللي اتسجلت أكتر كبيع ضائع، والأصناف الأكتر طلباً بكل الحالات.\n'
    '• الصنف اللي متكرر هنا مرشّح يتراجع رصيده الأدنى أو يتضاف للأوردر مع المشتريات.',
    'Two lists: the items most recorded as lost sales, and the most requested items in all statuses.\n'
    '• An item that repeats here is a candidate to review its minimum stock or add to the order with purchasing.')
DB_MORE_CHRONIC = T(
    '• «نقص مزمن»: صنف بيتطلب كتير ومش بيتوفّر — يتضاف للأوردر الدوري أو طلب تحويل.\n'
    '• «أصناف متوقفة مع طلب نشط»: اقفل الطلبات دي أو بلّغ العملاء إن الصنف مش متاح.',
    '• "Chronic shortage": an item asked for often and not supplied — add it to the periodic order or request a transfer.\n'
    '• "Discontinued items with active requests": close those requests or tell customers the item is unavailable.')
DB_MORE_SUGG = T(
    'أصناف طلبها عملاء حقيقيون (مفتوحة + ضائعة) مرتّبة بالقيمة الضائعة المؤكدة.\n'
    '• «⬇ تصدير CSV» بينزّل القائمة.\n'
    '• «📦 إرسال للمشتريات» بيبعتها اقتراحات شراء للوحة المشتريات — المشتريات هي اللي بتقرر تطلب ولا لأ.',
    'Items real customers asked for (open + lost), sorted by confirmed lost value.\n'
    '• "⬇ Export CSV" downloads the list.\n'
    '• "📦 Send to purchasing" sends them as purchase suggestions to the purchasing board — purchasing decides whether to order.')
RC_MORE_HEADER = T(
    'الشاشة دي شغل يومي للكول سنتر والصيادلة: كل صف عميل صنفه رجع للمخزون.\n'
    '• بتتحدث لوحدها بعد المزامنة.\n'
    '• الهدف: تكلّم العميل بسرعة وترجّع البيعة.',
    'This screen is daily work for the call center and pharmacists: each row is a customer whose item is back in stock.\n'
    '• It updates by itself after the sync.\n'
    '• The goal: contact the customer quickly and win the sale back.')
RC_MORE_KPIS = T(
    '• «إيراد مُسترَد (30 يوم)» وعدد البيعات المستردة.\n'
    '• «معدل الاسترداد» من الأصناف اللي رجعت للمخزون.\n'
    '• «فرص مفتوحة» و«قيمة الفرص المفتوحة»: اللي لسه مستني تواصل.',
    '• "Recovered revenue (30 days)" and the number of recovered sales.\n'
    '• "Recovery rate" of items that came back in stock.\n'
    '• "Open opportunities" and "Open opportunity value": what is still waiting for contact.')
RC_MORE_QUEUE = T(
    'كل صف: العميل وتليفونه ورقم الطلب، الصنف والكمية، الفرع، المخزون المتاح، القيمة، وأيام الانتظار.\n'
    '• ابدأ بأعلى قيمة والأقدم.\n'
    '• «🔕» لو العميل مش عايز يتابع الصنف، و«🚫» لاستبعاد صنف مش فرصة حقيقية (للي عنده صلاحية الاعتماد).',
    'Each row: the customer, phone and request number, the item and quantity, branch, available stock, value and days waiting.\n'
    '• Start with the highest value and the oldest.\n'
    '• "🔕" if the customer no longer wants the item, and "🚫" to exclude an item that is not a real opportunity (for those with approval permission).')
RC_MORE_WA = T(
    'بيفتح محادثة واتساب مع العميل في تبويب جديد، وفي نفس الوقت بيسجّل إنك تواصلت معاه.\n'
    '• بيظهر بس لو للعميل رقم صالح.',
    'Opens a WhatsApp chat with the customer in a new tab and records at the same time that you contacted them.\n'
    '• Shown only when the customer has a valid number.')
RC_MORE_RESERVE = T(
    'لو العميل عايز الصنف: بيعمل حجز باسم العميل للصنف ده ويفتح صفحة الحجز على طول.\n'
    '• بيظهر ويشتغل بس لو عندك صلاحية إنشاء الحجوزات (السيرفر بيتحقق).\n'
    '• بعدها الحجز بيمشي في موديول الحجوزات العادي.',
    'If the customer wants the item: creates a reservation for them for this item and opens the reservation page.\n'
    '• Shown and allowed only with reservation-create permission (the server checks).\n'
    '• From then on it follows the normal reservations module.')
RC_MORE_RECOVER = T(
    'لما العميل يشتري فعلاً: بيفتح «💰 تأكيد استرداد البيعة» بقيمة مقترحة (السعر المجمّد × الكمية).\n'
    '• عدّل القيمة عشان تطابق الفاتورة الفعلية ثم «تأكيد الاسترداد».\n'
    '• الصنف بيتعلّم «تم الاسترداد» ويتحسب في الإيراد المسترد ويختفي من القائمة.',
    'When the customer actually buys: opens "💰 Confirm sale recovery" with a suggested value (frozen price × quantity).\n'
    '• Adjust the value to match the real invoice, then "Confirm recovery".\n'
    '• The item is marked "Recovered", counts in recovered revenue and leaves the list.')
MB_MORE_FILTERS = T(
    'شرائح الحالة: «جديد» (الافتراضي)، الكل، متابعة، انتظار مخزون، تم التسليم، ضائعة.\n'
    '• ابدأ بـ «جديد» — دي اللي محتاجة حد يمسكها.',
    'Status chips: "New" (the default), all, follow-up, waiting for stock, fulfilled, lost.\n'
    '• Start with "New" — those need someone to take them.')
MB_MORE_CARD = T(
    'الكارت فيه رقم الطلب والحالة، و«SLA» بالأحمر لو الطلب اتأخر.\n'
    '• اضغطه يفتح التفاصيل: الاتصال بالعميل والأصناف والملاحظات.',
    'The card shows the request number and status, and a red "SLA" if the request is late.\n'
    '• Tap it to open the details: call the customer, the items and the notes.')
MB_MORE_NEW = T(
    'بيفتح نموذج سريع لتسجيل الطلب قدام العميل على الكاونتر.\n'
    '• الهاتف إجباري، والأصناف من البحث أو مكتوبة يدوي.',
    'Opens a quick form to record the request in front of the customer at the counter.\n'
    '• The phone is required; items come from search or are typed in.')
MB_MORE_CUSTOMER = T(
    '«رقم الهاتف» إجباري و«الاسم» اختياري.\n'
    '• الرقم ده اللي هنكلّم عليه العميل لما الصنف يرجع، فاتأكد منه.',
    '"Phone number" is required and "Name" is optional.\n'
    '• This is the number we call when the item is back, so double-check it.')
MB_MORE_ITEMS = T(
    'ابحث عن الصنف أو امسح الباركود وضيفه، أو اكتب اسم صنف غير مكوَّد واضغط «إضافة».\n'
    '• لازم صنف واحد على الأقل.',
    'Search or scan the item and add it, or type an uncoded item name and press "Add".\n'
    '• At least one item is required.')
MB_MORE_DETAILS = T(
    '• الفرع بيتحط فرعك تلقائياً (بعض الأدوار تقدر تختار فرع تاني).\n'
    '• اختار الأولوية والمصدر بالضغط، وضيف ملاحظات لو فيه تفاصيل.',
    '• The branch is set to yours automatically (some roles can pick another).\n'
    '• Tap to choose the priority and the source, and add notes if there are details.')
MB_MORE_SUBMIT = T(
    'بيسجّل الطلب ويفتح صفحته.\n'
    '• لو النت قاطع الطلب بيتحفظ على الجهاز ويتبعت لوحده لما النت يرجع، وبترجع للقائمة.\n'
    '• «إلغاء» يرجعك من غير حفظ.',
    'Records the request and opens its page.\n'
    '• If offline, the request is kept on the device and sent automatically when the connection returns, and you go back to the list.\n'
    '• "Cancel" goes back without saving.')
MD_MORE_HEADER = T(
    'رقم الطلب وحالته، و«SLA» بالأحمر لو اتأخر.\n'
    '• تغيير المراحل المتقدمة (تعيين، تم التوريد، بيع ضائع) بيتعمل من شاشة الكمبيوتر.',
    'The request number and status, and a red "SLA" if it is late.\n'
    '• Advanced stage changes (assign, supplied, lost sale) are done on the desktop screen.')
MD_MORE_CALL = T(
    'بيفتح الاتصال برقم العميل من الموبايل على طول.\n'
    '• بعد المكالمة اكتب النتيجة في «💬 الملاحظات» تحت عشان الكل يشوفها.',
    'Starts a call to the customer\'s number straight from the phone.\n'
    '• After the call, write the outcome in "💬 Notes" below so everyone sees it.')

MODULE = {
    'key': 'demand', 'group': 'operations', 'icon': '🔍',
    'brief': T('أي طلب عميل ما اتلبّاش يتسجّل هنا، علشان نجيب الصنف ونرجع للعميل بدل ما نخسره.',
               'Every unmet customer request is logged here, so we get the item and call the customer back instead of losing them.'),
    'title': T('الطلب الضائع (طلبات العملاء غير المُلبّاة)', 'Lost demand (unmet customer requests)'),
    'summary': T(
        'كل مرة يطلب عميل صنفاً ولا نستطيع صرفه (نفد، منخفض، غير مُخزَّن، أو استفسار سعر) نسجّله هنا بدل أن ينصرف بصمت. '
        'الهدف ثلاثي: (1) نتابع العميل حتى نوفّر له الصنف أو بديلاً، (2) لما يرجع الصنف للمخزون نتواصل معه ونسترد البيعة، '
        '(3) نعطي المشتريات إشارة حقيقية عن الأصناف المطلوبة. لكل طلب زمن استجابة (SLA): يجب تعيينه لموظف خلال 10 دقائق '
        'والتواصل مع العميل خلال 20 دقيقة من التعيين، وإلا يصل تنبيه تصعيد.',
        'Every time a customer asks for an item we cannot dispense (out of stock, low, not stocked, or a price check) we record '
        'it here instead of letting them leave silently. Three goals: (1) follow the customer until we get the item or an '
        'alternative, (2) when the item is back in stock, contact them and recover the sale, (3) give purchasing a real signal '
        'of what customers want. Each request has a response time (SLA): it must be assigned within 10 minutes and the customer '
        'contacted within 20 minutes of assignment, otherwise an escalation alert is sent.'),
    'workflows': [
        {
            'title': T('مراحل الطلب', 'Request stages'),
            'model': 'demand.DemandRecord', 'field': 'status',
            'transitions': 'apps.demand.service.VALID_TRANSITIONS',
            'intro': T('تبدأ «جديد» ثم تُعيَّن لموظف، ومنها تتفرع حسب ما يحتاجه الصنف حتى تنتهي «تم التسليم» أو «بيع ضائع» أو «ملغي».',
                       'Starts "New", is assigned to an employee, then branches by what the item needs until it ends "Fulfilled", "Lost" or "Cancelled".'),
            'states': [
                {'key': 'new', 'label': T('جديد — لم يُعالَج', 'New — not handled'),
                 'desc': T('سُجّل الطلب ولم يستلمه أحد. عيّنه لموظف خلال 10 دقائق.', 'Recorded but nobody took it. Assign it within 10 minutes.'),
                 'next': ['assigned', 'cancelled']},
                {'key': 'assigned', 'label': T('مُعيَّن — جارٍ المتابعة', 'Assigned — in progress'),
                 'desc': T('موظف مسؤول عنه الآن. تواصل مع العميل خلال 20 دقيقة وحدد الخطوة التالية.',
                           'An employee owns it. Contact the customer within 20 minutes and choose the next step.'),
                 'next': ['follow_up', 'stock_eta', 'transfer_suggested', 'purchasing_flagged', 'fulfilled', 'lost', 'cancelled']},
                {'key': 'follow_up', 'label': T('متابعة — في الانتظار', 'Follow-up — waiting'),
                 'desc': T('تم التواصل وننتظر شيئاً (رد العميل، موعد…). جدولة متابعة تذكّرك.',
                           'Contacted and waiting for something (customer reply, a date…). Schedule a follow-up to remind you.'),
                 'next': ['follow_up', 'stock_eta', 'transfer_suggested', 'purchasing_flagged', 'fulfilled', 'lost', 'cancelled']},
                {'key': 'stock_eta', 'label': T('في انتظار المخزون', 'Waiting for stock'),
                 'desc': T('الصنف قادم (طلبية أو توريد) والعميل ينتظر.', 'The item is coming (order or supply) and the customer is waiting.'),
                 'next': ['follow_up', 'fulfilled', 'lost', 'cancelled']},
                {'key': 'transfer_suggested', 'label': T('تم اقتراح تحويل', 'Transfer suggested'),
                 'desc': T('الصنف متوفر بفرع آخر وتم اقتراح تحويله.', 'The item is at another branch and a transfer was suggested.'),
                 'next': ['follow_up', 'fulfilled', 'lost', 'cancelled']},
                {'key': 'purchasing_flagged', 'label': T('مُرسَل للمشتريات', 'Sent to purchasing'),
                 'desc': T('غير متوفر في الشبكة؛ أُبلغت المشتريات لتوفيره.', 'Not in the network; purchasing was asked to source it.'),
                 'next': ['follow_up', 'stock_eta', 'fulfilled', 'lost', 'cancelled']},
                {'key': 'fulfilled', 'label': T('تم التسليم', 'Fulfilled'),
                 'desc': T('العميل حصل على الصنف (يمكن ذكر رقم الفاتورة). مرحلة نهائية.', 'The customer got the item (invoice number optional). Final.')},
                {'key': 'lost', 'label': T('مبيعة ضائعة', 'Lost sale'),
                 'desc': T('العميل لن يشتري منا — اختر السبب (لا يوجد مخزون، تأخر، اشترى من مكان آخر، صنف متوقف، لا رد، رفض السعر…). مرحلة نهائية.',
                           'The customer will not buy from us — choose the reason (no stock, delay, bought elsewhere, discontinued, no answer, price refused…). Final.')},
                {'key': 'cancelled', 'label': T('ملغي', 'Cancelled'),
                 'desc': T('سُجّل بالخطأ أو لم يعد مطلوباً. مرحلة نهائية.', 'Recorded by mistake or no longer needed. Final.')},
            ],
        },
        {
            'title': T('حالة كل صنف داخل الطلب', 'Status of each item in a request'),
            'model': 'demand.DemandItem', 'field': 'item_status',
            'intro': T('الطلب قد يحتوي عدة أصناف؛ كل صنف له حالته، ومنها حلقة «الاسترداد» عند عودة الصنف للمخزون.',
                       'A request may hold several items; each has its own status, including the "recovery" loop when the item is back in stock.'),
            'states': [
                {'key': 'pending', 'label': T('قيد الانتظار', 'Pending'), 'desc': T('لم يُتخذ إجراء بعد.', 'No action yet.')},
                {'key': 'sourcing', 'label': T('جارٍ التوفير', 'Sourcing'), 'desc': T('جاري توفيره بتحويل أو شراء.', 'Being sourced by transfer or purchase.')},
                {'key': 'available_again', 'label': T('عاد للمخزون', 'Back in stock'),
                 'desc': T('اكتشفت المزامنة أن الصنف عاد للمخزون — يظهر العميل في «قائمة الاسترداد» للتواصل معه.',
                           'The sync found the item is back in stock — the customer appears in the "Recovery queue" to be contacted.')},
                {'key': 'recovered', 'label': T('تم الاسترداد', 'Recovered'),
                 'desc': T('العميل رجع واشترى — البيعة استُردت وتُحسب في إيراد الاسترداد.', 'The customer came back and bought — counted as recovered revenue.')},
                {'key': 'fulfilled', 'label': T('تم التسليم', 'Fulfilled'), 'desc': T('صُرف الصنف.', 'Dispensed.')},
                {'key': 'lost', 'label': T('ضاعت المبيعة', 'Lost'), 'desc': T('لن يُصرف.', 'Will not be dispensed.')},
                {'key': 'cancelled', 'label': T('ملغي', 'Cancelled'), 'desc': T('أُلغي هذا الصنف.', 'This item was cancelled.')},
            ],
        },
    ],
    'flows': [
        {
            'key': 'lifecycle',
            'title': T('دورة الطلب الضائع', 'A missed request, start to finish'),
            'summary': T('تسجيل طلب لصنف مش موجود، ومتابعته لحد ما العميل ياخده.',
                         'Logging a request for an item we do not have, and following it until the customer gets it.'),
            'roles': ['admin', 'call_center', 'pharmacist', 'salesperson', 'supervisor'],
            'steps': [
                {'target': 'nav-demand', 'nav': '/demand',
                 'text': T('«العمليات» ← «الطلب الضائع».',
                           '"Operations" → "Missed demand".'),
             'more': T('هنا بنسجّل كل طلب عميل ما قدرناش نلبّيه بدل ما يمشي ساكت.\n'
                           '• الرحلة: تسجيل ← تعيين لموظف خلال 10 دقايق ← تواصل مع العميل خلال 20 دقيقة ← توفير الصنف أو بديل ← «تم التسليم» أو «بيع ضائع».\n'
                           '• لما الصنف يرجع للمخزون العميل بيظهر في «قائمة الاسترداد»، والطلبات المتكررة بتوصل للمشتريات كإشارة.',
                           'Here we record every customer request we could not meet, instead of letting the customer leave silently.\n'
                           '• The journey: record → assign to an employee within 10 minutes → contact the customer within 20 minutes → get the item or an alternative → "Fulfilled" or "Lost sale".\n'
                           '• When the item is back in stock the customer appears in the "Recovery queue", and repeated requests reach purchasing as a signal.')},
                {'target': 'demand-list-tabs', 'route': '/demand',
                 'text': T('كل طلب بيمشي في المراحل دي لحد ما يتقفل.',
                           'Every request moves through these stages until closed.'),
             'more': DM_MORE_TABS},
                {'target': 'demand-list-new', 'route': '/demand',
                 'text': T('اضغط «+ تسجيل طلب جديد» وبعدين «التالي».',
                           'Click "+ Log new request", then "Next".'),
                 'more': T(
                     'استخدمه كل مرة عميل يطلب صنف مش قادرين نصرفه دلوقتي (نفد، قليل، مش متخزّن، أو بيسأل على السعر) — حتى لو العميل ماشي.\n• بيفتح نافذة «تسجيل طلب عميل جديد»: بيانات العميل، الفرع والمصدر والأولوية، والأصناف.\n• الطلب بيتسجّل «جديد» وبعدها بتتفتح صفحته، ولازم يتعيّن لموظف خلال 10 دقايق.',
                     'Use it every time a customer asks for an item we cannot dispense right now (out, low, not stocked, or a price check) — even if the customer is leaving.\n• It opens the "Record a new customer request" window: customer data, branch, source and priority, and the items.\n• The request is saved as "New" and its page opens; it must be assigned to an employee within 10 minutes.')},
                {'target': 'demand-list-create-customer', 'route': '/demand',
                 'text': T('رقم واسم العميل — عشان نبلّغه لما الصنف يوصل.',
                           'The customer\'s phone and name — so we can tell them when it arrives.'),
             'more': DM_MORE_CUSTOMER},
                {'target': 'demand-new-details', 'route': '/demand',
                 'text': T('الفرع ومصدر الطلب والأولوية.',
                           'Branch, request source and priority.'),
                 'more': T(
                     '• «الفرع» (إجباري): الفرع اللي العميل طلب منه.\n• «مصدر الطلب»: حضر للفرع، اتصال، واتساب، تطبيق توصيل، موقع، مركز الاتصالات.\n• «الأولوية»: منخفض، عادي، عالٍ، عاجل، أو «مزمن 💊».',
                     '• "Branch" (required): the branch the customer asked at.\n• "Request source": walk-in, call, WhatsApp, delivery app, website, call center.\n• "Priority": low, normal, high, urgent, or "chronic 💊".')},
                {'target': 'demand-list-create-items', 'route': '/demand',
                 'text': T('الأصناف المطلوبة (ولو مش في الكتالوج اكتبها يدوي).',
                           'The requested items (type them in if not in the catalog).')},
                {'target': 'demand-list-create-submit', 'route': '/demand',
                 'text': T('«📋 تسجيل الطلب». (في الجولة مش هنسجّل — اقفل النافذة.)',
                           '"📋 Log request". (In this tour we will not save — close the window.)'),
             'more': DM_MORE_SUBMIT},
                {'target': 'demand-list-table', 'route': '/demand', 'wait': '/demand/:id',
                 'text': T('افتح أي طلب عشان نشوف المتابعة. لو القائمة فاضية اضغط «إنهاء».',
                           'Open any request to see the follow-up. If the list is empty, press "End".'),
             'more': DM_MORE_OPEN},
                {'target': 'demand-detail-header', 'route': '/demand/:id',
                 'text': T('رقم الطلب وحالته وأولويته.',
                           'The request number, status and priority.'),
             'more': DM_MORE_DHEADER},
                {'target': 'demand-detail-contact', 'route': '/demand/:id',
                 'text': T('«📞 تواصلت مع العميل» وسجّل النتيجة.',
                           '"📞 Contacted the customer" and record the outcome.'),
             'more': DM_MORE_CONTACT},
                {'target': 'demand-detail-fulfill', 'route': '/demand/:id',
                 'text': T('«تم التوريد» لما العميل ياخد الصنف — بيقفل الطلب «تم التسليم».',
                           '"Supplied" when the customer gets the item — closes the request as "Fulfilled".'),
             'more': DM_MORE_FULFILL},
            ],
        },
        {
            'key': 'mobile',
            'title': T('الطلب الضائع من الموبايل', 'Missed demand on mobile'),
            'summary': T('تسجيل طلب ومتابعته من الموبايل.',
                         'Logging and following a request on mobile.'),
            'roles': ['admin', 'call_center', 'pharmacist', 'salesperson', 'supervisor', 'quality_manager'],
            'mobile': True,
            'steps': [
                {'target': 'mshell-tabs',
                 'text': T('الشاشات في الشريط اللي تحت. اللي مش ظاهر تلاقيه في «المزيد».',
                           'Screens are in the bottom bar. Anything not shown is under "More".'),
             'more': T('شاشات الموبايل في الشريط اللي تحت؛ لو «الطلب الضائع» مش ظاهر هتلاقيه في «المزيد».\n'
                           '• الموبايل للتسجيل السريع قدام العميل والمتابعة؛ تغيير المراحل المتقدمة من الكمبيوتر.',
                           'Mobile screens are in the bottom bar; if "Lost demand" is not shown, it is under "More".\n'
                           '• The phone is for quick recording in front of the customer and follow-up; advanced stage changes are on the desktop.')},
                {'target': 'demand-mobile-list-filters', 'route': '/m/demand',
                 'text': T('فلتر الحالة.',
                           'Status filter.'),
             'more': MB_MORE_FILTERS},
                {'target': 'demand-mobile-list-new', 'route': '/m/demand', 'wait': '/m/demand/new',
                 'text': T('زر «+» لطلب جديد.',
                           'The "+" button for a new request.'),
             'more': MB_MORE_NEW},
                {'target': 'demand-mobile-new-customer', 'route': '/m/demand/new',
                 'text': T('رقم واسم العميل.',
                           'The customer\'s phone and name.'),
             'more': MB_MORE_CUSTOMER},
                {'target': 'demand-mobile-new-items', 'route': '/m/demand/new',
                 'text': T('الأصناف المطلوبة.',
                           'The requested items.'),
             'more': MB_MORE_ITEMS},
                {'target': 'demand-mobile-new-details', 'route': '/m/demand/new',
                 'text': T('الفرع والأولوية والمصدر.',
                           'Branch, priority and source.'),
             'more': MB_MORE_DETAILS},
                {'target': 'demand-mobile-new-submit', 'route': '/m/demand/new',
                 'text': T('«✅ تسجيل الطلب». (في الجولة مش هنسجّل.)',
                           '"✅ Log request". (In this tour we will not save.)'),
             'more': MB_MORE_SUBMIT},
                {'target': 'demand-mobile-list-card', 'route': '/m/demand', 'wait': '/m/demand/:id',
                 'text': T('افتح أي طلب. لو القائمة فاضية اضغط «إنهاء».',
                           'Open any request. If the list is empty, press "End".'),
             'more': MB_MORE_CARD},
                {'target': 'demand-mobile-detail-header', 'route': '/m/demand/:id',
                 'text': T('رقم الطلب وحالته.',
                           'The request number and status.'),
             'more': MD_MORE_HEADER},
                {'target': 'demand-mobile-detail-call', 'route': '/m/demand/:id',
                 'text': T('اتصل بالعميل.',
                           'Call the customer.'),
             'more': MD_MORE_CALL},
            ],
        },
    ],
    'journeys': [
        {'key': 'capture', 'shell': 'desktop',
         'title': T('تسجيل طلب ضائع ومتابعته', 'Record and follow a lost request'),
         'summary': T('من عميل طلب صنف مش موجود، لحد ما الطلب يتقفل «تم التوريد» أو «بيع ضائع».',
                      'From a customer asking for an item we lack, until the request closes as "Fulfilled" or "Lost sale".'),
         'steps': [
            {'screen': 'demand.list', 'target': 'demand-list-new', 'perm': 'demand',
             'label': T('+ تسجيل طلب جديد', '+ Record new request'),
             'text': T('العميل طلب صنف مش عندنا؟ ابدأ طلب جديد.', 'Customer asked for an item we lack? Start a new request.')},
            {'screen': 'demand.list', 'target': 'demand-list-create-customer', 'perm': 'demand',
             'label': T('هوية العميل', 'Customer identity'),
             'text': T('ابحث عن العميل أو اكتب هاتفه واسمه.', 'Find the customer or type their phone and name.'),
             'warn': T('اقرأ الرقم على العميل — ده اللي هنكلّمه عليه.', 'Read the number back — it is the one we will call.')},
            {'screen': 'demand.list', 'target': 'demand-list-create-items', 'perm': 'demand',
             'label': T('الأصناف المطلوبة *', 'Requested items *'),
             'text': T('أضف كل صنف طلبه وكميته.', 'Add every item asked for and its quantity.')},
            {'screen': 'demand.list', 'target': 'demand-list-create-submit', 'perm': 'demand',
             'label': T('📋 تسجيل الطلب', '📋 Record request'),
             'text': T('احفظ. الطلب يتفتح بحالة «جديد».', 'Save. The request opens as "New".')},
            {'screen': 'demand.detail', 'target': 'demand-detail-assign', 'perm': 'demand',
             'label': T('👤 تعيين', '👤 Assign'),
             'text': T('عيّن الطلب لموظف أو لنفسك خلال 10 دقائق.', 'Assign it to an employee or yourself within 10 minutes.'),
             'open_hint': T('افتح أي طلب «جديد» من القائمة.', 'Open any "New" request from the list.')},
            {'screen': 'demand.detail', 'target': 'demand-detail-contact', 'perm': 'demand',
             'label': T('📞 تواصلت مع العميل', '📞 Contacted customer'),
             'text': T('كلّم العميل خلال 20 دقيقة وسجّل النتيجة.', 'Call the customer within 20 minutes and record the outcome.'),
             'open_hint': T('افتح أي طلب مُعيَّن من القائمة.', 'Open any assigned request from the list.')},
            {'screen': 'demand.detail', 'target': 'demand-detail-followup-add', 'perm': 'demand',
             'label': T('+ إضافة متابعة', '+ Add follow-up'),
             'text': T('جدول ميعاد المتابعة الجاية عشان ماتنساش.', 'Schedule the next follow-up so it is not forgotten.'),
             'open_hint': T('افتح أي طلب ثم تبويب «المتابعات».', 'Open any request, then the "Follow-ups" tab.')},
            {'screen': 'demand.detail', 'target': 'demand-detail-fulfill', 'perm': 'demand',
             'label': T('تم التوريد', 'Fulfilled'),
             'text': T('العميل استلم؟ اقفل الطلب «تم التسليم».', 'Customer received it? Close the request as "Fulfilled".'),
             'warn': T('نهائي — بعد الاستلام الفعلي بس.', 'Final — only after the real handover.'),
             'open_hint': T('افتح أي طلب مُعيَّن من القائمة.', 'Open any assigned request from the list.')},
            {'screen': 'demand.detail', 'target': 'demand-detail-lost', 'perm': 'demand',
             'label': T('بيع ضائع', 'Lost sale'),
             'text': T('لو مش هيتوفر أو العميل اشترى من برّه: «بيع ضائع» مع السبب.', 'If it will not come or the customer bought elsewhere: "Lost sale" with the reason.'),
             'warn': T('نهائي، والسبب بيروح لتقارير المشتريات.', 'Final, and the reason goes to purchasing reports.'),
             'open_hint': T('افتح أي طلب مُعيَّن من القائمة.', 'Open any assigned request from the list.')},
         ]},
        {'key': 'recovery', 'shell': 'desktop',
         'title': T('استرداد البيعة لما الصنف يرجع', 'Recover the sale when the item is back'),
         'summary': T('الصنف رجع للمخزون؟ كلّم العميل وحوّله لحجز أو سجّل البيعة المستردة.',
                      'The item is back in stock? Contact the customer and turn it into a reservation or record the recovered sale.'),
         'steps': [
            {'screen': 'demand.list', 'target': 'demand-list-recovery', 'perm': 'demand',
             'label': T('🔔 عاد للمخزون', '🔔 Back in stock'),
             'text': T('افتح قائمة الاسترداد؛ الرقم الأحمر = الفرص المفتوحة.', 'Open the recovery queue; the red number = open opportunities.')},
            {'screen': 'demand.recovery', 'target': 'demand-recovery-queue', 'label': T('فرص الاسترداد', 'Recovery opportunities'), 'perm': 'demand',
             'text': T('ابدأ بأعلى قيمة في القائمة.', 'Start with the highest value in the queue.'),
             'when': T('بعد كل مزامنة مخزون — الأصناف اللي رجعت بتظهر هنا لوحدها.', 'After every stock sync — items back in stock show here on their own.')},
            {'screen': 'demand.recovery', 'target': 'demand-recovery-whatsapp', 'perm': 'demand',
             'label': T('واتساب', 'WhatsApp'),
             'text': T('بلّغ العميل إن الصنف رجع.', 'Tell the customer the item is back.'),
             'warn': T('التواصل بيتسجل أول ما تضغط.', 'The contact is recorded as soon as you click.'),
             'open_hint': T('بيظهر لما للعميل رقم موبايل صالح.', 'Shows when the customer has a valid mobile number.')},
            {'screen': 'demand.recovery', 'target': 'demand-recovery-reserve', 'perm': 'reservations',
             'label': T('حجز', 'Reserve'),
             'text': T('العميل عايزه يتجهّز؟ حوّله لحجز.', 'Customer wants it kept? Turn it into a reservation.'),
             'warn': T('بيعمل حجز حقيقي — مرة واحدة بس.', 'It creates a real reservation — press it once.')},
            {'screen': 'demand.recovery', 'target': 'demand-recovery-recover', 'perm': 'demand',
             'label': T('استرداد', 'Recover'),
             'text': T('العميل اشترى؟ اضغط «استرداد».', 'Customer bought it? Press "Recover".')},
            {'screen': 'demand.recovery', 'target': 'demand-recovery-recover-confirm', 'perm': 'demand',
             'label': T('تأكيد الاسترداد', 'Confirm recovery'),
             'text': T('أكّد الإيراد المسترد.', 'Confirm the recovered revenue.'),
             'warn': T('طابق القيمة مع الفاتورة الفعلية.', 'Match the value to the real invoice.'),
             'open_hint': T('اضغط «استرداد» على أي سطر.', 'Press "Recover" on any row.')},
         ]},
        {'key': 'mobile', 'shell': 'mobile',
         'title': T('تسجيل طلب ضائع من الموبايل', 'Record lost demand on the phone'),
         'summary': T('تسجيل سريع على الكاونتر ثم الاتصال بالعميل وكتابة النتيجة.', 'Quick recording at the counter, then calling the customer and writing the outcome.'),
         'steps': [
            {'screen': 'demand.mobile_list', 'target': 'demand-mobile-list-new', 'perm': 'demand',
             'label': T('+', '+'), 'text': T('ابدأ طلب جديد.', 'Start a new request.')},
            {'screen': 'demand.mobile_new', 'target': 'demand-mobile-new-customer', 'perm': 'demand',
             'label': T('👤 العميل', '👤 Customer'),
             'text': T('اكتب رقم العميل واسمه.', 'Type the customer phone and name.'),
             'warn': T('اتأكد من الرقم مع العميل.', 'Check the number with the customer.')},
            {'screen': 'demand.mobile_new', 'target': 'demand-mobile-new-items', 'perm': 'demand',
             'label': T('💊 الأصناف المطلوبة *', '💊 Requested items *'),
             'text': T('أضف الأصناف المطلوبة.', 'Add the requested items.')},
            {'screen': 'demand.mobile_new', 'target': 'demand-mobile-new-submit', 'perm': 'demand',
             'label': T('✅ تسجيل الطلب', '✅ Record request'),
             'text': T('احفظ؛ الطلب بيتفتح على طول.', 'Save; the request opens right away.')},
            {'screen': 'demand.mobile_detail', 'target': 'demand-mobile-detail-call', 'perm': 'demand',
             'label': T('📞 رقم العميل', '📞 Customer number'),
             'text': T('لما يجي وقت المتابعة اتصل بالعميل من هنا.', 'When it is time to follow up, call the customer from here.'),
             'open_hint': T('افتح أي طلب من القائمة.', 'Open any request from the list.')},
            {'screen': 'demand.mobile_detail', 'target': 'demand-mobile-detail-notes', 'perm': 'demand',
             'label': T('💬 الملاحظات', '💬 Notes'),
             'text': T('اكتب نتيجة المكالمة.', 'Write the outcome of the call.'),
             'open_hint': T('افتح أي طلب من القائمة.', 'Open any request from the list.')},
         ]},
    ],
}

_NEW_STEPS = [
    T('رقم الهاتف إجباري (موبايل 11 رقماً يبدأ بـ 01 أو أرضي بكود المحافظة). ابحث عن العميل بالاسم أو الهاتف أو كود PIC لتُملأ بياناته.',
      'The phone is required (11-digit mobile starting 01, or a landline with area code). Search the customer by name, phone or PIC code to fill their data.'),
    T('أضف الأصناف بالبحث أو الباركود. لو الصنف غير مكوَّد أضفه «يدوي» واكتب اسمه وسعراً تقديرياً.',
      'Add items by search or barcode. If an item is not coded, add it "manually" with its name and an estimated price.'),
    T('لو ظهر «بدائل متوفرة بنفس المادة الفعّالة» يمكنك عرض البديل على العميل — «حوّل البيع الآن» يسجّل أن العميل قبل البديل.',
      'If "alternatives with the same active ingredient" appears you can offer it — "Convert the sale now" records that the customer accepted the alternative.'),
    T('اختر الفرع ومصدر الطلب (حضر للفرع، اتصال، واتساب…) والأولوية، ثم «تسجيل الطلب».',
      'Choose the branch, the source (walk-in, call, WhatsApp…) and the priority, then "Record request".'),
]

SCREENS = [
    {
        'key': 'demand.list',
        'routes': ['/demand'],
        'title': T('طلبات العملاء والطلب الضائع', 'Customer requests & lost demand'),
        'summary': T(
            'قائمة كل طلبات العملاء غير المُلبّاة مع حالتها ومسؤولها وزمن SLA، وتسجيل طلب جديد، وإجراءات جماعية (تعيين، إرسال للمشتريات).',
            'The list of all unmet customer requests with their status, owner and SLA timer, a form to record a new request, and bulk actions (assign, send to purchasing).'),
        'audience': T('الصيادلة، المندوبون، مركز الاتصال، المشرفون.', 'Pharmacists, salespeople, call center, supervisors.'),
        'steps': [
            T('«تسجيل طلب جديد» عند أي طلب لم نستطع تلبيته فوراً.', '"Record new request" whenever a request could not be met right away.'),
            *_NEW_STEPS,
            T('في القائمة: صفِّ بالحالة أو الأولوية أو الفرع، أو ابحث بالهاتف أو الاسم أو PIC أو الصنف.',
              'In the list: filter by status, priority or branch, or search by phone, name, PIC or item.'),
            T('حدد عدة طلبات ثم «تعيين إلى…» لموظف أو «إرسال للمشتريات».', 'Select several requests, then "Assign to…" an employee or "Send to purchasing".'),
            T('اضغط أي طلب لفتح تفاصيله ومتابعته.', 'Click a request to open and follow it.'),
        ],
        'tips': [_COLUMN_DRAG_TIP,
                 T('علّم الطلبات بالمربع، والمربع في العنوان يعلّم الكل. الشريط تحت الجدول فيه «تعيين» و«إرسال للمشتريات» و«إلغاء». لو الخادم تخطّى بعض الطلبات بيتفك التحديد كله ويظهر العدّ؛ الطلب اللي اتنفّذ عليه الإجراء بيفضل باهت مكانه لحد ما تغيّر الفلتر.', 'Tick requests with the box; the header box ticks all. The bar under the table holds "Assign", "Send to purchasing" and "Cancel". If the server skipped some, every tick is cleared and the counts show; a request that was acted on stays in place, faded, until you change the filter.'),
                 T('بعد ما تختار صنف، خانة البحث بتفضى وتفضل جاهزة — اكتب الصنف اللي بعده على طول من غير ما تدوس على حاجة.', 'After you pick an item the search box clears and stays ready — type the next item right away, no extra click.'),
                 T('موظف الفرع بيشوف طلبات فرعه (وأي فرع إضافي متاح له) بس، ومينفعش يسجّل طلب على فرع تاني. المشرف ومدير الجودة بيشوفوا كل الفروع.', "Branch staff see their branch's requests (and any extra branch they are given) only, and cannot record a request for another branch. Supervisors and the quality manager see every branch."),
            T('علامة «تجاوز» تعني أن الطلب تخطى زمن SLA — عالجه فوراً.', 'The "breached" mark means the request passed its SLA time — handle it now.'),
            T('سجّل الطلب حتى لو العميل سيمشي؛ الطلب المسجّل باسم عميل حقيقي هو «خسارة مؤكدة» وهي أقوى إشارة للمشتريات.',
              'Record the request even if the customer is leaving; a request under a real customer is a "confirmed loss", the strongest signal for purchasing.'),
        ],
        'related': ['demand.detail', 'demand.dashboard', 'demand.recovery', 'reservations.new'],
        'tour': [
            {'target': 'demand-list-new', 'label': T('+ تسجيل طلب جديد', '+ Record new request'),
             'text': T('يفتح نموذج تسجيل طلب لعميل طلب صنف مش موجود أو مش كفاية.',
                       'Opens the form to record a request from a customer who asked for an item we do not have, or not enough of.'),
             'when': T('فوراً والعميل قدامك أو على التليفون، حتى لو هيمشي.', 'Right away, while the customer is in front of you or on the phone, even if they are leaving.'),
             'open_hint': T('الزر بيظهر لمن له صلاحية «إنشاء» على الطلب الضائع.', 'The button shows for users with "create" permission on lost demand.'),
             'more': T(
                 'استخدمه كل مرة عميل يطلب صنف مش قادرين نصرفه دلوقتي (نفد، قليل، مش متخزّن، أو بيسأل على السعر) — حتى لو العميل ماشي.\n• بيفتح نافذة «تسجيل طلب عميل جديد»: بيانات العميل، الفرع والمصدر والأولوية، والأصناف.\n• الطلب بيتسجّل «جديد» وبعدها بتتفتح صفحته، ولازم يتعيّن لموظف خلال 10 دقايق.',
                 'Use it every time a customer asks for an item we cannot dispense right now (out, low, not stocked, or a price check) — even if the customer is leaving.\n• It opens the "Record a new customer request" window: customer data, branch, source and priority, and the items.\n• The request is saved as "New" and its page opens; it must be assigned to an employee within 10 minutes.')},
            {'target': 'demand-list-create-customer', 'label': T('هوية العميل', 'Customer identity'),
             'text': T('ابحث عن العميل بالاسم أو الهاتف أو PIC فتتملى الحقول، أو اكتب الهاتف والاسم يدوياً.',
                       'Search the customer by name, phone or PIC to fill the fields, or type the phone and name yourself.'),
             'warn': T('رقم الهاتف إجباري ولازم يكون صحيح — ده الرقم اللي هنكلّمه لما الصنف يرجع.',
                       'The phone is required and must be valid — it is the number we call when the item comes back.'),
             'open_hint': T('اضغط «+ تسجيل طلب جديد» الأول.', 'Press "+ Record new request" first.')},
            {'target': 'demand-list-create-items', 'label': T('الأصناف المطلوبة *', 'Requested items *'),
             'text': T('ابحث بالاسم أو الكود أو الباركود وأضف الصنف وكميته. «+ إضافة صنف غير مكوَّد» لصنف مش في الكتالوج.',
                       'Search by name, code or barcode and add the item with its quantity. "+ Add uncoded item" for an item not in the catalogue.'),
             'when': T('سجّل كل صنف طلبه العميل، مش أول واحد بس.', 'Record every item the customer asked for, not just the first.'),
             'open_hint': T('جوّه نموذج «+ تسجيل طلب جديد».', 'Inside the "+ Record new request" form.')},
            {'target': 'demand-list-create-submit', 'label': T('📋 تسجيل الطلب', '📋 Record request'),
             'text': T('يحفظ الطلب بحالة «جديد» ويفتح صفحته. النظام بيدوّر على العميل في الـ ERP تلقائياً.',
                       'Saves the request as "New" and opens its page. The system looks the customer up in the ERP automatically.'),
             'when': T('بعد الحفظ يبدأ عدّاد SLA: تعيين خلال 10 دقائق.', 'After saving the SLA clock starts: assign within 10 minutes.'),
             'open_hint': T('بيتفعّل بعد إضافة صنف واحد على الأقل.', 'It is enabled once at least one item is added.')},
            {'target': 'demand-list-tabs', 'label': T('الكل · جديد · مُعيَّن · ...', 'All · New · Assigned · ...'),
             'text': T('يحصر القائمة في مرحلة واحدة: جديد، مُعيَّن، متابعة، انتظار المخزون، للمشتريات، بيع ضائع، تم التسليم.',
                       'Limits the list to one stage: new, assigned, follow-up, waiting for stock, purchasing, lost, fulfilled.'),
             'when': T('ابدأ يومك بتبويب «جديد» — دي طلبات محدش مسكها لسه.', 'Start your day on "New" — nobody has picked these up yet.'),
             'more': T(
                 'كل تبويب بيعرض الطلبات اللي في المرحلة دي: جديد، مُعيَّن، متابعة، انتظار المخزون، للمشتريات، بيع ضائع، تم التسليم — و«الكل».\n• ابدأ بـ «جديد» عشان محدش يتعدى عليه وقت الـ SLA.\n• جنب البحث فيه فلتر «⚠ SLA تجاوز فقط» للطلبات المتأخرة.',
                 'Each tab shows the requests at that stage: new, assigned, follow-up, waiting for stock, to purchasing, lost sale, fulfilled — and "All".\n• Start with "New" so nothing passes its SLA time.\n• Next to search there is an "⚠ SLA breached only" filter for late requests.')},
            {'target': 'demand-list-search', 'label': T('🔍 بحث بالهاتف، اسم العميل...', '🔍 Search by phone, customer...'),
             'text': T('ابحث بالهاتف أو اسم العميل أو PIC أو الصنف. جنبه فلترا الأولوية والفرع، وكل واحد يقبل أكثر من اختيار.',
                       'Search by phone, customer name, PIC or item. Next to it, the priority and branch filters each take several choices.'),
             'when': T('أسرع طريقة لما العميل يتصل يسأل على طلبه.', 'The fastest way when a customer calls to ask about their request.'),
             'more': DM_MORE_SEARCH},
            {'target': 'demand-list-sla', 'label': T('⚠ SLA تجاوز فقط', '⚠ SLA breached only'),
             'text': T('يعرض بس الطلبات اللي عدّت وقت التعيين أو التواصل.', 'Shows only requests that passed their assign or contact time.'),
             'when': T('دي أول حاجة يراجعها المشرف كل ساعة.', 'The first thing a supervisor checks every hour.')},
            {'target': 'demand-list-recovery', 'label': T('🔔 عاد للمخزون', '🔔 Back in stock'),
             'text': T('يفتح قائمة الاسترداد: عملاء طلبوا صنف ورجع للمخزون. الرقم الأحمر = فرص مفتوحة.',
                       'Opens the recovery queue: customers whose item is back in stock. The red number = open opportunities.'),
             'when': T('اتصل بالعملاء دول بدري — كل يوم تأخير بيقلل فرصة البيعة.', 'Call these customers early — every day of delay lowers the chance of the sale.'),
             'more': T(
                 'بيفتح «قائمة الاسترداد»: عملاء طلبوا أصناف نفدت والمزامنة لقت إنها رجعت للمخزون.\n• الرقم الأحمر على الزر هو عدد الفرص المفتوحة.\n• اتصل بالعميل من هناك وحوّل الطلب لحجز أو سجّل البيعة المستردة.',
                 'Opens the "Recovery queue": customers who asked for items that ran out and the sync found back in stock.\n• The red number on the button is how many opportunities are open.\n• Contact the customer from there and turn it into a reservation or record the recovered sale.'),
         },
            {'target': 'demand-list-table', 'label': T('قائمة الطلبات', 'Requests list'),
             'text': T('اضغط أي سطر يفتح الطلب بتفاصيله. عمود SLA بيوضح لو الطلب متأخر.',
                       'Click a row to open the request. The SLA column shows if it is late.'),
             'when': T('علّم المربع على يمين السطر عشان تعمل إجراء جماعي.', 'Tick the box on the row to run a bulk action.'),
             'more': T(
                 'كل صف: رقم الطلب، العميل، الفرع، الأصناف، الحالة، الأولوية، وقت الـ SLA، ومين مسؤول.\n• اضغط الصف عشان تفتح الطلب وتتابعه.\n• علّم أكتر من طلب بمربع الاختيار فيظهر شريط تحت الجدول لتعيين جماعي لموظف، أو إرسال للمشتريات، أو إلغاء.',
                 'Each row: request number, customer, branch, items, status, priority, SLA time and owner.\n• Click a row to open the request and follow it.\n• Tick several requests and a bar appears under the table to assign them to an employee, send them to purchasing, or cancel them.')},
            {'target': 'demand-list-bulk-assign', 'label': T('تعيين إلى... ← تعيين', 'Assign to... → Assign'),
             'text': T('يعيّن كل الطلبات المحددة لموظف واحد. الطلبات «الجديدة» بس اللي بتتعيّن، والباقي يتخطّى.',
                       'Assigns all selected requests to one employee. Only "New" requests are assigned; the rest are skipped.'),
             'open_hint': T('حدد طلب واحد على الأقل من الجدول؛ يظهر الشريط تحت الجدول لمن له صلاحية «تعيين».', 'Select at least one request; the bar under the table shows for users with "assign" permission.')},
            {'target': 'demand-list-bulk-send-purchasing', 'label': T('📦 إرسال للمشتريات', '📦 Send to purchasing'),
             'text': T('ينقل الطلبات المحددة لحالة «للمشتريات» عشان المشتريات تشوف إن الصنف مطلوب.',
                       'Moves the selected requests to "Sent to purchasing" so purchasing sees the item is wanted.'),
             'warn': T('بيتسجل باسمك على كل طلب. الطلبات «الجديدة» لازم تتعيّن الأول وإلا هتتخطّى.',
                       'Recorded under your name on every request. "New" requests must be assigned first or they are skipped.'),
             'open_hint': T('حدد طلبات من الجدول؛ يظهر لمن له صلاحية «تعديل».', 'Select requests in the table; shows for users with "edit" permission.')},
            {'target': 'demand-list-bulk-cancel', 'label': T('إلغاء', 'Cancel'),
             'text': T('يلغي كل الطلبات المحددة. اضغط مرتين: أول ضغطة الزر يحمرّ ويكتب «إلغاء N طلب؟» لمدة 4 ثواني، والتانية تنفّذ.', 'Cancels all selected requests. Press twice: the first press turns it red ("Cancel N requests?") for 4 s; the second does it.'),
             'warn': T('الإلغاء نهائي ومش بيرجع. الطلب الملغي مش بيدخل قائمة الاسترداد ولا إشارة المشتريات.',
                       'Cancelling is final. A cancelled request never enters the recovery queue or the purchasing signal.'),
             'open_hint': T('حدد طلبات من الجدول؛ يظهر لمن له صلاحية «حذف».', 'Select requests in the table; shows for users with "delete" permission.')},
            {'target': 'demand-list-table', 'label': T('قائمة الطلبات', 'Requests list'), 'when': T('لما تحب تفتح طلب وتتابعه.', 'When you want to open a request and follow it up.'), 'wait': '/demand/:id',
             'text': T('افتح أي طلب — الجولة هتكمّل على صفحة تفاصيله. لو القائمة فاضية اضغط «إنهاء».',
                       'Open any request — the tour continues on its detail page. If the list is empty, press "End".'),
             'more': DM_MORE_OPEN},
        ],
        'tour_continue': 'demand.detail',
        'hints': [
            {'target': 'demand-list-dashboard', 'label': T('📊 لوحة الطلب الضائع', '📊 Lost-demand dashboard'),
             'text': T('يفتح لوحة الأرقام: أكتر الأصناف طلباً، المزمن، المطابقة، واقتراحات المشتريات.', 'Opens the numbers board: most-requested items, chronic, reconciliation and purchasing suggestions.'),
             'when': T('مرة في الأسبوع أو قبل اجتماع المشتريات.', 'Once a week, or before the purchasing meeting.')},
            {'target': 'demand-list-filters-reset', 'label': T('مسح', 'Clear'),
             'text': T('يرجّع كل الفلاتر والبحث فاضيين ويعرض كل الطلبات.', 'Empties every filter and the search and shows all requests.'),
             'when': T('لما القائمة فاضية ومش لاقي طلب متأكد إنه متسجّل.', 'When the list is empty and you cannot find a request you know exists.')},
            {'target': 'demand-list-select', 'label': T('مربع تحديد الكل', 'Select-all box'),
             'text': T('يحدد كل الطلبات الظاهرة في الصفحة مرة واحدة، فيظهر شريط الإجراءات الجماعية.', 'Ticks every request shown on the page at once, and the bulk-action bar appears.'),
             'when': T('لما عايز تعيّن أو ترسل أو تلغي كذا طلب مرة واحدة.', 'When you want to assign, send or cancel several requests at once.')},
            {'target': 'demand-list-empty-new', 'label': T('+ تسجيل طلب جديد', '+ Record new request'),
             'text': T('نفس زرار التسجيل فوق، بيظهر لما القائمة فاضية.', 'The same record button as at the top, shown when the list is empty.'),
             'open_hint': T('بيظهر لما مفيش طلبات ومفيش فلتر حالة أو بحث.', 'Shows when there are no requests and no status filter or search.')},
            {'target': 'demand-list-create-uncoded', 'label': T('+ إضافة صنف غير مكوَّد (يدوي)', '+ Add uncoded item (manual)'),
             'text': T('يضيف سطر تكتب فيه اسم الصنف وسعره وكميته بإيدك لصنف مش في الكتالوج.', 'Adds a row where you type the name, price and qty of an item not in the catalogue.'),
             'when': T('بس لو البحث ما لقاش الصنف خالص — المكوَّد أدق للمشتريات.', 'Only when search cannot find the item at all — a coded item is more useful to purchasing.'),
             'warn': T('السعر اللي تكتبه بيتسجّل «يدوي» وغير مؤكد — مش سعر من SOFTECH.', 'The price you type is stored as "manual" and unverified — not a SOFTECH price.'),
             'open_hint': T('جوّه نموذج «+ تسجيل طلب جديد».', 'Inside the "+ Record new request" form.')},
            {'target': 'demand-list-create-substitute', 'label': T('+ البديل (متاح)', '+ Substitute (available)'),
             'text': T('يضيف صنف بنفس المادة الفعّالة ومتاح في الفرع كسطر بديل للصنف الناقص.', 'Adds an in-stock item with the same active ingredient as a substitute row for the missing item.'),
             'warn': T('بيانات المادة الفعّالة مش مضمونة — راجع التركيز والشكل، والصيدلي يوافق قبل ما تعرضه.', 'Ingredient data is not guaranteed — check strength and form; a pharmacist approves before offering it.'),
             'open_hint': T('بيظهر تحت صنف مكوَّد ليه بدائل متاحة، بعد اختيار الفرع.', 'Shows under a coded item that has available substitutes, once a branch is chosen.')},
            {'target': 'demand-list-create-item-remove', 'label': T('✕', '✕'),
             'text': T('يشيل السطر ده من الطلب قبل الحفظ.', 'Removes this row from the request before saving.'),
             'open_hint': T('جوّه نموذج التسجيل بعد إضافة صنف.', 'Inside the record form after adding an item.')},
            {'target': 'item-search-advanced',
             'label': T('🔍 بحث متقدم (Ctrl+F1)', '🔍 Advanced search (Ctrl+F1)'),
             'text': T('يفتح البحث المتقدم عن الأصناف بفلاتر أكتر، والصنف اللي تختاره يتحط في خانة الكود.', 'Opens the advanced item search with more filters; the item you choose fills the code box.'),
             'open_hint': T('«▼ الأصناف» ← «+ إضافة صنف».', '"▼ Items" → "+ Add item".')},
            {'target': 'customer-search-change',
             'label': T('✕ تغيير', '✕ Change'),
             'text': T('يلغي العميل المختار ويرجّع البحث عشان تختار عميل تاني.', 'Clears the chosen customer and brings the search back to pick another.'),
             'when': T('لو اخترت عميل غلط — اتأكد من الاسم والرقم قبل ما تكمّل.', 'When you picked the wrong customer — check the name and number before going on.')},
            {'target': 'customer-search-manual',
             'label': T('أدخل هاتف يدوياً', 'Enter phone manually'),
             'text': T('يفتح خانة تكتب فيها رقم تليفون عميل مش متسجّل عندنا.', 'Opens a box to type the phone of a customer we do not have on file.'),
             'when': T('لو البحث مالقاش العميل. دوّر بالرقم كامل الأول عشان ماتعملش عميل مكرر.', 'When search finds no one. Search the full number first so you do not create a duplicate.')},
            {'target': 'customer-search-manual-confirm',
             'label': T('تأكيد الرقم', 'Confirm number'),
             'text': T('يستخدم الرقم ده كـ «عميل غير مسجل» في الشاشة دي — مش بيضيف عميل جديد لقائمة العملاء.', 'Uses this number as an "unregistered customer" on this screen — it does not add a customer to the list.'),
             'warn': T('راجع الرقم كويس: التواصل والرسايل بتروح على الرقم ده.', 'Check the number carefully: calls and messages go to it.')},
            {'target': 'item-search-change',
             'label': T('✕ تغيير', '✕ Change'),
             'text': T('يلغي الصنف المختار ويرجّع خانة البحث عشان تختار صنف تاني.', 'Clears the chosen item and brings the search box back so you can pick another.'),
             'when': T('لو اخترت صنف غلط أو العميل غيّر رأيه.', 'When you picked the wrong item or the customer changed their mind.')},
            {'target': 'module-bell-open',
             'label': T('جرس الإشعارات', 'Notification bell'),
             'text': T('يفتح إشعارات الموديول ده بس، والرقم عليه = اللي لسه ماتقرأش.', "Opens this module's notifications only; the number on it = unread ones.")},
            {'target': 'module-bell-read-all',
             'label': T('تعليم الكل كمقروء', 'Mark all as read'),
             'text': T('يعلّم كل إشعارات الموديول ده كمقروءة.', "Marks all of this module's notifications as read."),
             'when': T('بعد ما تراجعها — بعدها مش هتظهر كجديدة.', 'After you have gone through them — they will no longer show as new.'),
             'open_hint': T('جوه قائمة جرس الإشعارات، لما يكون فيه غير مقروء.', 'Inside the bell list, when there are unread ones.')},
        ],
        'updated': '2026-12-18',
        'change_note': T('الأعمدة بقت تتحرك: اسحب عنوان العمود لمكان تاني (أو Alt+←/→) والترتيب بيتحفظ ليك؛ «استعادة الترتيب» يرجّعه للأصل.', 'Columns can now be moved: drag a header to a new place (or Alt+←/→); the order is saved for you, and «استعادة الترتيب» restores it.'),
    },
    {
        'key': 'demand.detail',
        'routes': ['/demand/:id'],
        'title': T('تفاصيل طلب العميل', 'Customer request details'),
        'summary': T(
            'متابعة طلب واحد من البداية للنهاية: بيانات العميل وربطه بـ SOFTECH، الأصناف ومخزونها، المتابعات المجدولة، وسجل التواصل، '
            'مع أزرار الإجراء حسب المرحلة (تعيين، تواصلت مع العميل، ينتظر المخزون، تم التوريد، بيع ضائع، إلغاء).',
            'Follow one request end to end: the customer and their SOFTECH link, the items and their stock, scheduled follow-ups and '
            'the contact log, with action buttons by stage (assign, contacted, waiting for stock, fulfilled, lost, cancel).'),
        'audience': T('الموظف المعيَّن والمشرف.', 'The assigned employee and the supervisor.'),
        'tabs': [
            {'key': 'details', 'title': T('📋 التفاصيل', '📋 Details'),
             'body': T('بيانات العميل (الهاتف، الاسم، كود PIC، ربط ERP)، تفاصيل الطلب (الفرع، الحالة، الأولوية، المصدر، من أنشأه ولمن عُيّن)، '
                       'ومسار SLA (وقت الإنشاء ← التعيين ← التواصل). لو الطلب «بيع ضائع» يظهر السبب والقيمة المقدرة. «بحث في ERP» يربط العميل بكوده في SOFTECH. الطلبات اللي العميل سجّلها بنفسه من رابط الرف (المصدر «تسجيل ذاتي (QR/رابط)») بتوصل غير مربوطة بعميل ولا بكود SOFTECH — افتح الطلب واضغط «بحث في ERP» عشان تربطها.',
                       'Customer data (phone, name, PIC, ERP link), request details (branch, status, priority, source, creator, assignee) and the SLA path '
                       '(created → assigned → contacted). For a lost sale the reason and estimated value show. "Search ERP" links the customer to their SOFTECH code. Requests the customer registered themselves from the shelf link (source "تسجيل ذاتي (QR/رابط)") arrive unmatched, with no customer or SOFTECH code — open the request and press "Search ERP" to match it.')},
            {'key': 'items', 'title': T('💊 الأصناف', '💊 Items'),
             'body': T('الأصناف المطلوبة مع الكمية والمخزون بالفرع والقيمة المقدرة، وعلامة «نقص طويل الأمد» للأصناف المتكررة. '
                       'يمكنك إضافة صنف، وتظهر البدائل المتوفرة بنفس المادة الفعّالة. السعر «يدوي» يعني تقديرياً وليس من SOFTECH.',
                       'Requested items with quantity, branch stock and estimated value, and a "long-term shortage" mark for repeated items. '
                       'You can add an item, and alternatives with the same active ingredient are shown. A "manual" price is an estimate, not from SOFTECH.')},
            {'key': 'followups', 'title': T('🔔 المتابعات', '🔔 Follow-ups'),
             'body': T('مهام متابعة مجدولة (اتصال، واتساب، زيارة، فحص مخزون) بتاريخ استحقاق. أكملها بملاحظة عند التنفيذ؛ المتأخرة تظهر «فائت». '
                       '«جدولة متابعة جديدة» لتذكير نفسك بموعد التواصل التالي.',
                       'Scheduled follow-up tasks (call, WhatsApp, visit, stock check) with a due date. Complete them with a note; overdue ones show "missed". '
                       '"Schedule a follow-up" to remind yourself of the next contact.')},
            {'key': 'logs', 'title': T('💬 السجلات', '💬 Logs'),
             'body': T('سجل كل ما حدث على الطلب: ملاحظات، سجلات اتصال، رسائل واتساب، وتغييرات الحالة التلقائية. اكتب وCtrl+Enter للإرسال.',
                       'The log of everything on the request: notes, call logs, WhatsApp messages and automatic status changes. Type and press Ctrl+Enter to send.')},
        ],
        'steps': [
            T('لو الطلب «جديد»: اضغط «تعيين» واختر الموظف (أو نفسك).', 'If "New": press "Assign" and pick the employee (or yourself).'),
            T('بعد الاتصال: «تواصلت مع العميل» واكتب نتيجة المكالمة.', 'After calling: "Contacted customer" and write the outcome.'),
            T('اختر الخطوة: «ينتظر المخزون»، أو اقترح تحويلاً، أو أرسله للمشتريات.', 'Pick the next step: "Waiting for stock", suggest a transfer, or send to purchasing.'),
            T('في النهاية: «تم التوريد» (مع رقم الفاتورة اختيارياً) أو «بيع ضائع» مع اختيار السبب.',
              'At the end: "Fulfilled" (invoice number optional) or "Lost" with a reason.'),
        ],
        'tips': [
            _COLUMN_DRAG_TIP,
            T('الأزرار النهائية بتتحقق من صلاحيتك على السيرفر (موديول الطلبات): «تم الصرف» يحتاج «إنهاء»، «مبيعة ضائعة» يحتاج «تعديل»، و«إلغاء» يحتاج «حذف».',
              'The final buttons are checked on the server (demand module): "Fulfilled" needs "finalize", "Lost sale" needs "edit", and "Cancel" needs "delete".'),
            T('اختيار سبب البيع الضائع بدقة مهم؛ التقارير والمشتريات تعتمد عليه.', 'Choosing the exact lost-sale reason matters; reports and purchasing rely on it.'),
        ],
        'related': ['demand.list', 'demand.recovery'],
        'tour': [
            {'target': 'demand-detail-header', 'label': T('رقم الطلب وحالته', 'Request number and status'),
             'text': T('رقم الطلب وحالته وأولويته، وعلامة «⚠ SLA تجاوز» لو اتأخر.',
                       'The request number, status and priority, with "⚠ SLA breached" if it is late.'),
             'when': T('أول ما تفتح الطلب — لو ظاهر «⚠ SLA تجاوز» اتحرك عليه فوراً.', 'As soon as you open it — if "⚠ SLA breached" shows, act on it right away.'),
             'open_hint': T('افتح أي طلب من قائمة الطلب الضائع.', 'Open any request from the lost-demand list.'),
             'more': T(
                 'رقم الطلب وحالته وأولويته، و«⚠ SLA تجاوز» لو اتأخر.\n• تحتهم اسم العميل والفرع من إمتى، وجنبهم عدّاد الـ SLA: أخضر لسه فيه وقت، أصفر قرب يخلص، أحمر اتعدّى.',
                 'The request number, status and priority, and "⚠ SLA breached" if it is late.\n• Below them the customer, branch and how long ago, and next to them the SLA timer: green has time, amber is nearly out, red has passed.'),
         },
            {'target': 'demand-detail-assign', 'label': T('👤 تعيين', '👤 Assign'),
             'text': T('اختار الموظف المسؤول (أو نفسك) ثم «تأكيد». الطلب يبقى «مُعيَّن».',
                       'Pick the responsible employee (or yourself) then "Confirm". The request becomes "Assigned".'),
             'when': T('خلال 10 دقائق من التسجيل، وإلا يوصل تنبيه تصعيد.', 'Within 10 minutes of recording, or an escalation alert is sent.'),
             'open_hint': T('بيظهر للطلب «الجديد» ولمن له صلاحية «تعيين».', 'Shows on a "New" request for users with "assign" permission.')},
            {'target': 'demand-detail-contact', 'label': T('📞 تواصلت مع العميل', '📞 Contacted customer'),
             'text': T('بعد ما تكلّم العميل اكتب ملاحظة التواصل و«تأكيد». الطلب يبقى «متابعة».',
                       'After you call the customer, write the contact note and "Confirm". The request becomes "Follow-up".'),
             'when': T('خلال 20 دقيقة من التعيين.', 'Within 20 minutes of assignment.'),
             'open_hint': T('بيظهر بعد تعيين الطلب.', 'Shows once the request is assigned.'),
             'more': T(
                 'بعد ما تكلّم العميل، اضغطه واكتب نتيجة المكالمة ثم «تأكيد».\n• الطلب بيتنقل لـ «متابعة» والملاحظة بتتسجّل في السجلات.\n• بيظهر بعد التعيين — الطلب «الجديد» لازم يتعيّن الأول.',
                 'After calling the customer, press it, write the call outcome, then "Confirm".\n• The request moves to "Follow-up" and the note is saved in the logs.\n• It shows after assignment — a "New" request must be assigned first.')},
            {'target': 'demand-detail-fulfill', 'label': T('تم التوريد', 'Fulfilled'),
             'text': T('يقفل الطلب «تم التسليم» ويعلّم الأصناف المعلّقة كمُسلَّمة. رقم الفاتورة اختياري.',
                       'Closes the request as "Fulfilled" and marks pending items fulfilled. The invoice number is optional.'),
             'warn': T('حالة نهائية — بعد ما العميل يستلم الصنف فعلاً بس.', 'A final status — only after the customer really received the item.'),
             'open_hint': T('بيظهر بعد التعيين لمن له صلاحية «إنهاء».', 'Shows after assignment for users with "finalize" permission.'),
             'more': T(
                 'لما العميل ياخد الصنف فعلاً: اضغطه، اكتب رقم الفاتورة (اختياري) و«تأكيد».\n• الطلب بيقفل «تم التسليم» والأصناف اللي لسه مستنية بتتعلّم مُسلَّمة.\n• مرحلة نهائية، ومحتاج صلاحية الإنهاء. مش بيكتب في SOFTECH.',
                 'When the customer actually gets the item: press it, enter the invoice number (optional) and "Confirm".\n• The request closes as "Fulfilled" and the still-pending items are marked fulfilled.\n• A final stage that needs the finalize permission. It does not write to SOFTECH.')},
            {'target': 'demand-detail-lost', 'label': T('بيع ضائع', 'Lost sale'),
             'text': T('اختار السبب (مش متوفر، تأخير، متوقف، مفيش رد، السعر، منافس، أخرى) و«تأكيد».',
                       'Pick the reason (no stock, delay, discontinued, no response, price, competitor, other) and "Confirm".'),
             'when': T('لو الصنف رجع للمخزون بعدين، العميل ممكن يظهر في قائمة الاسترداد.', 'If the item comes back in stock later, the customer can appear in the recovery queue.'),
             'warn': T('حالة نهائية، والسبب بيغذّي تقارير المشتريات — اختاره بدقة.', 'A final status, and the reason feeds purchasing reports — choose it carefully.'),
             'open_hint': T('بيظهر بعد التعيين لمن له صلاحية «تعديل».', 'Shows after assignment for users with "edit" permission.')},
            {'target': 'demand-detail-cancel', 'label': T('إلغاء الطلب', 'Cancel request'),
             'text': T('يلغي الطلب. اضغط مرتين: أول ضغطة الزر يحمرّ ويكتب «تأكيد إلغاء الطلب؟» لمدة 4 ثواني، والتانية تنفّذ.', 'Cancels the request. Press twice: the first press turns it red ("Confirm cancel?") for 4 s; the second does it.'),
             'warn': T('نهائي. استخدمه لطلب متسجّل غلط بس، مش لعميل مشي — ده «بيع ضائع».',
                       'Final. Use it only for a request recorded by mistake, not for a customer who left — that is "Lost sale".'),
             'open_hint': T('بيظهر قبل الإغلاق لمن له صلاحية «حذف».', 'Shows before closing for users with "delete" permission.')},
            {'target': 'demand-detail-erp', 'label': T('بحث في ERP', 'Search ERP'),
             'text': T('يدوّر على العميل في SOFTECH برقمه ويربطه بكود PIC بتاعه. بيقرأ بس، مش بيكتب حاجة.',
                       'Looks the customer up in SOFTECH by phone and links their PIC code. It only reads, it writes nothing.'),
             'open_hint': T('بيظهر لو الطلب مش مربوط بكود عميل، لمن له صلاحية «اعتماد».', 'Shows when the request has no customer code, for users with "approve" permission.')},
            {'target': 'demand-detail-tabs', 'label': T('التفاصيل · الأصناف · المتابعات · السجلات', 'Details · Items · Follow-ups · Logs'),
             'text': T('التفاصيل: العميل ومسار SLA. الأصناف: المخزون والقيمة. المتابعات: مواعيدك. السجلات: كل ما حصل.',
                       'Details: customer and SLA path. Items: stock and value. Follow-ups: your reminders. Logs: everything that happened.'),
             'more': T(
                 '• «📋 التفاصيل»: بيانات العميل وربطه بـ SOFTECH وتفاصيل الطلب.\n• «💊 الأصناف»: الكميات والمخزون في الفرع والبدائل.\n• «🔔 المتابعات»: مهام تواصل مجدولة بتاريخ.\n• «💬 السجلات»: ملاحظات واتصالات وتغييرات الحالة.',
                 '• "📋 Details": customer data, SOFTECH link and request details.\n• "💊 Items": quantities, branch stock and alternatives.\n• "🔔 Follow-ups": scheduled contact tasks with a date.\n• "💬 Logs": notes, calls and status changes.')},
            {'target': 'demand-detail-item-add', 'label': T('+ إضافة صنف', '+ Add item'),
             'text': T('يضيف صنف تاني للطلب نفسه، بالبحث أو الباركود.', 'Adds another item to the same request, by search or barcode.'),
             'open_hint': T('تبويب «الأصناف»، والطلب «جديد» أو «مُعيَّن» أو «متابعة».', 'The "Items" tab, while the request is "New", "Assigned" or "Follow-up".')},
            {'target': 'demand-detail-followup-add', 'label': T('+ إضافة متابعة', '+ Add follow-up'),
             'text': T('جدول متابعة: النوع (اتصال، واتساب، زيارة...) وتاريخ الاستحقاق وملاحظة، ثم «جدولة».',
                       'Schedule a follow-up: type (call, WhatsApp, visit...), due date and a note, then "Schedule".'),
             'when': T('لما العميل يقولك «كلّمني بكرة» أو الصنف له ميعاد وصول.', 'When the customer says "call me tomorrow" or the item has an arrival date.'),
             'open_hint': T('افتح تبويب «المتابعات».', 'Open the "Follow-ups" tab.')},
            {'target': 'demand-detail-followup-complete', 'label': T('✓ أكملت', '✓ Done'),
             'text': T('يقفل مهمة المتابعة بعد تنفيذها. بيظهر شريط صغير تحت الشاشة تكتب فيه ملاحظة الإتمام (اختيارية) ثم «إتمام» أو Enter؛ Esc يلغي. المتأخرة بتظهر «⚠ فائت».', 'Closes a follow-up task once done. A bar at the bottom takes an optional note, then "Complete" or Enter; Esc cancels. Overdue ones show "⚠ missed".'),
             'open_hint': T('تبويب «المتابعات» وفيه متابعة لسه مفتوحة.', 'The "Follow-ups" tab with an open follow-up.')},
            {'target': 'demand-detail-log-compose', 'label': T('ملاحظة · إرسال', 'Note · Send'),
             'text': T('اختار النوع واكتب الملاحظة أو سجل الاتصال، ثم «إرسال» أو Ctrl+Enter. بيتسجل داخلياً بس.',
                       'Pick the type and write the note or call log, then "Send" or Ctrl+Enter. It is stored internally only.'),
             'when': T('سجّل كل اتفاق مع العميل عشان أي زميل يكمّل مكانك.', 'Log every agreement with the customer so any colleague can carry on.'),
             'open_hint': T('افتح تبويب «السجلات».', 'Open the "Logs" tab.')},
            {'target': 'demand-detail-content', 'label': T('محتوى التبويب', 'Tab content'), 'when': T('بعد ما تختار تبويب من فوق.', 'After you pick a tab above.'),  # from the GitHub-side tour
             'text': T('محتوى التبويب المفتوح.',
                       'The open tab\'s content.'),
             'more': T(
                 'هنا محتوى التبويب اللي فاتحه.\n• في «المتابعات» تقدر تجدول تذكير بالتواصل الجاي وتقفله بملاحظة لما تنفّذه.\n• في «السجلات» اكتب ملاحظة أو سجل اتصال وابعته بـ Ctrl+Enter.',
                 'This is the content of the open tab.\n• In "Follow-ups" you can schedule a reminder for the next contact and close it with a note when done.\n• In "Logs" write a note or a call log and send it with Ctrl+Enter.')},
            {'target': 'demand-detail-actions', 'label': T('أزرار الإجراءات', 'Action buttons'), 'when': T('لما تحب تحرّك الطلب للمرحلة اللي بعدها.', 'When you want to move the request to its next stage.'),  # from the GitHub-side tour
             'text': T('الإجراءات المتاحة للحالة الحالية.',
                       'The actions available in the current status.'),
             'more': T(
                 'الأزرار بتتغيّر حسب المرحلة والصلاحية:\n• «👤 تعيين» (للطلب الجديد) تختار الموظف المسؤول.\n• «📞 تواصلت مع العميل»، «⏳ ينتظر المخزون»، «تم التوريد»، «بيع ضائع» بسبب إجباري، و«إلغاء الطلب».\n• «بحث في ERP» يربط العميل بكوده في SOFTECH. كل تغيير حالة بيتسجّل في السجلات.',
                 'The buttons change with the stage and your permission:\n• "👤 Assign" (for a new request) picks the responsible employee.\n• "📞 Contacted the customer", "⏳ Waiting for stock", "Supplied", "Lost sale" with a required reason, and "Cancel request".\n• "Search ERP" links the customer to their SOFTECH code. Every status change is recorded in the logs.')},
        ],
        'hints': [
            {'target': 'demand-detail-assign-confirm', 'label': T('تأكيد', 'Confirm'),
             'text': T('يعيّن الطلب للموظف اللي اخترته وينقله لحالة «مُعيَّن».', 'Assigns the request to the chosen employee and moves it to "Assigned".'),
             'warn': T('بيتسجّل باسمك في السجل. اختار الموظف الصح — هو اللي هيتحاسب على SLA التواصل.', 'Logged under your name. Pick the right person — they own the contact SLA.'),
             'open_hint': T('اضغط «👤 تعيين» واختار موظف.', 'Press "👤 Assign" and pick an employee.')},
            {'target': 'demand-detail-contact-confirm', 'label': T('تأكيد', 'Confirm'),
             'text': T('يسجّل إنك كلمت العميل مع الملاحظة، والطلب يبقى «متابعة».', 'Records that you contacted the customer with the note; the request becomes "Follow-up".'),
             'when': T('بعد كل مكالمة أو رسالة فعلية للعميل.', 'After every real call or message to the customer.'),
             'open_hint': T('اضغط «📞 تواصلت مع العميل».', 'Press "📞 Contacted customer".')},
            {'target': 'demand-detail-wait', 'label': T('⏳ ينتظر المخزون', '⏳ Waiting for stock'),
             'text': T('ينقل الطلب لحالة «انتظار المخزون» — الصنف جاي ولسه ما وصلش.', 'Moves the request to "Waiting for stock" — the item is coming but not here yet.'),
             'when': T('لما المشتريات أكدت إن الصنف جاي. أول ما يرجع بيظهر في «عاد للمخزون».', 'When purchasing confirmed it is coming. Once back it shows in "Back in stock".'),
             'open_hint': T('بيظهر للطلب المُعيَّن أو اللي في المتابعة أو للمشتريات.', 'Shows for assigned, follow-up or sent-to-purchasing requests.')},
            {'target': 'demand-detail-fulfill-confirm', 'label': T('تأكيد', 'Confirm'),
             'text': T('يقفل الطلب «تم التسليم» ومعاه رقم الفاتورة لو كتبته.', 'Closes the request as "Fulfilled", with the invoice number if you typed one.'),
             'warn': T('نهائي — الطلب المقفول مش بيرجع يتفتح. اضغطه بس بعد ما العميل استلم فعلاً.', 'Final — a closed request cannot be reopened. Press it only after the customer actually received the item.'),
             'open_hint': T('اضغط «تم التوريد» (صلاحية «إنهاء»).', 'Press "Fulfilled" ("finalize" permission).')},
            {'target': 'demand-detail-lost-confirm', 'label': T('تأكيد', 'Confirm'),
             'text': T('يقفل الطلب «بيع ضائع» بالسبب اللي اخترته.', 'Closes the request as a "Lost sale" with the chosen reason.'),
             'warn': T('نهائي. اختار السبب الحقيقي — السبب بيظهر في لوحة الطلب الضائع اللي المشتريات بتقراها.', 'Final. Pick the real reason — it shows on the lost-demand board purchasing reads.'),
             'open_hint': T('اضغط «بيع ضائع» واختار السبب.', 'Press "Lost sale" and pick a reason.')},
            {'target': 'demand-detail-item-add-confirm', 'label': T('إضافة', 'Add'),
             'text': T('يحفظ الصنف والكمية على الطلب فوراً.', 'Saves the item and quantity on the request right away.'),
             'open_hint': T('اضغط «+ إضافة صنف» واختار الصنف.', 'Press "+ Add item" and choose the item.')},
            {'target': 'demand-detail-item-remove', 'label': T('✕', '✕'),
             'text': T('يمسح الصنف من الطلب على طول.', 'Deletes the item from the request immediately.'),
             'warn': T('مفيش رسالة تأكيد والمسح نهائي — هتحتاج تضيفه تاني لو غلطت.', 'No confirmation and the delete is final — you would have to add it again.'),
             'open_hint': T('في تبويب الأصناف، والطلب لسه مفتوح.', 'In the items tab, while the request is still open.')},
            {'target': 'demand-detail-substitute-add', 'label': T('+ البديل (متاح)', '+ Substitute (available)'),
             'text': T('يضيف صنف بنفس المادة الفعّالة كسطر بديل محفوظ على الطلب.', 'Adds a same-ingredient item as a saved substitute row on the request.'),
             'warn': T('بيانات المادة الفعّالة مش مضمونة — راجع التركيز والشكل، والصيدلي يوافق قبل ما تعرضه.', 'Ingredient data is not guaranteed — check strength and form; a pharmacist approves before offering it.'),
             'open_hint': T('بيظهر تحت صنف ليه بدائل متاحة في الفرع.', 'Shows under an item that has substitutes in stock at the branch.')},
            {'target': 'demand-detail-followup-schedule', 'label': T('جدولة', 'Schedule'),
             'text': T('يحفظ مهمة متابعة بالنوع والميعاد اللي اخترته.', 'Saves a follow-up task with the chosen type and time.'),
             'when': T('لما العميل يقولك كلمني يوم كذا، أو الصنف متوقع ييجي.', 'When the customer asks to be called on a date, or the item is expected.'),
             'open_hint': T('اضغط «+ إضافة متابعة» واختار التاريخ.', 'Press "+ Add follow-up" and pick a date.')},
            {'target': 'demand-detail-log-type', 'label': T('📝 ملاحظة · 📞 سجل اتصال · 💬 واتساب', '📝 Note · 📞 Call log · 💬 WhatsApp'),
             'text': T('يحدد نوع السطر اللي هتكتبه في السجل.', 'Sets the type of the line you are about to write in the log.'),
             'open_hint': T('في تبويب السجلات.', 'In the logs tab.')},
            {'target': 'demand-detail-log-send', 'label': T('إرسال', 'Send'),
             'text': T('يضيف السطر لسجل الطلب باسمك. Ctrl+Enter بيعمل نفس الحاجة.', 'Adds the line to the request log under your name. Ctrl+Enter does the same.'),
             'warn': T('بيسجّل بس — نوع «واتساب» مش بيبعت رسالة للعميل. ابعتها إنت الأول.', 'It only records — the "WhatsApp" type does not message the customer. Send it yourself first.'),
             'open_hint': T('اكتب ملاحظة في تبويب السجلات.', 'Write a note in the logs tab.')},
            {'target': 'item-search-advanced',
             'label': T('🔍 بحث متقدم (Ctrl+F1)', '🔍 Advanced search (Ctrl+F1)'),
             'text': T('يفتح البحث المتقدم عن الأصناف بفلاتر أكتر، والصنف اللي تختاره يتحط في خانة الكود.', 'Opens the advanced item search with more filters; the item you choose fills the code box.'),
             'open_hint': T('«▼ الأصناف» ← «+ إضافة صنف».', '"▼ Items" → "+ Add item".')},
            {'target': 'item-search-change',
             'label': T('✕ تغيير', '✕ Change'),
             'text': T('يلغي الصنف المختار ويرجّع خانة البحث عشان تختار صنف تاني.', 'Clears the chosen item and brings the search box back so you can pick another.'),
             'when': T('لو اخترت صنف غلط أو العميل غيّر رأيه.', 'When you picked the wrong item or the customer changed their mind.')},
        ],
        'updated': '2026-12-17',
        'change_note': T('الأعمدة بقت تتحرك: اسحب عنوان العمود لمكان تاني (أو Alt+←/→) والترتيب بيتحفظ ليك؛ «استعادة الترتيب» يرجّعه للأصل.', 'Columns can now be moved: drag a header to a new place (or Alt+←/→); the order is saved for you, and «استعادة الترتيب» restores it.'),
    },
    {
        'key': 'demand.dashboard',
        'routes': ['/demand/dashboard'],
        'title': T('لوحة الطلب الضائع والتحليلات', 'Lost demand dashboard'),
        'summary': T(
            'تحليل الطلب غير المُلبّى لتحسين المشتريات ورفع الإيراد: إجمالي الطلبات، ما تم توريده، القيمة الضائعة المؤكدة، الإيراد المُسترَد، '
            'أكثر الأصناف ضياعاً، أسباب الضياع، أداء الفروع، أصناف النقص المزمن، ومقارنة الخسارة «المؤكدة» (باسم عميل) بالخسارة «التقديرية» من محرك المشتريات.',
            'Analysis of unmet demand to improve purchasing and revenue: total requests, fulfilled, confirmed lost value, recovered revenue, '
            'most-lost items, loss reasons, branch performance, chronic shortage items, and "confirmed" losses (under a customer) vs the purchasing engine\'s "estimated" losses.'),
        'audience': T('كل من له صلاحية «عرض» على التحليلات: الإدارة والمشتريات والمشرفون والجودة والكول سنتر والصيادلة.',
                      'Everyone with Analytics view: management, purchasing, supervisors, quality, the call center and pharmacists.'),
        'steps': [
            T('ابدأ بالأرقام العلوية: نسبة التوريد وقيمة الخسارة المؤكدة والإيراد المسترد.', 'Start with the top numbers: fulfilment rate, confirmed lost value, recovered revenue.'),
            T('«اقتراحات الشراء المدفوعة بطلب العملاء»: أصناف طلبها عملاء حقيقيون مرتبة بالقيمة — اضغط «إرسال للمشتريات» أو «تصدير CSV».',
              '"Customer-driven purchase suggestions": items real customers asked for, sorted by value — press "Send to purchasing" or "Export CSV".'),
            T('«أصناف نقص مزمن»: طلب متكرر غير مُستوفى — يُنصح بإضافتها للأوردر الدوري أو طلب تحويل.',
              '"Chronic shortage items": repeated unmet demand — add them to the periodic order or request a transfer.'),
            T('«أصناف متوقفة مع طلب نشط»: يجب إغلاق هذه الطلبات أو إبلاغ العملاء بعدم التوفر.',
              '"Discontinued items with active requests": close these requests or tell customers the item is unavailable.'),
            T('«لوحة تسجيل الطلب»: من يسجّل طلبات العملاء من الموظفين — انضباط التسجيل يرفع دقة كل المؤشرات.',
              '"Recording board": which employees record unmet requests — recording discipline improves every indicator.'),
        ],
        'tips': [
            _COLUMN_DRAG_TIP,
            T('«نسبة الالتقاط» = كم من الخسارة التقديرية ربطناها بعميل حقيقي؛ ارتفاعها يعني تحسّن تسجيل الطلب الضائع.',
              '"Capture rate" = how much of the estimated loss we tied to a real customer; higher means better recording.'),
        ],
        'related': ['demand.list', 'demand.recovery', 'purchasing.engine'],
        'tour': [
            {'target': 'demand-dashboard-days', 'label': T('7 · 14 · 30 · 60 · 90 يوم', '7 · 14 · 30 · 60 · 90 days'),
             'text': T('يغيّر فترة الأرقام والترتيبات في الصفحة كلها.', 'Changes the period for the numbers and rankings on the whole page.'),
             'more': T(
                 'كل الأرقام والقوائم تحت بتتحسب على الفترة دي.\n• 7 أو 14 يوم للمتابعة الأسبوعية، 30 لـ 90 يوم لقرارات الشراء.',
                 'All figures and lists below are calculated over this period.\n• 7 or 14 days for weekly follow-up, 30 to 90 days for purchasing decisions.')},
            {'target': 'demand-dashboard-new', 'label': T('+ تسجيل طلب جديد', '+ Record new request'),
             'text': T('يرجعك لقائمة الطلب الضائع عشان تسجّل طلب من هناك.', 'Takes you back to the lost-demand list to record a request there.'),
             'more': T(
                 'بيوديك لشاشة الطلب الضائع عشان تسجّل طلب عميل من هناك بـ «+ تسجيل طلب جديد».\n• اللوحة نفسها للتحليل بس.',
                 'Takes you to the lost-demand screen to record a customer request there with "+ Log new request".\n• The dashboard itself is for analysis only.')},
            {'target': 'demand-dashboard-kpis', 'label': T('إجمالي · تم التوريد · بيع ضائع · ...', 'Total · Fulfilled · Lost · ...'),
             'text': T('الطلبات ونسبة التوريد والبيع الضائع وقيمته المؤكدة والإيراد المسترد والمتابعات المتأخرة.',
                       'Requests, fulfilment rate, lost sales and their confirmed value, recovered revenue and overdue follow-ups.'),
             'when': T('«متابعات متأخرة» عالية = الفريق محتاج متابعة النهارده.', 'High "overdue follow-ups" = the team needs a push today.'),
             'more': T(
                 '• إجمالي الطلبات، ونسبة «تم التوريد»، و«بيع ضائع» ونسبته، و«قيمة مؤكدة ضائعة».\n• الصف التاني: النشط دلوقتي، الإيراد المُسترَد، المتابعات المتأخرة، وفرص الاسترداد المفتوحة.\nالمتابعات المتأخرة والفرص المفتوحة هي شغلك النهارده.',
                 '• Total requests, the "Fulfilled" rate, "Lost sales" and their share, and "Confirmed lost value".\n• Second row: active now, recovered revenue, overdue follow-ups and open recovery opportunities.\nOverdue follow-ups and open opportunities are today\'s work.')},
            {'target': 'demand-dashboard-top', 'label': T('الأكثر ضياعاً · الأكثر طلباً', 'Most lost · Most requested'),
             'text': T('أكتر الأصناف اللي ضاعت بيعتها، وأكتر الأصناف المطلوبة في كل الحالات.',
                       'The items whose sale was lost most, and the most requested items across all statuses.')},
            {'target': 'demand-dashboard-chronic', 'label': T('نقص مزمن · متوقفة مع طلب نشط', 'Chronic shortage · Discontinued'),
             'text': T('أصناف بتتطلب كتير ومش متوفرة، وأصناف متوقفة لسه عليها طلبات مفتوحة.',
                       'Items asked for often and not available, and discontinued items that still have open requests.'),
             'when': T('الطلبات على صنف متوقف: بلّغ العميل واقفلها.', 'Requests on a discontinued item: tell the customer and close them.'),
             'more': T(
                 '• «نقص مزمن»: صنف بيتطلب كتير ومش بيتوفّر — يتضاف للأوردر الدوري أو طلب تحويل.\n• «أصناف متوقفة مع طلب نشط»: اقفل الطلبات دي أو بلّغ العملاء إن الصنف مش متاح.',
                 '• "Chronic shortage": an item asked for often and not supplied — add it to the periodic order or request a transfer.\n• "Discontinued items with active requests": close those requests or tell customers the item is unavailable.')},
            {'target': 'demand-dashboard-reconciliation', 'label': T('مؤكد · تقديري · نسبة الالتقاط', 'Confirmed · Estimated · Capture rate'),
             'text': T('الخسارة المسجّلة باسم عميل مقابل تقدير محرك المشتريات. نسبة الالتقاط = قد إيه بنسجّل.',
                       'Loss recorded under a customer vs the purchasing engine estimate. Capture rate = how much we record.'),
             'open_hint': T('بيظهر لما يكون فيه تشغيل لمحرك المشتريات.', 'Shows once the purchasing engine has run.')},
            {'target': 'demand-dashboard-export', 'label': T('⬇ تصدير CSV', '⬇ Export CSV'),
             'text': T('ينزّل اقتراحات الشراء المدفوعة بطلب العملاء في ملف CSV.', 'Downloads the customer-driven purchase suggestions as a CSV file.'),
             'open_hint': T('قسم «اقتراحات الشراء» بيظهر لما يكون فيه اقتراحات.', 'The "purchase suggestions" section shows when there are suggestions.')},
            {'target': 'demand-dashboard-push-purchasing', 'label': T('📦 إرسال للمشتريات', '📦 Send to purchasing'),
             'text': T('يحوّل كل الاقتراحات لتنبيهات «طلب شراء مقترح» في لوحة المشتريات. الصنف اللي له تنبيه مفتوح بيتخطّى.',
                       'Turns all suggestions into "suggested purchase" alerts on the procurement hub. Items with an open alert are skipped.'),
             'warn': T('بيبعت كل الاقتراحات مش الـ 15 الظاهرين بس. المدير والمشتريات بس يقدروا.',
                       'It sends all suggestions, not just the 15 shown. Only admin and purchasing may do it.'),
             'open_hint': T('قسم «اقتراحات الشراء» لما يكون فيه اقتراحات.', 'The "purchase suggestions" section, when there are suggestions.')},
            {'target': 'demand-dashboard-suggestions', 'label': T('⬇ تصدير CSV · 📦 إرسال للمشتريات', '⬇ Export CSV · 📦 Send to purchasing'), 'when': T('لما يكون فيه اقتراحات شراء من طلبات العملاء.', 'When there are purchase suggestions from customer requests.'),  # from the GitHub-side tour
             'text': T('في «اقتراحات الشراء»: «⬇ تصدير CSV» أو «📦 إرسال للمشتريات» — بيظهر لو فيه اقتراحات.',
                       'In "Purchase suggestions": "⬇ Export CSV" or "📦 Send to purchasing" — shown when there are suggestions.'),
             'more': T(
                 'أصناف طلبها عملاء حقيقيون (مفتوحة + ضائعة) مرتّبة بالقيمة الضائعة المؤكدة.\n• «⬇ تصدير CSV» بينزّل القائمة.\n• «📦 إرسال للمشتريات» بيبعتها اقتراحات شراء للوحة المشتريات — المشتريات هي اللي بتقرر تطلب ولا لأ.',
                 'Items real customers asked for (open + lost), sorted by confirmed lost value.\n• "⬇ Export CSV" downloads the list.\n• "📦 Send to purchasing" sends them as purchase suggestions to the purchasing board — purchasing decides whether to order.')},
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
        'key': 'demand.recovery',
        'routes': ['/demand/recovery'],
        'title': T('قائمة الاسترداد (عاد للمخزون)', 'Recovery queue (back in stock)'),
        'summary': T(
            'عملاء طلبوا أصنافاً نفدت ثم عادت للمخزون — تظهر هنا تلقائياً بعد المزامنة مرتبة بالقيمة، لتتواصل معهم وتسترد البيعة. '
            'أعلى الصفحة: الإيراد المسترد خلال 30 يوماً، معدل الاسترداد، وقيمة الفرص المفتوحة.',
            'Customers who asked for items that ran out and are now back in stock — they appear here automatically after the sync, '
            'sorted by value, so you can contact them and recover the sale. At the top: recovered revenue (30 days), recovery rate and open opportunity value.'),
        'audience': T('مركز الاتصال والصيادلة.', 'Call center and pharmacists.'),
        'steps': [
            T('ابدأ بأعلى قيمة. اضغط «واتساب» لفتح المحادثة مع العميل وتسجيل التواصل تلقائياً (يظهر لو له رقم).',
              'Start with the highest value. Press "WhatsApp" to open the chat with the customer and log the contact automatically (shown when there is a number).'),
            T('لو العميل يريد الصنف: «حجز» يحوّل الطلب لحجز له (حسب صلاحية إنشاء الحجوزات).',
              'If the customer wants it: "Reserve" turns it into a reservation for them (needs reservation-create permission).'),
            T('لو اشترى فعلاً: «استرداد» وأكّد الإيراد المسترد (القيمة المقترحة = السعر المجمّد × الكمية، عدّلها لتطابق الفاتورة).',
              'If they bought: "Recover" and confirm the recovered revenue (suggested = frozen price × qty; adjust to match the invoice).'),
            T('لو رفض: زر «🔕» (رفض التواصل بخصوص هذا الصنف) مع السبب (لم يعد بحاجته، انتقل…).',
              'If they decline: the "🔕" button (customer declined about this item) with the reason (no longer needed, moved…).'),
            T('للأصناف التي لن تكون فرصة حقيقية (غير متوفرة في مصر، متوقفة، غير مسموح بيعها): زر «🚫» (استبعاد) — لمن لديه صلاحية الاعتماد.',
              'For items that are not a real opportunity (unavailable in Egypt, discontinued, not allowed): the "🚫" button (exclude) — for those with approval permission.'),
        ],
        'related': ['demand.dashboard', 'demand.list'],
        'tour': [
            {'target': 'demand-recovery-kpis', 'label': T('إيراد مُسترَد · معدل الاسترداد · ...', 'Recovered · Rate · ...'),
             'text': T('الإيراد المسترد آخر 30 يوم، ومعدل الاسترداد، وعدد وقيمة الفرص المفتوحة.',
                       'Recovered revenue for the last 30 days, the recovery rate, and the count and value of open opportunities.'),
             'more': T(
                 '• «إيراد مُسترَد (30 يوم)» وعدد البيعات المستردة.\n• «معدل الاسترداد» من الأصناف اللي رجعت للمخزون.\n• «فرص مفتوحة» و«قيمة الفرص المفتوحة»: اللي لسه مستني تواصل.',
                 '• "Recovered revenue (30 days)" and the number of recovered sales.\n• "Recovery rate" of items that came back in stock.\n• "Open opportunities" and "Open opportunity value": what is still waiting for contact.'),
         },
            {'target': 'demand-recovery-queue', 'label': T('فرص الاسترداد', 'Recovery opportunities'),
             'text': T('عملاء طلبوا صنف ورجع للمخزون، مرتبين بالقيمة. بيظهروا لوحدهم بعد المزامنة.',
                       'Customers whose item is back in stock, sorted by value. They appear on their own after the sync.'),
             'when': T('ابدأ من فوق — أعلى قيمة الأول.', 'Start at the top — highest value first.'),
             'open_hint': T('بيظهر لما يكون فيه فرص استرداد.', 'Shows when there are recovery opportunities.'),
             'more': T(
                 'كل صف: العميل وتليفونه ورقم الطلب، الصنف والكمية، الفرع، المخزون المتاح، القيمة، وأيام الانتظار.\n• ابدأ بأعلى قيمة والأقدم.\n• «🔕» لو العميل مش عايز يتابع الصنف، و«🚫» لاستبعاد صنف مش فرصة حقيقية (للي عنده صلاحية الاعتماد).',
                 'Each row: the customer, phone and request number, the item and quantity, branch, available stock, value and days waiting.\n• Start with the highest value and the oldest.\n• "🔕" if the customer no longer wants the item, and "🚫" to exclude an item that is not a real opportunity (for those with approval permission).')},
            {'target': 'demand-recovery-whatsapp', 'label': T('واتساب', 'WhatsApp'),
             'text': T('يفتح محادثة واتساب مع العميل ويسجّل إنك تواصلت.', 'Opens a WhatsApp chat with the customer and records that you contacted them.'),
             'warn': T('التواصل بيتسجل أول ما تضغط — ابعت الرسالة فعلاً.', 'The contact is recorded as soon as you click — really send the message.'),
             'open_hint': T('بيظهر لما يكون للعميل رقم موبايل صالح.', 'Shows when the customer has a valid mobile number.'),
             'more': T(
                 'بيفتح محادثة واتساب مع العميل في تبويب جديد، وفي نفس الوقت بيسجّل إنك تواصلت معاه.\n• بيظهر بس لو للعميل رقم صالح.',
                 'Opens a WhatsApp chat with the customer in a new tab and records at the same time that you contacted them.\n• Shown only when the customer has a valid number.')},
            {'target': 'demand-recovery-reserve', 'label': T('حجز', 'Reserve'),
             'text': T('يحوّل الصنف لحجز للعميل ويفتح الحجز الجديد.', 'Turns the item into a reservation for the customer and opens the new reservation.'),
             'when': T('لما العميل يقول «جهّزهولي».', 'When the customer says "keep it for me".'),
             'warn': T('بيعمل حجز حقيقي — ماتضغطش مرتين.', 'It creates a real reservation — do not press it twice.'),
             'open_hint': T('بيظهر لمن له صلاحية «إنشاء» على الحجوزات.', 'Shows for users with "create" permission on reservations.'),
             'more': T(
                 'لو العميل عايز الصنف: بيعمل حجز باسم العميل للصنف ده ويفتح صفحة الحجز على طول.\n• بيظهر ويشتغل بس لو عندك صلاحية إنشاء الحجوزات (السيرفر بيتحقق).\n• بعدها الحجز بيمشي في موديول الحجوزات العادي.',
                 'If the customer wants the item: creates a reservation for them for this item and opens the reservation page.\n• Shown and allowed only with reservation-create permission (the server checks).\n• From then on it follows the normal reservations module.')},
            {'target': 'demand-recovery-recover', 'label': T('استرداد', 'Recover'),
             'text': T('يفتح نافذة تأكيد استرداد البيعة بالإيراد.', 'Opens the window to confirm the recovered sale and its revenue.'),
             'when': T('بعد ما العميل اشترى الصنف فعلاً.', 'After the customer really bought the item.'),
             'more': T(
                 'لما العميل يشتري فعلاً: بيفتح «💰 تأكيد استرداد البيعة» بقيمة مقترحة (السعر المجمّد × الكمية).\n• عدّل القيمة عشان تطابق الفاتورة الفعلية ثم «تأكيد الاسترداد».\n• الصنف بيتعلّم «تم الاسترداد» ويتحسب في الإيراد المسترد ويختفي من القائمة.',
                 'When the customer actually buys: opens "💰 Confirm sale recovery" with a suggested value (frozen price × quantity).\n• Adjust the value to match the real invoice, then "Confirm recovery".\n• The item is marked "Recovered", counts in recovered revenue and leaves the list.')},
            {'target': 'demand-recovery-recover-confirm', 'label': T('تأكيد الاسترداد', 'Confirm recovery'),
             'text': T('يسجّل البيعة مستردة ويشيلها من القائمة. القيمة المقترحة من السعر المجمّد × الكمية.',
                       'Records the sale as recovered and removes it from the queue. The suggested value is frozen price × quantity.'),
             'warn': T('عدّل القيمة لتطابق الفاتورة الفعلية — الرقم ده بيدخل تقارير الإيراد.',
                       'Adjust the value to match the real invoice — this number goes into revenue reports.'),
             'open_hint': T('اضغط «استرداد» على أي سطر.', 'Press "Recover" on any row.')},
            {'target': 'demand-recovery-opt-out', 'label': T('🔕', '🔕'),
             'text': T('العميل مش عايز يتابع الصنف ده: اختار السبب و«تأكيد»، فيخرج من القائمة.',
                       'The customer no longer wants this item: pick the reason and "Confirm", and it leaves the queue.'),
             'when': T('بعد أول محاولة تواصل بس.', 'Only after a first contact attempt.')},
            {'target': 'demand-recovery-disqualify', 'label': T('🚫', '🚫'),
             'text': T('يستبعد صنف مش فرصة حقيقية (مش متوفر في مصر، متوقف، ممنوع بيعه...) مع السبب.',
                       'Excludes an item that is not a real opportunity (unavailable in Egypt, discontinued, not allowed...) with a reason.'),
             'warn': T('بيخرّج الصنف من الاسترداد ومن الإحصائيات — للأسباب الحقيقية بس.', 'It removes the item from recovery and the statistics — only for a real reason.'),
             'open_hint': T('بيظهر لمن له صلاحية «اعتماد» على الطلب الضائع.', 'Shows for users with "approve" permission on lost demand.')},
            {'target': 'demand-recovery-dashboard', 'label': T('📊 لوحة الطلب الضائع', '📊 Lost demand dashboard'),
             'text': T('يفتح لوحة التحليلات.', 'Opens the analytics dashboard.')},
            {'target': 'demand-recovery-header', 'label': T('🔔 قائمة الاسترداد — عاد للمخزون', '🔔 Recovery list — back in stock'), 'when': T('لما تحب تكلّم عملاء رجع لهم الصنف.', 'When you want to call customers whose item is back.'),  # from the GitHub-side tour
             'text': T('«قائمة الاسترداد»: عملاء طلبوا أصناف نفدت ورجعت للمخزون — بيظهروا هنا تلقائياً بعد المزامنة.',
                       '"Recovery queue": customers who asked for items that ran out and are back in stock — they appear here automatically after sync.'),
             'more': T(
                 'الشاشة دي شغل يومي للكول سنتر والصيادلة: كل صف عميل صنفه رجع للمخزون.\n• بتتحدث لوحدها بعد المزامنة.\n• الهدف: تكلّم العميل بسرعة وترجّع البيعة.',
                 'This screen is daily work for the call center and pharmacists: each row is a customer whose item is back in stock.\n• It updates by itself after the sync.\n• The goal: contact the customer quickly and win the sale back.')},
        ],
        'hints': [
            {'target': 'demand-recovery-reason-confirm', 'label': T('تأكيد · استبعاد', 'Confirm · Exclude'),
             'text': T('يحفظ السبب: «رفض التواصل» يوقف الاتصال بالعميل على الصنف ده، و«استبعاد» يشيل الصنف من القائمة.', 'Saves the reason: "opt-out" stops contacting the customer about this item; "exclude" drops it from the queue.'),
             'warn': T('بعدها العميل مش هيتصل بيه ولا هيوصله واتساب على الصنف ده. اتأكد من رغبته الأول.', 'After this the customer is not called or messaged about this item. Confirm their wish first.'),
             'open_hint': T('اضغط «🔕» أو «🚫» على أي سطر.', 'Press "🔕" or "🚫" on any row.')},
        ],
        'tips': [_COLUMN_DRAG_TIP],
        'updated': '2026-12-17',
        'change_note': T('الأعمدة بقت تتحرك: اسحب عنوان العمود لمكان تاني (أو Alt+←/→) والترتيب بيتحفظ ليك؛ «استعادة الترتيب» يرجّعه للأصل.', 'Columns can now be moved: drag a header to a new place (or Alt+←/→); the order is saved for you, and «استعادة الترتيب» restores it.'),
    },
    {
        'key': 'demand.mobile_list',
        'routes': ['/m/demand'],
        'title': T('الطلب الضائع (موبايل)', 'Lost demand (mobile)'),
        'summary': T('قائمة طلبات فرعك على الموبايل مع شرائح الحالة وعلامة تجاوز SLA، وزر لتسجيل طلب من على الكاونتر.',
                     'Your branch\'s requests on the phone with status chips and SLA-breach flags, and a button to record a request at the counter.'),
        'audience': T('موظفو الفروع، وكل من له صلاحية الطلب الضائع.', 'Branch staff, and anyone with lost-demand access.'),
        'steps': [
            T('زر «تسجيل طلب ضائع» لتسجيل الطلب فوراً أمام العميل.', '"Record lost demand" to record the request in front of the customer.'),
            T('اضغط طلباً لعرض تفاصيله وكتابة ملاحظة.', 'Tap a request to see it and add a note.'),
        ],
        'tips': [T('تغييرات المراحل المتقدمة تتم من شاشة الكمبيوتر؛ الموبايل للتسجيل السريع والمتابعة.',
                   'Advanced stage changes are done on the desktop; the phone is for quick recording and follow-up.')],
        'related': ['demand.mobile_new'],
        'tour': [
            {'target': 'demand-mobile-list-filters', 'label': T('جديد · الكل · متابعة · ...', 'New · All · Follow-up · ...'),
             'text': T('يحصر الطلبات في حالة واحدة. القائمة بتفتح على «جديد».', 'Limits the requests to one status. The list opens on "New".'),
             'more': T(
                 'شرائح الحالة: «جديد» (الافتراضي)، الكل، متابعة، انتظار مخزون، تم التسليم، ضائعة.\n• ابدأ بـ «جديد» — دي اللي محتاجة حد يمسكها.',
                 'Status chips: "New" (the default), all, follow-up, waiting for stock, fulfilled, lost.\n• Start with "New" — those need someone to take them.'),
         },
            {'target': 'demand-mobile-list-list', 'label': T('قائمة الطلبات', 'Requests list'),
             'text': T('طلبات فرعك، الأحدث الأول. «تحميل المزيد» تحت لو فيه أكتر.', 'Your branch requests, newest first. "Load more" at the bottom if there are more.'),
             'when': T('بعد ما تختار الشريحة فوق. «تحميل المزيد» لو بتدوّر على طلب أقدم.', 'After choosing a chip above. Use "Load more" for an older request.'),
             'open_hint': T('بيظهر لما يكون فيه طلبات في الحالة المختارة.', 'Shows when there are requests in the chosen status.'),
             'more': T(
                 'طلبات الطلب الضائع اللي بتطابق الفلتر، والأحدث فوق.\n• «تحميل المزيد» في الآخر لو فيه طلبات أكتر.',
                 'The lost-demand requests matching the filter, newest on top.\n• "Load more" at the end when there are more requests.'),
         },
            {'target': 'demand-mobile-list-card', 'label': T('كارت الطلب', 'Request card'),
             'text': T('اضغط الطلب يفتح تفاصيله. كلمة SLA الحمرا = الطلب متأخر.', 'Tap a request to open it. A red SLA word = the request is late.'),
             'when': T('لما العميل يتابع طلبه، أو جه الدور تكلّمه.', 'When the customer follows up, or it is time to call them.'),
             'open_hint': T('بيظهر لما يكون فيه طلبات في الحالة المختارة.', 'Shows when there are requests in the chosen status.'),
             'more': T(
                 'الكارت فيه رقم الطلب والحالة، و«SLA» بالأحمر لو الطلب اتأخر.\n• اضغطه يفتح التفاصيل: الاتصال بالعميل والأصناف والملاحظات.',
                 'The card shows the request number and status, and a red "SLA" if the request is late.\n• Tap it to open the details: call the customer, the items and the notes.'),
         },
            {'target': 'demand-mobile-list-new', 'label': T('+', '+'),
             'text': T('يفتح نموذج تسجيل طلب ضائع جديد.', 'Opens the form to record a new lost-demand request.'),
             'when': T('على الكاونتر والعميل قدامك.', 'At the counter with the customer in front of you.'),
             'more': T(
                 'بيفتح نموذج سريع لتسجيل الطلب قدام العميل على الكاونتر.\n• الهاتف إجباري، والأصناف من البحث أو مكتوبة يدوي.',
                 'Opens a quick form to record the request in front of the customer at the counter.\n• The phone is required; items come from search or are typed in.')},
        ],
        'updated': '2026-11-19',
        'change_note': T('التبويب يظهر الآن لكل من له صلاحية الطلب الضائع في مصفوفة الصلاحيات', 'The tab now shows for everyone the permission matrix gives lost-demand access'),
    },
    {
        'key': 'demand.mobile_new',
        'routes': ['/m/demand/new'],
        'title': T('تسجيل طلب ضائع (موبايل)', 'Record lost demand (mobile)'),
        'summary': T('نسخة سريعة من نموذج تسجيل الطلب للموبايل: الهاتف إجباري، والأصناف من البحث أو مكتوبة يدوياً.',
                     'A quick phone version of the request form: phone required, items from search or typed manually.'),
        'audience': T('العاملون في الفرع.', 'Branch staff.'),
        'steps': [
            T('اكتب رقم هاتف العميل (والاسم اختيارياً).', 'Type the customer\'s phone (name optional).'),
            T('ابحث عن الصنف وأضفه، أو اكتب اسم صنف غير مكوَّد ثم «إضافة».', 'Search and add the item, or type an uncoded item name then "Add".'),
            T('الفرع يُختار تلقائياً (فرعك). حدد الأولوية والمصدر ثم «تسجيل الطلب».', 'The branch defaults to yours. Set priority and source, then "Record request".'),
        ],
        'tips': [T('لو دورك ما عندوش صلاحية الإنشاء هنا، الشاشة بتقول «ليس لديك صلاحية الإنشاء هنا» بدل النموذج — اطلب الصلاحية من المدير.', 'If your role has no create permission here, the screen says so instead of showing the form — ask your manager for the permission.'),
                 T('بعد ما تختار صنف، خانة البحث بتفضى وتفضل جاهزة — اكتب الصنف اللي بعده على طول من غير ما تدوس على حاجة.', 'After you pick an item the search box clears and stays ready — type the next item right away, no extra click.')],
        'tour': [
            {'target': 'demand-mobile-new-customer', 'label': T('👤 العميل', '👤 Customer'),
             'text': T('رقم الهاتف إجباري والاسم اختياري.', 'The phone is required and the name is optional.'),
             'warn': T('اقرأ الرقم على العميل قبل الحفظ — رقم غلط يعني بيعة ضايعة.', 'Read the number back before saving — a wrong number means a lost sale.'),
             'more': T(
                 '«رقم الهاتف» إجباري و«الاسم» اختياري.\n• الرقم ده اللي هنكلّم عليه العميل لما الصنف يرجع، فاتأكد منه.',
                 '"Phone number" is required and "Name" is optional.\n• This is the number we call when the item is back, so double-check it.')},
            {'target': 'demand-mobile-new-items', 'label': T('💊 الأصناف المطلوبة *', '💊 Requested items *'),
             'text': T('ابحث عن الصنف واضغطه يتضاف للطلب.', 'Search for the item and tap it to add it to the request.'),
             'more': T(
                 'ابحث عن الصنف أو امسح الباركود وضيفه، أو اكتب اسم صنف غير مكوَّد واضغط «إضافة».\n• لازم صنف واحد على الأقل.',
                 'Search or scan the item and add it, or type an uncoded item name and press "Add".\n• At least one item is required.')},
            {'target': 'demand-mobile-new-manual', 'label': T('إضافة', 'Add'),
             'text': T('لصنف مش في الكتالوج: اكتب اسمه في الخانة جنبه واضغط «إضافة».', 'For an item not in the catalogue: type its name in the box beside it and press "Add".')},
            {'target': 'demand-mobile-new-lines', 'label': T('الأصناف المضافة', 'Added items'),
             'text': T('الأصناف المضافة: عدّل الكمية أو 🗑 للحذف.', 'The added items: change the quantity or 🗑 to remove.'),
             'when': T('قبل «✅ تسجيل الطلب» — راجع الكميات واحذف أي صنف اتضاف غلط.', 'Before "✅ Record request" — check quantities and remove anything added by mistake.'),
             'open_hint': T('بيظهر بعد إضافة أول صنف.', 'Shows after the first item is added.'),
             'more': T(
                 'الأصناف اللي ضفتها، وجنب كل صنف كوده (أو «غير مكوَّد») وخانة الكمية.\n• عدّل الكمية أو شيل الصنف قبل التسجيل.',
                 'The items you added, each with its code (or "uncoded") and a quantity box.\n• Change the quantity or remove the item before recording.'),
         },
            {'target': 'demand-mobile-new-details', 'label': T('الفرع · الأولوية · المصدر', 'Branch · Priority · Source'),
             'text': T('الفرع هو فرعك (أي دور له صلاحية كل الفروع يختاره). حدد الأولوية والمصدر وأي ملاحظة.',
                       'The branch is yours (any role with all-branch access chooses it). Set the priority, source and any note.'),
             'more': T(
                 '• الفرع بيتحط فرعك تلقائياً (بعض الأدوار تقدر تختار فرع تاني).\n• اختار الأولوية والمصدر بالضغط، وضيف ملاحظات لو فيه تفاصيل.',
                 '• The branch is set to yours automatically (some roles can pick another).\n• Tap to choose the priority and the source, and add notes if there are details.')},
            {'target': 'demand-mobile-new-submit', 'label': T('✅ تسجيل الطلب', '✅ Record request'),
             'text': T('يحفظ الطلب ويفتح تفاصيله. لو النت مقطوع بيتحفظ ويتبعت لما يرجع.',
                       'Saves the request and opens it. If you are offline it is queued and sent when you reconnect.'),
             'more': T(
                 'بيسجّل الطلب ويفتح صفحته.\n• لو النت قاطع الطلب بيتحفظ على الجهاز ويتبعت لوحده لما النت يرجع، وبترجع للقائمة.\n• «إلغاء» يرجعك من غير حفظ.',
                 'Records the request and opens its page.\n• If offline, the request is kept on the device and sent automatically when the connection returns, and you go back to the list.\n• "Cancel" goes back without saving.')},
        ],
        'hints': [
            {'target': 'demand-mobile-new-line-delete', 'label': T('🗑', '🗑'),
             'text': T('يشيل الصنف ده من الطلب قبل الحفظ.', 'Removes this item from the request before saving.'),
             'warn': T('مفيش رسالة تأكيد — لو شلته غلط ضيفه تاني من البحث.', 'There is no confirmation — if you remove it by mistake, add it again from search.'),
             'open_hint': T('أضف صنف الأول.', 'Add an item first.')},
            {'target': 'item-search-advanced',
             'label': T('🔍 بحث متقدم (Ctrl+F1)', '🔍 Advanced search (Ctrl+F1)'),
             'text': T('يفتح البحث المتقدم عن الأصناف بفلاتر أكتر، والصنف اللي تختاره يتحط في خانة الكود.', 'Opens the advanced item search with more filters; the item you choose fills the code box.'),
             'open_hint': T('«▼ الأصناف» ← «+ إضافة صنف».', '"▼ Items" → "+ Add item".')},
            {'target': 'item-search-change',
             'label': T('✕ تغيير', '✕ Change'),
             'text': T('يلغي الصنف المختار ويرجّع خانة البحث عشان تختار صنف تاني.', 'Clears the chosen item and brings the search box back so you can pick another.'),
             'when': T('لو اخترت صنف غلط أو العميل غيّر رأيه.', 'When you picked the wrong item or the customer changed their mind.')},
        ],
        'updated': '2026-11-20',
        'change_note': T('اللي ما عندوش صلاحية الإنشاء بيشوف سطر هادي بدل نموذج كان السيرفر هيرفضه، وزر «جديد هنا؟» بقى فوق تحت العنوان على الموبايل · اختيار الفرع لأي دور له صلاحية كل الفروع',
                         'Without the create permission you see a calm line instead of a form the server would refuse; on the phone the «New here?» chip now sits at the top, under the header · Any role with all-branch access picks the branch'),
    },
    {
        'key': 'demand.mobile_detail',
        'routes': ['/m/demand/:id'],
        'title': T('تفاصيل الطلب (موبايل)', 'Request details (mobile)'),
        'summary': T('عرض الطلب على الموبايل: العميل (اضغط للاتصال)، الأصناف، الحالة، وسجل الملاحظات مع إمكانية الكتابة.',
                     'The request on the phone: the customer (tap to call), items, status and the notes thread where you can write.'),
        'audience': T('العاملون في الفرع.', 'Branch staff.'),
        'steps': [T('اتصل بالعميل من الزر، ثم اكتب نتيجة التواصل في الملاحظات.', 'Call the customer from the button, then write the outcome in the notes.')],
        'tour': [
            {'target': 'demand-mobile-detail-back', 'label': T('الرجوع للقائمة', 'Back to the list'),
             'text': T('يرجعك لقائمة الطلب الضائع.', 'Takes you back to the lost-demand list.'),
             'more': T(
                 'بيرجّعك لقائمة الطلبات على الموبايل.\n• الملاحظة اللي كتبتها بتفضل محفوظة على الطلب.',
                 'Takes you back to the requests list on the phone.\n• Any note you wrote stays saved on the request.'),
         },
            {'target': 'demand-mobile-detail-header', 'label': T('رقم الطلب وحالته', 'Request number and status'),
             'text': T('رقم الطلب وحالته، وSLA بالأحمر لو متأخر.', 'The request number and status, with a red SLA if it is late.'),
             'when': T('أول ما تفتح الطلب — SLA بالأحمر معناه إنه متأخر، اتحرك دلوقتي.', 'As soon as you open it — a red SLA means it is late; act now.'),
             'open_hint': T('افتح أي طلب من القائمة.', 'Open any request from the list.'),
             'more': T(
                 'رقم الطلب وحالته، و«SLA» بالأحمر لو اتأخر.\n• تغيير المراحل المتقدمة (تعيين، تم التوريد، بيع ضائع) بيتعمل من شاشة الكمبيوتر.',
                 'The request number and status, and a red "SLA" if it is late.\n• Advanced stage changes (assign, supplied, lost sale) are done on the desktop screen.'),
         },
            {'target': 'demand-mobile-detail-call', 'label': T('📞 رقم العميل', '📞 Customer number'),
             'text': T('اضغط يتصل بالعميل مباشرة من الموبايل.', 'Tap to call the customer straight from the phone.'),
             'when': T('بعد المكالمة اكتب النتيجة في الملاحظات تحت.', 'After the call, write the outcome in the notes below.'),
             'more': T(
                 'بيفتح الاتصال برقم العميل من الموبايل على طول.\n• بعد المكالمة اكتب النتيجة في «💬 الملاحظات» تحت عشان الكل يشوفها.',
                 'Starts a call to the customer\'s number straight from the phone.\n• After the call, write the outcome in "💬 Notes" below so everyone sees it.'),
         },
            {'target': 'demand-mobile-detail-info', 'label': T('العميل · الفرع · الأولوية · المصدر', 'Customer · Branch · Priority · Source'),
             'text': T('العميل والفرع والأولوية والمصدر وأي ملاحظات.', 'Customer, branch, priority, source and any notes.'),
             'when': T('قبل ما تكلّم العميل — اتأكد من الفرع واقرا الملاحظات.', 'Before calling the customer — check the branch and read the notes.'),
             'more': T(
                 'العميل والفرع والأولوية والمصدر، والقيمة المتوقعة والملاحظات لو موجودة.\n• للعرض — التعديل من شاشة الكمبيوتر.',
                 'Customer, branch, priority and source, plus the expected value and notes when present.\n• View only — editing is on the desktop screen.'),
         },
            {'target': 'demand-mobile-detail-items', 'label': T('الأصناف', 'Items'),
             'text': T('الأصناف المطلوبة وكمياتها.', 'The requested items and their quantities.'),
             'more': T(
                 'الأصناف المطلوبة بكمياتها.\n• قولها للعميل وانت بتأكد معاه الطلب.',
                 'The requested items with their quantities.\n• Read them to the customer while confirming the request.')},
            {'target': 'demand-mobile-detail-notes', 'label': T('💬 الملاحظات', '💬 Notes'),
             'text': T('اكتب نتيجة التواصل وابعتها؛ بتظهر في سجل الطلب على الكمبيوتر كمان.',
                       'Write the contact outcome and send it; it shows in the request log on the desktop too.'),
             'when': T('تغيير المرحلة (تعيين، تم التوريد، بيع ضائع) بيتعمل من الكمبيوتر.', 'Stage changes (assign, fulfilled, lost) are done on the desktop.')},
        ],
        'hints': [
            {'target': 'mchatter-send',
             'label': T('إرسال', 'Send'),
             'text': T('يضيف ملاحظتك لمحادثة المهمة باسمك ووقته. Enter بيعمل نفس الحاجة.', 'Adds your note to the task chat with your name and time. Enter does the same.'),
             'warn': T('الملاحظة بيشوفها الفريق ومفيش تعديل أو حذف لها من هنا.', 'The team sees the note and it cannot be edited or deleted from here.'),
             'open_hint': T('افتح أي مهمة واكتب في «اكتب ملاحظة...».', 'Open any task and type in "Write a note...".')},
        ],
        'updated': '2026-11-01',
        'change_note': T('شرح أوضح لكل زر في جولة «اعرض لي»', 'Clearer explanation of every button in the "Show me" tour'),
    },
]
