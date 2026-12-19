from . import T

# list cap fix (2026-12-19): long lists load in pages and say how many rows exist
_LIST_COUNT_TIP_PLAIN = T(
    'القوائم الطويلة بتتحمّل على دفعات: السطر تحت القائمة بيقول «المعروض س من ص» وزر «تحميل المزيد» يجيب الدفعة اللي بعدها · أرقام الحالات المعلّمة «من المعروض» بتعدّ الصفوف المحمّلة بس، مش الإجمالي. لما كل الصفوف تتحمّل السطر بيعرض الإجمالي بس.',
    'Long lists load in pages: the line under the list says "Shown n of N" and "Load more" brings the next batch · numbers marked "of the shown" count only the loaded rows, not the total. Once everything is loaded the line shows only the total.')
_LIST_COUNT_TIP = T(
    'القوائم الطويلة بتتحمّل على دفعات: السطر تحت القائمة بيقول «المعروض س من ص» وزر «تحميل المزيد» يجيب الدفعة اللي بعدها، والتحديد بيفضل زي ما هو و«تحديد المعروض» بيحدد الصفوف المحمّلة بس · أرقام الحالات المعلّمة «من المعروض» بتعدّ الصفوف المحمّلة بس، مش الإجمالي. لما كل الصفوف تتحمّل السطر بيعرض الإجمالي بس.',
    'Long lists load in pages: the line under the list says "Shown n of N" and "Load more" brings the next batch; your ticks stay as they are and "Select shown" ticks the loaded rows only · numbers marked "of the shown" count only the loaded rows, not the total. Once everything is loaded the line shows only the total.')

# grid wave 2 (2026-12-17): movable columns — same wording as purchasing._COLUMN_DRAG_TIP
_COLUMN_DRAG_TIP = T(
    'اسحب عنوان أي عمود في الجدول لمكان تاني (أو Alt+← / Alt+→ من الكيبورد) — الترتيب بيتحفظ ليك انت بس، و«استعادة الترتيب» يرجّعه للأصل. ملفات Excel بتفضل بترتيبها الثابت.',
    'Drag any column header in a table to a new place (or Alt+← / Alt+→ on the keyboard) — the order is saved for you only, and «استعادة الترتيب» puts it back. Excel files keep their fixed order.')

# Longer explanations ("more") shared by the screen tours and the module tours.
TR_MORE_NEW_BTN = T(
    'استخدمه لما فرعك محتاج صنف موجود في فرع تاني (لحجز عميل أو نقص عندك).\n'
    '• بيفتح صفحة «طلب تحويل مخزون جديد»: الفرعين، الأصناف بالكميات، والملاحظات.\n'
    '• الطلب نفسه مش بيحرّك مخزون — الحركة الفعلية بتحصل لما الفرع المصدر يصدر التحويل في SOFTECH.',
    'Use it when your branch needs an item that another branch has (for a customer reservation or a shortage).\n'
    '• It opens the "New stock transfer request" page: both branches, items with quantities, and notes.\n'
    '• The request itself moves no stock — the real movement happens when the supplying branch issues the transfer in SOFTECH.')
TR_MORE_TABS = T(
    'كل تبويب حالة بيعرض الطلبات اللي في المرحلة دي:\n'
    '• «مسوداتي»: لسه ما اتقدمتش، و«يحتاج تعديل»: الفرع المصدر رجّعها بملاحظات.\n'
    '• «بانتظار الموافقة»: لو فرعك هو المصدر، دي طلبات فروع تانية مستنياك.\n'
    '• «معتمد» ← «تم الإرسال للـ ERP» ← «مكتمل»، و«ملغي» للي اتلغى.',
    'Each status tab shows the requests at that stage:\n'
    '• "My drafts": not submitted yet, and "Needs revision": the supplying branch sent it back with notes.\n'
    '• "Waiting for approval": if your branch is the supplier, these are other branches waiting on you.\n'
    '• "Approved" → "Sent to ERP" → "Completed", and "Cancelled" for cancelled ones.')
TR_MORE_SEARCH = T(
    'اكتب رقم الطلب عشان توصله على طول.\n'
    '• جنبه فلاتر الفرع الطالب والفرع المصدر والتاريخ لو عايز تضيّق القائمة.',
    'Type the request number to jump straight to it.\n'
    '• Next to it are requesting-branch, supplying-branch and date filters to narrow the list.')
TR_MORE_VIEW = T(
    '• «☰ قائمة»: جدول فيه رقم الطلب والفرعين والأصناف والحالة ومين عمله.\n'
    '• «⬛ كانبان»: أعمدة حسب الحالة، تشوف فيها الشغل ماشي فين بنظرة واحدة.\n'
    'العرض بس اللي بيتغيّر — مفيش حاجة بتتحفظ.',
    '• "☰ List": a table with request number, both branches, items, status and who created it.\n'
    '• "⬛ Kanban": columns by status, to see where the work stands at a glance.\n'
    'Only the view changes — nothing is saved.')
TR_MORE_TABLE = T(
    'كل صف طلب تحويل: الرقم، الفرع الطالب، الفرع المصدر، عدد الأصناف، الحالة ومين عمله.\n'
    '• اضغط الصف عشان تفتح التفاصيل — هناك الأزرار المتاحة لك حسب فرعك والحالة.',
    'Each row is a transfer request: number, requesting branch, supplying branch, item count, status and creator.\n'
    '• Click the row to open its details — the buttons there depend on your branch and the status.')
TR_MORE_OPEN = T(
    'افتح أي طلب عشان تكمّل الجولة على صفحة تفاصيله.\n'
    '• صفحة التفاصيل فيها الفرعين والأصناف وأزرار الخطوة الجاية والمحادثة.\n'
    '• لو القائمة فاضية اضغط «إنهاء».',
    'Open any request to continue the tour on its detail page.\n'
    '• The detail page has both branches, the items, the next-step buttons and the chat.\n'
    '• If the list is empty, press "End".')
TR_MORE_BRANCHES = T(
    '• «الفرع الطالب»: الفرع اللي محتاج الصنف (فرعك عادةً).\n'
    '• «الفرع المصدر (يمتلك المخزون)»: الفرع اللي هيبعت.\n'
    'الاتنين إجباريين ومينفعش يكونوا نفس الفرع. اختار المصدر بدري عشان رصيده يظهر جنب كل صنف.',
    '• "Requesting branch": the branch that needs the item (usually yours).\n'
    '• "Supplying branch (has the stock)": the branch that will send.\n'
    'Both are required and cannot be the same branch. Pick the supplier early so its stock shows next to each item.')
TR_MORE_ITEMS = T(
    'ابحث بالاسم أو الكود أو الباركود (القارئ الضوئي شغال) وضيف كل صنف، واكتب الكمية لكل واحد (إجبارية).\n'
    '• تحت كل صنف بيظهر رصيده في الفرع المصدر وفي باقي الفروع اللي عندها منه.\n'
    '• لو ظهر «لا يوجد مخزون في أي فرع» التحويل مش هيفيد — سجّله طلب ضائع أو نقص للمشتريات.',
    'Search by name, code or barcode (the scanner works), add each item and enter its quantity (required).\n'
    '• Under each item its stock at the supplying branch and other branches that have it is shown.\n'
    '• If "no stock in any branch" appears, a transfer will not help — record lost demand or a shortage for purchasing.')
TR_MORE_NOTES = T(
    'اكتب سبب الطلب أو أي تفاصيل للفرع المصدر (مثلاً: لحجز عميل، نقص متكرر، مستعجل).\n'
    '• اختياري، بس بيساعد الفرع المصدر يقرر بسرعة.',
    'Write the reason or any details for the supplying branch (e.g. for a customer reservation, repeated shortage, urgent).\n'
    '• Optional, but it helps the supplying branch decide quickly.')
TR_MORE_SENDNOW = T(
    '• من غير العلامة: الزر بيبقى «💾 حفظ كمسودة» والطلب بيتحفظ عندك من غير ما يوصل للفرع المصدر.\n'
    '• بالعلامة: الزر بيبقى «📤 حفظ وتقديم» والطلب بيروح «بانتظار الموافقة» عند الفرع المصدر على طول.',
    '• Unticked: the button reads "💾 Save as draft" and the request is kept with you without reaching the supplying branch.\n'
    '• Ticked: the button reads "📤 Save & submit" and the request goes straight to "Waiting for approval" at the supplying branch.')
TR_MORE_SUBMIT = T(
    'بيتأكد من الفرعين والأصناف والكميات قبل الحفظ.\n'
    '• المسودة بترجعك للقائمة، و«حفظ وتقديم» بيفتح صفحة الطلب الجديد.\n'
    '• المسودة تقدر تعدّلها وتقدّمها بعدين بـ «تقديم الطلب».',
    'It checks the branches, items and quantities before saving.\n'
    '• A draft takes you back to the list, and "Save & submit" opens the new request\'s page.\n'
    '• A draft can be edited and submitted later with "Submit".')
TR_MORE_DHEADER = T(
    'رقم الطلب وحالته، وتحتهم من أنهي فرع لأنهي فرع ومين عمله وإمتى.\n'
    '• لو التحويل اتصدر في SOFTECH بيظهر زر «🚛 قيد النقل ← رقم المستند» يفتح الشحنة في شاشة «قيد النقل».',
    'The request number and status, with from which branch to which, who created it and when.\n'
    '• Once the transfer is issued in SOFTECH a "🚛 In transit ← document number" button opens the shipment on the "In transit" screen.')
TR_MORE_DDETAILS = T(
    'الفرع الطالب والمصدر، الحالة، مين أنشأه ومين راجعه، ومرجع ERP لو اتكتب.\n'
    '• تحته قسم «مطابقة مستند ERP» بيقولك المستند في SOFTECH مطابق ولا جزئي ولا مش موجود.\n'
    '• المطابقة بتدوّر على صرف التبادل (125) في الفرع المصدر. لو الرقم لقيته تحت فرع تاني بس، النتيجة «جزئي» — راجعه بنفسك؛ '
    'ولو في أكتر من فرع تاني، النتيجة «غير موجود».',
    'Requesting and supplying branch, status, who created and who reviewed it, and the ERP reference if entered.\n'
    '• Below it the "ERP document match" section tells you whether the SOFTECH document is matched, partial or missing.\n'
    '• The match looks for the transfer issue (125) at the supplying branch. If the number is found only under another branch, '
    'the result is "Partial" — check it yourself; if it is at more than one other branch, the result is "Not found".')
TR_MORE_DITEMS = T(
    'الأصناف بالكمية المطلوبة، والمعتمدة بعد الموافقة، والمستلمة بعد تأكيد الاستلام.\n'
    '• قارن المعتمد بالمستلم — أي فرق محتاج متابعة بين الفرعين.',
    'The items with the requested quantity, the approved quantity after approval, and the received quantity after receipt is confirmed.\n'
    '• Compare approved with received — any gap needs follow-up between the branches.')
TR_MORE_DACTIONS = T(
    '«طباعة» و«واتساب» لمشاركة الطلب، وبعدهم أزرار الخطوة الجاية — بتظهر بس اللي مسموح لك حسب فرعك والحالة:\n'
    '• الفرع الطالب: «تقديم الطلب»، «إلغاء الطلب» (قبل الاعتماد)، و«🏁 تأكيد الاستلام».\n'
    '• الفرع المصدر: «اعتماد»، «رفض» بسبب، «✏️ طلب تعديل»، «🚀 إرسال للـ ERP» بعد إصدار التحويل في SOFTECH، و«🚚 تسجيل الإرسال» باسم المندوب.\n'
    '«إرسال للـ ERP» بيسجّل الحالة والمرجع هنا بس — مش بيكتب في SOFTECH.',
    '"Print" and "WhatsApp" to share the request, then the next-step buttons — only those allowed for your branch and the status show:\n'
    '• Requesting branch: "Submit", "Cancel request" (before approval), and "🏁 Confirm receipt".\n'
    '• Supplying branch: "Approve", "Reject" with a reason, "✏️ Request changes", "🚀 Send to ERP" after issuing the transfer in SOFTECH, and "🚚 Record dispatch" with the courier name.\n'
    '"Send to ERP" only records the status and reference here — it does not write to SOFTECH.')
TR_MORE_APPROVE = T(
    'زر «اعتماد ← إدخال يدوي» في لوحة «تجهيز التحويل» تحت الأصناف. في خانة الكمية تكتب المعتمد لكل صنف (ممكن أقل من المطلوب).\n'
    '• بيحوّل الطلب لـ «معتمد» — ومش بيحجز ولا يحرّك مخزون. لو مش مسموح لك بيظهر السبب تحت اللوحة.\n'
    '• كل من حفظ تشغيلات الطلب أو قدّمه مايعتمدهوش. والمعتمِد يقدر يلغي تحويل «تم التجهيز» بسبب مكتوب (زر «إلغاء التحويل»). بعد الاعتماد الفرع المصدر يجهّز الشحنة (✓ تم التجهيز) ثم تصدر التحويل في SOFTECH.',
    'The "Approve → manual entry" button in the "Transfer preparation" panel under the items. In each quantity box type the approved figure (may be lower than requested).\n'
    '• It moves the request to "Approved" — it does not reserve or move stock. If you are not allowed, the reason shows under the panel.\n'
    '• Anyone who saved lots or submitted the request cannot approve it; an approver may cancel a Packed transfer with a written reason ("Cancel transfer"). After approval the supplying branch packs the shipment (✓ Packed), then you issue the transfer in SOFTECH.')
TR_MORE_CHATTER = T(
    'محادثة بين الفرعين على نفس الطلب: رسائل، ومرفقات، ورسائل صوتية.\n'
    '• استخدمها بدل التليفون عشان كل حاجة تفضل متسجّلة على الطلب.',
    'A chat between the two branches on the request: messages, attachments and voice notes.\n'
    '• Use it instead of the phone so everything stays recorded on the request.')
TT_MORE_TABS = T(
    'الشريط ده بينقلك بين نصّين التحويل:\n'
    '• «🔀 طلبات التحويل»: الطلب والموافقة جوه النظام.\n'
    '• «🚛 قيد النقل»: الشحنات اللي اتصدرت فعلاً من SOFTECH (مستند 125) ولسه ما اتستلمتش.',
    'This bar switches between the two halves of a transfer:\n'
    '• "🔀 Transfer requests": the request and approval inside the system.\n'
    '• "🚛 In transit": shipments actually issued in SOFTECH (doc 125) and not received yet.')
TT_MORE_KPIS = T(
    '• «قيد النقل» وقيمتها، و«متوسط أيام النقل».\n'
    '• «حرج / طارئ»: الشحنات القديمة اللي محتاجة تدخّل.\n'
    '• «تنتهي مهلة الإلغاء» خلال 24 ساعة، و«تم الاستلام/الإصدار اليوم».\n'
    '• «تباين مع ERP»: شحنات الصرف (125) فيها مختلف عن الاستلام (25).',
    '• "In transit" and its value, and "Average days in transit".\n'
    '• "Critical / urgent": old shipments that need action.\n'
    '• "Cancellation window ending" within 24 hours, and "Received/issued today".\n'
    '• "ERP mismatch": shipments whose issue (125) differs from the receipt (25).')
TT_MORE_FILTERS = T(
    'صفّي بالأولوية (طازج ← مراقبة ← متابعة ← طارئ ← حرج حسب عمر الشحنة)، والحالة، وفرع المصدر، وفرع المستلم، وعدد الأيام.\n'
    '• الأولوية والحالة والفرعين: علّم أكثر من اختيار؛ لا شىء معلّم = الكل.\n'
    '• ابدأ دايماً بالحرج والطارئ.',
    'Filter by priority (fresh → watch → follow-up → urgent → critical, by shipment age), status, supplying branch, receiving branch and days.\n'
    '• Priority, status and both branches: tick several; nothing ticked = all.\n'
    '• Always start with critical and urgent.')
TT_MORE_AWAITING = T(
    'بيعرض الشحنات اللي اتسجّل استلامها هنا ولسه مستند الاستلام (25) ما ظهرش في SOFTECH.\n'
    '• دي اللي لازم الفرع المستلم يسجّل استلامها في SOFTECH.\n'
    '• لو فضلت كده أكتر من عدد الأيام في الإعدادات (افتراضي 3) بيوصل تنبيه يومي. اضغطه تاني عشان ترجع للعرض العادي.',
    'Shows shipments received here whose receipt document (25) has not appeared in SOFTECH yet.\n'
    '• These are the ones the receiving branch must still receive in SOFTECH.\n'
    '• If they stay like that longer than the days set in settings (default 3), a daily alert is sent. Press it again to return to the normal view.')
TT_MORE_GRID = T(
    'كل صف شحنة: رقم المستند، الفرعين، العمر، الأولوية بلون على الجنب، والقيمة — الأقدم فوق.\n'
    '• اضغط الصف عشان تفتح لوحة تفاصيلها، أو علّم أكتر من شحنة لورقة تجميع موحدة.\n'
    '• تقدر ترتّب بأي عمود بالضغط على عنوانه.',
    'Each row is a shipment: document number, both branches, age, priority colour on the side, and value — oldest on top.\n'
    '• Click a row to open its detail panel, or tick several shipments for one combined picking sheet.\n'
    '• Click a column header to sort by it.')
TT_MORE_SCORECARD = T(
    'بيفتح «بطاقة مساءلة الفروع»: أداء كل فرع في استلام التحويلات والمخزون العائم (المصروف ولسه ما اتستلمش).\n'
    '• تختار الفترة (30 أو 90 أو 180 يوم أو سنة). للعرض بس.',
    'Opens the "Branch accountability card": each branch\'s transfer-receiving performance and floating stock (issued but not yet received).\n'
    '• Choose the period (30, 90, 180 days or a year). View only.')
TT_MORE_PICK = T(
    'بينزّل ورقة Excel للفرع المصدر فيها أصناف الشحنة مرتّبة بمسار السير في المخزن (حسب «مناطق التجميع»).\n'
    '• بيتقفل لحد ما بيانات الأصناف توصل من المزامنة.',
    'Downloads an Excel sheet for the supplying branch with the shipment items in warehouse walking order (per "Picking zones").\n'
    '• Disabled until the item data arrives from the sync.')
TT_MORE_STOCK = T(
    'بينزّل ورقة Excel للفرع المستلم بالأصناف مرتّبة حسب رفوفه، عشان الترصيص يبقى أسرع.\n'
    '• الترتيب جاي من إعداد «ترصيص» في «مناطق التجميع».',
    'Downloads an Excel sheet for the receiving branch with the items in its shelf order, so stocking is faster.\n'
    '• The order comes from the "Stocking" setup in "Picking zones".')
TT_MORE_DTABS = T(
    '• «الأصناف»: الكميات والصلاحية والتشغيلات، وتحذير FEFO للأصناف قريبة الانتهاء.\n'
    '• «مطابقة 125↔25»: بتظهر بعد الاستلام في SOFTECH وتقارن الصرف بالاستلام.\n'
    '• «الملاحظات» و«السجل»: ملاحظات الفرعين وكل اللي حصل على الشحنة.',
    '• "Items": quantities, expiry and batches, with a FEFO warning for near-expiry items.\n'
    '• "Reconcile 125↔25": appears after receipt in SOFTECH and compares issue with receipt.\n'
    '• "Notes" and "Timeline": both branches\' notes and everything that happened to the shipment.')
TT_MORE_DITEMS = T(
    'أصناف الشحنة بالكمية والصلاحية والتشغيلة والتكلفة.\n'
    '• لو فيه «🌡️ تحذير FEFO» الأصناف دي صلاحيتها قريبة — رصّها واصرفها الأول.\n'
    '• عدّ الكرتونة على القائمة دي وانت بتستلم.',
    'The shipment items with quantity, expiry, batch and cost.\n'
    '• A "🌡️ FEFO warning" means those items expire soon — shelve and sell them first.\n'
    '• Count the carton against this list while receiving.')
TT_MORE_NOTES = T(
    'اكتب الملاحظة واضغط «إرسال» — بتظهر للفرعين في تبويب الملاحظات باسمك ووقتها.\n'
    '• للنقص أو الكسر أو التأخير أو مكالمة مع الفرع التاني. ملاحظة داخلية — مش بتروح SOFTECH.',
    'Write the note and press "Send" — it shows to both branches in the Notes tab with your name and time.\n'
    '• For missing items, breakage, delays or a call with the other branch. An internal note — it does not go to SOFTECH.')
TT_MORE_RECEIVED = T(
    'للفرع المستلم (أو المدير والمشتريات): بيسجّل إن الشحنة وصلت — هنا بس.\n'
    '• مش بيكتب في SOFTECH: الشحنة بتفضل «⏳ مستلم محلياً — في انتظار تأكيد SOFTECH» لحد ما مستند الاستلام (25) يتسجّل هناك.\n'
    '• بعدها المزامنة بتطابق الكميات، ولو فيه فرق بيظهر «تباين مع ERP». للحالات الاستثنائية فيه «🔒 إغلاق قسري» بسبب مكتوب (10 أحرف على الأقل).',
    'For the receiving branch (or admin and purchasing): records that the shipment arrived — here only.\n'
    '• It does not write to SOFTECH: the shipment stays "⏳ Received locally — awaiting SOFTECH" until the receipt document (25) is recorded there.\n'
    '• The sync then reconciles quantities, and a difference shows as "ERP mismatch". For exceptions there is "🔒 Force close" with a written reason (at least 10 characters).')
PZ_MORE_PURPOSE = T(
    '• «🚚 تجميع — مخزن المصدر»: ترتيب الأصناف في ورقة التجميع حسب مسار السير في المخزن اللي بيصرف.\n'
    '• «🗄️ ترصيص — أرفف الفرع»: ترتيب ورقة الترصيص للفرع المستلم، وبيُستخدم كمان في أوراق الجرد.\n'
    'كل غرض ليه مناطق وقواعد لوحده.',
    '• "🚚 Picking — source store": item order on the picking sheet by the walking path of the issuing store.\n'
    '• "🗄️ Stocking — branch shelves": order of the receiving branch\'s stocking sheet, also used on stock-count sheets.\n'
    'Each purpose has its own zones and rules.')
PZ_MORE_LOCATION = T(
    'كل مخزن أو فرع ممكن يبقى له إعداده الخاص؛ اللي ملوش إعداد بيمشي على «الإعداد الافتراضي».\n'
    '• لو اخترت موقع ملوش إعداد، بيظهر زر «📋 نسخ الإعداد المطبق حالياً كنقطة بداية» تبدأ منه وتعدّل.',
    'Each store or branch can have its own setup; one without a setup follows the "Default setup".\n'
    '• If you pick a location without a setup, a "📋 Copy the setup currently applied as a starting point" button appears so you can start from it and edit.')
PZ_MORE_TABS = T(
    '• «المناطق»: الممرات والرفوف بترتيب المسار.\n'
    '• «القواعد»: بتحط الصنف في منطقة بكلمات في الاسم أو أعمدة الكتالوج — أول قاعدة تطابق تكسب.\n'
    '• «غير مصنف»: أصناف ما طابقتش أي قاعدة.\n'
    '• «تخصيصات الأصناف»: صنف معيّن في منطقة يدوي، وبيتغلب على كل القواعد.',
    '• "Zones": aisles and shelves in path order.\n'
    '• "Rules": put an item in a zone by words in its name or catalog columns — the first matching rule wins.\n'
    '• "Uncategorized": items that matched no rule.\n'
    '• "Item assignments": a specific item placed in a zone by hand, beating all rules.')
PZ_MORE_SETTINGS = T(
    '• «حد سعر الغوالي (ج.م)»: عام لكل المخازن؛ الصنف بسعر أعلى أو يساويه بيروح منطقة الغوالي.\n'
    '• الأدوار الخاصة: أنهي منطقة هي «غوالي» وأنهي «ثلاجة» وأنهي «غير مصنف».\n'
    '• ترتيب التصنيف: تخصيص يدوي ← ثلاجة ← حد الغوالي ← القواعد ← غير مصنف. التعديل للإدارة والمشتريات.',
    '• "High-value price threshold (EGP)": global for all stores; items priced at or above it go to the high-value zone.\n'
    '• Special roles: which zone is "high-value", which is "fridge" and which is "uncategorized".\n'
    '• Classification order: manual assignment → fridge → high-value threshold → rules → uncategorized. Editing is for admin and purchasing.')
PZ_MORE_ZONES = T(
    'كل صف منطقة: ترتيب المسار، الاسم، الموقع/الرف، الأدوار الخاصة، عدد القواعد والتخصيصات، والتفعيل.\n'
    '• الرقم الأصغر بيتجمّع الأول — رتّبهم زي ما الموظف بيمشي فعلاً في المخزن.',
    'Each zone row: path order, name, location/shelf, special roles, number of rules and assignments, and on/off.\n'
    '• The lowest number is picked first — order them the way staff actually walk the store.')
TM_MORE_NEW = T(
    'بيفتح «طلب تحويل جديد» على الموبايل: الفرعين، الأصناف بالكميات، والملاحظات.\n'
    '• في الآخر تختار «حفظ كمسودة» أو «✅ حفظ وتقديم».',
    'Opens "New transfer request" on the phone: both branches, items with quantities, and notes.\n'
    '• At the end choose "Save as draft" or "✅ Save & submit".')
TM_MORE_FILTERS = T(
    'شرائح الحالة: «بانتظار الموافقة» (الافتراضي)، الكل، مسودة، معتمد، يحتاج تعديل، أُرسل للـ ERP، مكتمل، مرفوض.\n'
    '• لو فرعك مصدر، «بانتظار الموافقة» هي اللي مستنياك.',
    'Status chips: "Waiting for approval" (the default), all, draft, approved, needs revision, sent to ERP, completed, rejected.\n'
    '• If your branch supplies, "Waiting for approval" is what is waiting on you.')
TM_MORE_CARD = T(
    'الكارت فيه رقم الطلب، ومن أنهي فرع لأنهي فرع، والحالة.\n'
    '• اضغطه يفتح التفاصيل والإجراءات المتاحة لك.',
    'The card shows the request number, from which branch to which, and the status.\n'
    '• Tap it to open the details and the actions available to you.')

MODULE = {
    'key': 'transfers', 'group': 'operations', 'icon': '🔀',
    'brief': T('اطلب صنف من فرع تاني وتابع الشحنة لحد ما توصل وتتستلم.',
               'Request an item from another branch and follow the shipment until it arrives and is received.'),
    'title': T('التحويلات بين الفروع', 'Inter-branch transfers'),
    'summary': T(
        'التحويل له نصفان مرتبطان:\n'
        '1) «طلبات التحويل»: فرع يحتاج صنفاً يطلبه من فرع آخر (الفرع المصدر). شخص يجهّز الطلب (التشغيلات والأرصدة) وشخص آخر يعتمد: مدير صيدلية الفرع المصدر أو المشتريات/الإدارة، ثم يجهّز الفرع المصدر الشحنة، '
        'ثم يُصدر التحويل في SOFTECH. عند اختيار «مباشر في سوفتك» يكتب هذا النظام إذن الصرف (مستند 125) في SOFTECH بنفسه؛ وعند اختيار «يدوي» يدخله شخص في SOFTECH.\n'
        '2) «قيد النقل»: مستندات التحويل الصادرة فعلاً من SOFTECH (مستند 125) التي لم تُستلم بعد في الفرع المستلم (مستند 25)، '
        'مع أولوية حسب عمر الشحنة، ومطابقة الصرف بالاستلام، وأوراق التجميع والترصيص.',
        'A transfer has two linked halves:\n'
        '1) "Transfer requests": a branch that needs an item requests it from another branch (the supplying branch). One person prepares the request (lots and stock) and a different person approves: the supplying branch\'s pharmacy manager or purchasing/admin; then the supplying branch packs the shipment, '
        'then the transfer is issued in SOFTECH. With the "direct in SOFTECH" route this system writes the issue '
        'document (doc 125) into SOFTECH itself; with "manual" a person types it in SOFTECH.\n'
        '2) "In transit": transfer documents actually issued in SOFTECH (doc 125) that the receiving branch has not received yet (doc 25), '
        'with priority by shipment age, issue-vs-receipt reconciliation, and picking and stocking sheets.'),
    'workflows': [{
        'title': T('مراحل طلب التحويل', 'Transfer request stages'),
        'model': 'transfers.TransferRequest', 'field': 'status',
        'intro': T('الفرع الطالب يُنشئ ويقدّم ويلغي؛ قاعدة الشخصين: من جهّز الطلب لا يعتمده. يعتمد «مدير صيدلية» الفرع المصدر (فرعه فقط) أو المشتريات/الإدارة/الجودة، ثم يجهّز الفرع المصدر الكميات الفعلية ثم يُرسل للـ ERP.',
                   'The requesting branch creates, submits and cancels. Two-person rule: whoever prepared the request never approves it. The supplying branch\'s "pharmacy manager" (own branch only) or purchasing/admin/QA approves, then the supplying branch packs the actual quantities and sends to ERP.'),
        'states': [
            {'key': 'draft', 'label': T('مسودة', 'Draft'),
             'desc': T('الطلب محفوظ ولم يُقدَّم. يمكن تعديل الأصناف. «تقديم الطلب» يرسله للفرع المصدر.',
                       'Saved but not submitted. Items can still change. "Submit" sends it to the supplying branch.'),
             'next': ['pending', 'cancelled']},
            {'key': 'pending', 'label': T('بانتظار الموافقة', 'Waiting for approval'),
             'desc': T('بانتظار المعتمِد: «مدير صيدلية» الفرع المصدر (فرعه فقط) أو المشتريات/الإدارة/الجودة — ولا يعتمد من جهّز الطلب أبداً. يراجع لوحة «تجهيز التحويل» ويختار طريقة الإدخال («يدوي» أو «مباشر في سوفتك» حين يتاح) ويعتمد كلياً أو بكمية أقل، أو يرفض بسبب، أو يطلب تعديلاً.',
                       'Waiting for the approver: the supplying branch\'s "pharmacy manager" (own branch only) or purchasing/admin/QA — never the person who prepared it. They review the "Transfer preparation" panel, pick the entry route ("manual" or "direct in SOFTECH" when offered) and approve in full or a lower quantity, reject with a reason, or ask for changes.'),
             'next': ['approved', 'rejected', 'needs_revision', 'cancelled']},
            {'key': 'needs_revision', 'label': T('يحتاج تعديل', 'Needs revision'),
             'desc': T('الفرع المصدر طلب تعديلاً (اقرأ ملاحظاته). عدّل ثم قدّم مرة أخرى.',
                       'The supplying branch asked for a change (read its notes). Edit and submit again.'),
             'next': ['pending', 'cancelled']},
            {'key': 'approved', 'label': T('معتمد', 'Approved'),
             'desc': T('تمت الموافقة بالكميات المعتمدة وطريقة الإدخال المختارة («يدوي» أو «مباشر في سوفتك»). التالي: التجهيز في الفرع المصدر («✓ تم التجهيز») — الكمية تنزل فقط ولا تزيد عن المعتمد — ثم إصدار التحويل في SOFTECH و«إرسال للـ ERP» بمرجع المستند. إذا رُفض الإدخال المباشر (مثلاً تغيّر الرصيد) يرجع الطلب إلى «معتمد» مع السبب ظاهراً في لوحة التجهيز، ويمكن للمعتمِد «حوّل إلى إدخال يدوي» بسبب مكتوب.',
                       'Approved with the approved quantities and the chosen route ("manual" or "direct in SOFTECH"). Next: packing at the supplying branch ("✓ Packed") — a quantity can only go down, never above the approved — then issue the transfer in SOFTECH and "Send to ERP" with the document reference. If a direct entry is refused (e.g. the stock changed) the request comes back to "Approved" with the reason shown in the packing panel, and the approver can "Switch to manual entry" with a written reason.'),
             'next': ['packed', 'sent_to_erp']},
            {'key': 'packed', 'label': T('تم التجهيز', 'Packed'),
             'desc': T('جهّز الفرع المصدر الكميات الفعلية (لا تزيد عن المعتمد). في الطريقة اليدوية: «إرسال للـ ERP» بمرجع مستند سوفتك. في الطريقة المباشرة: ضغط «✓ تم التجهيز» نفسه يكتب الإذن في سوفتك ويمرّ بحالة «جارٍ الإدخال»؛ وإذا لم تبدأ الكتابة (النظام مشغول لحظتها) يظهر «تحقق وأعد المحاولة» هنا.',
                       'The supplying branch packed the actual quantities (never above the approved). Manual route: "Send to ERP" with the SOFTECH document reference. Direct route: pressing "✓ Packed" itself writes the document into SOFTECH, passing through "Entering in SOFTECH"; if the write did not start (the system was busy at that moment), "Verify and retry" shows here.'),
             'next': ['sent_to_erp', 'writing']},
            {'key': 'writing', 'label': T('جارٍ الإدخال في سوفتك', 'Entering in SOFTECH'),
             'desc': T('النظام يكتب إذن الصرف (125) في سوفتك الآن، أو توقفت المحاولة قبل أن تتأكد النتيجة. لا تكرر الإدخال يدوياً. زر الإلغاء العادي مرفوض في هذه الحالة لأن الإذن قد يكون وُلد فعلاً في سوفتك — الأمان ألّا يُلغى شيء قبل التحقق؛ استخدم «تحقق وأعد المحاولة» أولاً. إذا توقفت المحاولة (أكثر من دقيقتين) يستطيع المعتمِد «حوّل إلى إدخال يدوي» أو «إلغاء» بسبب مكتوب، وكلاهما يبحث عن الإذن في سوفتك أولاً.',
                       'The system is writing the issue document (125) into SOFTECH, or an attempt stopped before the result was certain. Do not enter it again by hand. The ordinary cancel is refused in this state because the document may already exist in SOFTECH — nothing is cancelled before it is verified; use "Verify and retry" first. Once an attempt has stopped (over two minutes), the approver can "Switch to manual entry" or "Cancel" with a written reason — both look the document up in SOFTECH first.'),
             'next': ['sent_to_erp', 'write_failed', 'approved', 'packed', 'cancelled']},
            {'key': 'write_failed', 'label': T('تعذّر الإدخال — يحتاج شخصاً', 'Entry failed — needs a person'),
             'desc': T('تعذّر الإدخال المباشر في سوفتك؛ سبب التعذّر يظهر أعلى الصفحة. «تحقق وأعد المحاولة» يبحث أولاً عن الإذن في سوفتك (فإن وُجد تبنّاه ولا يكتب مرتين) ثم يكتب. أو يضغط المعتمِد «حوّل إلى إدخال يدوي» ليُدخله شخص في سوفتك، أو «إلغاء»، وكلاهما بسبب مكتوب.',
                       'The direct SOFTECH entry failed; the reason shows at the top. "Verify and retry" first looks the document up in SOFTECH (adopting it if it exists, so it is never written twice), then writes. Or the approver presses "Switch to manual entry" so a person enters it in SOFTECH, or "Cancel" — both with a written reason.'),
             'next': ['sent_to_erp', 'writing', 'packed', 'cancelled']},
            {'key': 'sent_to_erp', 'label': T('تم الإرسال للـ ERP', 'Sent to ERP'),
             'desc': T('أُصدر في SOFTECH وهو في الطريق. النظام يتحقق تلقائياً كل 30 دقيقة من مستند ERP. الفرع الطالب «يؤكد الاستلام» بالكميات المستلمة فعلاً.',
                       'Issued in SOFTECH and on its way. The system checks the ERP document every 30 minutes. The requesting branch "confirms receipt" with the quantities actually received.'),
             'next': ['completed']},
            {'key': 'completed', 'label': T('مكتمل', 'Completed'), 'desc': T('تم الاستلام وأُغلق الطلب.', 'Received and closed.')},
            {'key': 'rejected', 'label': T('مرفوض', 'Rejected'), 'desc': T('رفضه الفرع المصدر مع ذكر السبب. مرحلة نهائية.', 'Rejected by the supplying branch with a reason. Final.')},
            {'key': 'cancelled', 'label': T('ملغي', 'Cancelled'), 'desc': T('أُلغي الطلب: ألغاه الفرع الطالب قبل الاعتماد، أو ألغاه المعتمِد بسبب مكتوب بعد التجهيز أو بعد تعذّر الإدخال المباشر. مرحلة نهائية.', 'Cancelled: by the requesting branch before approval, or by the approver with a written reason after packing or after a failed direct entry. Final.')},
        ],
    }],
    'flows': [
        {
            'key': 'lifecycle',
            'title': T('دورة طلب التحويل', 'A transfer request, start to finish'),
            'summary': T('من القائمة لطلب جديد، وبعدين الموافقة والمتابعة في صفحة التفاصيل.',
                         'From the menu to a new request, then approval and follow-up on the detail page.'),
            'roles': ['admin', 'call_center', 'pharmacist', 'salesperson', 'supervisor'],
            'steps': [
                {'target': 'nav-transfers', 'nav': '/transfers',
                 'text': T('طلبات التحويل من القائمة: «العمليات» ← «طلبات التحويل».',
                           'Transfer requests from the menu: "Operations" → "Transfer requests".'),
             'more': T('هنا الفرع اللي محتاج صنف بيطلبه من فرع تاني، والفرع التاني بيعتمد أو يرفض.\n'
                           '• الطلب هنا مش بيحرّك مخزون — الحركة بتتعمل في SOFTECH، وبعد الإصدار الشحنة بتظهر في «قيد النقل».\n'
                           '• المسار: مسودة ← بانتظار الموافقة ← معتمد ← تم الإرسال للـ ERP ← مكتمل.',
                           'Here a branch that needs an item requests it from another branch, which approves or rejects.\n'
                           '• The request moves no stock — the movement is done in SOFTECH, and once issued the shipment shows under "In transit".\n'
                           '• The path: draft → waiting for approval → approved → sent to ERP → completed.')},
                {'target': 'transfers-list-tabs', 'route': '/transfers',
                 'text': T('تبويبات الحالة: مسودة ← بانتظار الموافقة ← موافق عليه ← اتبعت لـ SOFTECH.',
                           'Status tabs: draft → waiting for approval → approved → sent to SOFTECH.'),
             'more': TR_MORE_TABS},
                {'target': 'transfers-list-new', 'route': '/transfers', 'wait': '/transfers/new',
                 'text': T('اضغط «+ طلب تحويل جديد».',
                           'Click "+ New transfer request".'),
             'more': TR_MORE_NEW_BTN},
                {'target': 'transfers-new-branches', 'route': '/transfers/new',
                 'text': T('الفرع الطالب والفرع المصدر.',
                           'The requesting and supplying branches.'),
             'more': TR_MORE_BRANCHES},
                {'target': 'transfers-new-items', 'route': '/transfers/new',
                 'text': T('الأصناف والكميات.',
                           'The items and quantities.'),
             'more': TR_MORE_ITEMS},
                {'target': 'transfers-new-send-now', 'route': '/transfers/new',
                 'text': T('علّم هنا عشان يتقدّم على طول بدل المسودة.',
                           'Tick this to submit right away instead of a draft.'),
             'more': TR_MORE_SENDNOW},
                {'target': 'transfers-new-submit', 'route': '/transfers/new',
                 'text': T('حفظ أو «حفظ وتقديم». (في الجولة مش هنحفظ.)',
                           'Save, or "Save & submit". (In this tour we will not save.)'),
             'more': TR_MORE_SUBMIT},
                {'target': 'transfers-list-table', 'route': '/transfers', 'wait': '/transfers/:id',
                 'text': T('افتح أي طلب عشان نشوف الموافقة والمتابعة. لو القائمة فاضية اضغط «إنهاء».',
                           'Open any request to see approval and follow-up. If the list is empty, press "End".'),
             'more': TR_MORE_OPEN},
                {'target': 'transfers-detail-header', 'route': '/transfers/:id',
                 'text': T('رقم الطلب وحالته.',
                           'The request number and status.'),
             'more': TR_MORE_DHEADER},
                {'target': 'transfers-prepare-approve', 'route': '/transfers/:id',
                 'text': T('المعتمِد (مدير صيدلية المصدر أو المشتريات) يختار «يدوي» أو «مباشر» ثم يضغط «اعتماد» — مش اللي جهّز الطلب.',
                           'The approver (source pharmacy manager or purchasing) picks "manual" or "direct", then presses "Approve" — never the preparer.'),
             'more': TR_MORE_APPROVE},
                {'target': 'transfers-detail-chatter', 'route': '/transfers/:id',
                 'text': T('التواصل بين الفرعين على نفس الطلب.',
                           'Communication between the two branches on the request.'),
             'more': TR_MORE_CHATTER},
            ],
        },
        {
            'key': 'mobile',
            'title': T('طلب التحويل من الموبايل', 'A transfer request on mobile'),
            'summary': T('طلب صنف من فرع تاني ومتابعته من الموبايل.',
                         'Requesting an item from another branch and following it on mobile.'),
            'roles': ['admin', 'call_center', 'pharmacist', 'salesperson', 'supervisor'],
            'mobile': True,
            'steps': [
                {'target': 'mshell-tabs',
                 'text': T('الشاشات في الشريط اللي تحت. اللي مش ظاهر تلاقيه في «المزيد».',
                           'Screens are in the bottom bar. Anything not shown is under "More".'),
             'more': T('شاشات الموبايل في الشريط اللي تحت؛ لو «التحويلات» مش ظاهرة هتلاقيها في «المزيد».\n'
                           '• من الموبايل تقدر تطلب وتعتمد وتتابع من غير كمبيوتر.',
                           'Mobile screens are in the bottom bar; if "Transfers" is not shown, it is under "More".\n'
                           '• On the phone you can request, approve and follow up without a computer.')},
                {'target': 'mnav-transfers',
                 'text': T('«التحويلات».',
                           '"Transfers".'),
             'more': T('بيفتح قائمة طلبات التحويل على الموبايل، وأول ما تفتح بتعرض «بانتظار الموافقة».',
                           'Opens the transfer requests list on the phone; it opens on "Waiting for approval".')},
                {'target': 'transfers-mobile-list-filters', 'route': '/m/transfers',
                 'text': T('فلتر الحالة.',
                           'Status filter.'),
             'more': TM_MORE_FILTERS},
                {'target': 'transfers-mobile-list-new', 'route': '/m/transfers', 'wait': '/m/transfers/new',
                 'text': T('زر «+» لطلب جديد.',
                           'The "+" button for a new request.'),
                 'more': T(
                     'بيفتح «طلب تحويل جديد» على الموبايل: الفرعين، الأصناف بالكميات، والملاحظات.\n• في الآخر تختار «حفظ كمسودة» أو «✅ حفظ وتقديم».',
                     'Opens "New transfer request" on the phone: both branches, items with quantities, and notes.\n• At the end choose "Save as draft" or "✅ Save & submit".')},
                {'target': 'transfers-new-branches', 'route': '/m/transfers/new',
                 'text': T('الفرع الطالب والمصدر.',
                           'The requesting and supplying branches.')},
                {'target': 'transfers-new-items', 'route': '/m/transfers/new',
                 'text': T('الأصناف والكميات.',
                           'The items and quantities.')},
                {'target': 'transfers-new-submit', 'route': '/m/transfers/new',
                 'text': T('«حفظ كمسودة» أو «حفظ وتقديم». (في الجولة مش هنحفظ.)',
                           '"Save as draft" or "Save & submit". (In this tour we will not save.)'),
             'more': T('• «حفظ كمسودة»: بيتحفظ عندك ولسه ما وصلش للفرع المصدر.\n'
                           '• «✅ حفظ وتقديم»: بيتحفظ ويتقدّم «بانتظار الموافقة».\n'
                           'في الحالتين بيفتح صفحة الطلب؛ ولو التقديم فشل تقدر تقدّمه من هناك.',
                           '• "Save as draft": kept with you, not yet sent to the supplying branch.\n'
                           '• "✅ Save & submit": saved and submitted as "Waiting for approval".\n'
                           'Either way the request page opens; if submitting fails you can submit from there.')},
                {'target': 'transfers-mobile-list-card', 'route': '/m/transfers', 'wait': '/m/transfers/:id',
                 'text': T('افتح أي طلب. لو القائمة فاضية اضغط «إنهاء».',
                           'Open any request. If the list is empty, press "End".'),
                 'more': T(
                     'الكارت فيه رقم الطلب، ومن أنهي فرع لأنهي فرع، والحالة.\n• اضغطه يفتح التفاصيل والإجراءات المتاحة لك.',
                     'The card shows the request number, from which branch to which, and the status.\n• Tap it to open the details and the actions available to you.')},
                {'target': 'transfers-detail-header', 'route': '/m/transfers/:id',
                 'text': T('رقم الطلب وحالته والفروع.',
                           'The request number, status and branches.'),
             'more': T('رقم الطلب وحالته والفرعين.\n'
                           '• تحته الأصناف بالكميات، والمحادثة مع الفرع التاني.',
                           'The request number, status and both branches.\n'
                           '• Below it the items with quantities, and the chat with the other branch.')},
                {'target': 'transfers-mdetail-actions', 'route': '/m/transfers/:id',
                 'text': T('الإجراءات المتاحة لك (اعتماد، رفض…) حسب صلاحيتك.',
                           'The actions available to you (approve, reject…) per your permission.'),
             'more': T('الأزرار هنا جاية من السيرفر حسب فرعك والحالة: تقديم للموافقة، اعتماد، رفض، طلب تعديل، إرسال للـ ERP، تسجيل الإرسال، إغلاق الطلب، إلغاء.\n'
                           '• الرفض وطلب التعديل واسم المندوب محتاجين تكتب سبب/اسم، وكل إجراء بيتأكد قبل التنفيذ.\n'
                           '• الاعتماد من الموبايل بيعتمد الكميات المطلوبة كاملة؛ للاعتماد الجزئي استخدم الكمبيوتر.',
                           'The buttons here come from the server per your branch and the status: submit, approve, reject, request changes, send to ERP, record dispatch, close request, cancel.\n'
                           '• Reject, request changes and the courier name need a reason/name, and every action asks for confirmation.\n'
                           '• Approving on the phone approves the full requested quantities; for a partial approval use the desktop.')},
            ],
        },
        {
            'key': 'receiving',
            'title': T('التحويلات قيد النقل ← الاستلام', 'Transfers in transit → receiving'),
            'summary': T('الشحنات اللي اتصرفت من SOFTECH ولسه ما اتستلمتش: التجميع والترصيص، والملاحظات، ومتابعة الاستلام.',
                         'Shipments issued in SOFTECH but not yet received: picking and stocking sheets, notes, and following the receipt.'),
            'roles': ['admin', 'call_center', 'pharmacist', 'salesperson', 'purchasing', 'supervisor', 'viewer', 'quality_manager'],
            'steps': [
                {'target': 'nav-transits', 'nav': '/transits',
                 'text': T('«العمليات» ← «التحويلات قيد النقل».',
                           '"Operations" → "Transfers in transit".'),
             'more': T('«قيد النقل» هي النص التاني من التحويل: الشحنات اللي الفرع المصدر أصدرها فعلاً في SOFTECH (مستند 125).\n'
                           '• بتفضل هنا لحد ما الفرع المستلم يستلمها في SOFTECH (مستند 25).\n'
                           '• منها بتطلع أوراق التجميع والترصيص وبتتابع الاستلام والفروق.',
                           '"In transit" is the second half of a transfer: shipments the supplying branch actually issued in SOFTECH (doc 125).\n'
                           '• They stay here until the receiving branch receives them in SOFTECH (doc 25).\n'
                           '• From here come the picking and stocking sheets, and you follow receipt and differences.')},
                {'target': 'transfers-transits-kpis', 'route': '/transits',
                 'text': T('ملخص الشحنات قيد النقل.',
                           'A summary of shipments in transit.'),
             'more': TT_MORE_KPIS},
                {'target': 'transfers-transits-filters', 'route': '/transits',
                 'text': T('فلتر الأولوية والفرع.',
                           'Filter by priority and branch.'),
             'more': TT_MORE_FILTERS},
                {'target': 'transfers-transits-row', 'route': '/transits',
                 'text': T('اضغط على شحنة تفتح تفاصيلها، وبعدين «التالي». لو مفيش شحنات اضغط «إنهاء».',
                           'Click a shipment to open its details, then "Next". If there are none, press "End".'),
                 'more': T(
                     'اضغط الشحنة عشان تفتح لوحة تفاصيلها على نفس الصفحة، وبعدين «التالي».\n• اللون على جنب الصف هو الأولوية حسب عمر الشحنة.\n• لو مفيش شحنات اضغط «إنهاء».',
                     'Click the shipment to open its detail panel on the same page, then "Next".\n• The colour on the row side is the priority by shipment age.\n• If there are no shipments, press "End".')},
                {'target': 'transfers-transits-picking', 'route': '/transits',
                 'text': T('«ورقة التجميع» للفرع المصدر — مرتّبة بمسار المخزن.',
                           '"Picking sheet" for the supplying branch — in warehouse walking order.')},
                {'target': 'transfers-transits-stocking', 'route': '/transits',
                 'text': T('«ورقة الترصيص» للفرع المستلم — مرتّبة حسب رفوفه.',
                           '"Stocking sheet" for the receiving branch — in its shelf order.')},
                {'target': 'transfers-transits-detail-tabs', 'route': '/transits',
                 'text': T('الأصناف، مطابقة الصرف مع الاستلام (125↔25)، الملاحظات، والسجل.',
                           'Items, issue-vs-receipt reconciliation (125↔25), notes and the log.'),
             'more': TT_MORE_DTABS},
                {'target': 'transfers-transit-items', 'route': '/transits',
                 'text': T('الأصناف والكميات — راجعها وانت بتستلم.',
                           'The items and quantities — check them while receiving.'),
             'more': TT_MORE_DITEMS},
                {'target': 'transfers-transit-notes', 'route': '/transits',
                 'text': T('أي ملاحظة (نقص، كسر، تأخير) اكتبها هنا عشان الفرعين يشوفوها.',
                           'Any note (missing, broken, delayed) goes here so both branches see it.'),
                 'more': T(
                     'اكتب الملاحظة واضغط «إرسال» — بتظهر للفرعين في تبويب الملاحظات باسمك ووقتها.\n• للنقص أو الكسر أو التأخير أو مكالمة مع الفرع التاني. ملاحظة داخلية — مش بتروح SOFTECH.',
                     'Write the note and press "Send" — it shows to both branches in the Notes tab with your name and time.\n• For missing items, breakage, delays or a call with the other branch. An internal note — it does not go to SOFTECH.')},
                {'target': 'transfers-transits-receive', 'route': '/transits',
                 'text': T('«✅ تسجيل الاستلام» للفرع المستلم بيسجّله هنا ويظهر «⏳ مستلم محلياً — في انتظار تأكيد SOFTECH» لحد ما مستند الاستلام (25) يتسجّل في SOFTECH، وبعدها المطابقة بتظهر.',
                           '"✅ Record receipt" (receiving branch) records it here and shows "⏳ Received locally — awaiting SOFTECH" until the receipt document (25) is in SOFTECH; then the reconciliation appears.'),
             'more': TT_MORE_RECEIVED},
            ],
        },
    ],
    'journeys': [
        {'key': 'lifecycle', 'shell': 'desktop',
         'title': T('رحلة التحويل: طلب ← اعتماد ← شحن ← استلام', 'Transfer: request → approve → ship → receive'),
         'summary': T('الفرع الطالب يطلب، المصدر يعتمد ويصدر في SOFTECH، والطالب يستلم ويقفل الطلب.',
                      'The requester asks, the supplier approves and issues in SOFTECH, the requester receives and closes.'),
         'steps': [
            {'screen': 'transfers.list', 'target': 'transfers-list-new', 'perm': 'transfers',
             'label': T('+ طلب تحويل جديد', '+ New transfer request'),
             'text': T('فرعك محتاج صنف؟ ابدأ طلب من هنا.', 'Your branch needs an item? Start a request here.')},
            {'screen': 'transfers.new', 'target': 'transfers-new-branches', 'perm': 'transfers',
             'label': T('الفرع الطالب * · الفرع المصدر *', 'Requesting branch * · Supplying branch *'),
             'text': T('فرعك طالب، واختار المصدر اللي عنده المخزون.', 'Your branch requests; pick the supplier that has the stock.')},
            {'screen': 'transfers.new', 'target': 'transfers-new-items', 'perm': 'transfers',
             'label': T('الأصناف المطلوبة', 'Requested items'),
             'text': T('ضيف الأصناف والكميات، وبص على رصيد المصدر تحت كل صنف.', 'Add items and quantities, and check the supplier stock under each one.')},
            {'screen': 'transfers.new', 'target': 'transfers-new-submit', 'perm': 'transfers',
             'label': T('📤 حفظ وتقديم', '📤 Save & submit'),
             'text': T('علّم «حفظ وتقديم الطلب مباشرةً» واحفظ — الطلب يروح للمصدر.', 'Tick "Save and submit right away" and save — it goes to the supplier.')},
            {'screen': 'transfers.detail', 'target': 'transfers-prepare-approve', 'perm': 'transfers',
             'label': T('اعتماد', 'Approve'),
             'text': T('المعتمِد (غير من جهّز الطلب) يعتمد الكمية المتاحة فعلاً لكل صنف، أو يرفض أو يطلب تعديل.',
                       'The approver (not the preparer) approves the quantity really available per item, or rejects, or asks for changes.'),
             'warn': T('اعتمد اللي على الرف بس — الفرع الطالب هيبني عليه.', 'Approve only what is on the shelf — the requester relies on it.'),
             'open_hint': T('افتح طلب «بانتظار الموافقة» من القائمة، بحساب الفرع المصدر.', 'Open a waiting request from the list, as the supplying branch.')},
            {'screen': 'transfers.detail', 'target': 'transfers-detail-send-erp', 'perm': 'transfers',
             'label': T('🚀 إرسال للـ ERP', '🚀 Send to ERP'),
             'text': T('أصدر التحويل في SOFTECH (مستند 125)، وبعدين سجّل رقمه هنا.', 'Issue the transfer in SOFTECH (doc 125), then record its number here.'),
             'warn': T('الزر مابيصدرش التحويل — اضغطه بعد ما المستند يتعمل في SOFTECH فعلاً.', 'The button does not issue the transfer — press it once the SOFTECH document exists.'),
             'open_hint': T('افتح طلب «معتمد» من القائمة.', 'Open an approved request from the list.')},
            {'screen': 'transfers.detail', 'target': 'transfers-detail-dispatch', 'perm': 'transfers',
             'label': T('🚚 تسجيل الإرسال', '🚚 Record dispatch'),
             'text': T('سجّل اسم المندوب اللي خد الشحنة.', 'Record the courier who took the shipment.'),
             'open_hint': T('افتح طلب «تم الإرسال للـ ERP» بحساب الفرع المصدر.', 'Open a "Sent to ERP" request as the supplying branch.')},
            {'screen': 'transfers.transits', 'target': 'transfers-transits-grid', 'label': T('جدول الشحنات قيد النقل', 'In-transit shipments table'), 'perm': 'transfers',
             'text': T('الشحنة بتظهر في «قيد النقل» لحد ما تتستلم في SOFTECH. تابع أولويتها ومهلة الإلغاء.',
                       'The shipment shows "In transit" until received in SOFTECH. Watch its priority and cancel window.'),
             'when': T('بعد ما الشحنة تطلع من الفرع المصدر — تابعها هنا لحد الاستلام.', 'After the shipment leaves the supplying branch — follow it here until it is received.')},
            {'screen': 'transfers.detail', 'target': 'transfers-detail-receive', 'perm': 'transfers',
             'label': T('🏁 تأكيد الاستلام', '🏁 Confirm receipt'),
             'text': T('الفرع الطالب يعدّ الشحنة ويكتب المستلم فعلاً لكل صنف — الطلب يتقفل.',
                       'The requester counts the shipment and enters what really arrived per item — the request closes.'),
             'warn': T('الإغلاق نهائي. واستلم المستند في SOFTECH (25) كمان.', 'Closing is final. Also receive the document in SOFTECH (25).'),
             'open_hint': T('افتح الطلب «تم الإرسال للـ ERP» بحساب الفرع الطالب.', 'Open the "Sent to ERP" request as the requesting branch.')},
            {'screen': 'transfers.detail', 'target': 'transfers-detail-erp-match', 'perm': 'transfers',
             'label': T('مطابقة مستند ERP', 'ERP document match'),
             'text': T('«تم التأكيد» = مستند SOFTECH مطابق للطلب. «جزئي» أو «غير موجود» محتاج متابعة.',
                       '"Confirmed" = the SOFTECH document matches. "Partial" or "Not found" needs follow-up.'),
             'open_hint': T('افتح أي طلب اتبعت للـ ERP.', 'Open any request sent to ERP.')},
         ]},
        {'key': 'receiving', 'shell': 'desktop',
         'title': T('استلام الشحنات قيد النقل', 'Receiving in-transit shipments'),
         'summary': T('من شاشة «قيد النقل»: الأولوية، ورقة الترصيص، تسجيل الاستلام، والمطابقة.',
                      'From "In transit": priority, the stocking sheet, recording receipt, and reconciliation.'),
         'steps': [
            {'screen': 'transfers.transits', 'target': 'transfers-transits-filters', 'perm': 'transfers',
             'label': T('الأولوية · الحالة · الفروع · العمر', 'Priority · status · branches · age'),
             'text': T('اختار فرعك كمستلم وابدأ بالحرج والطارئ.', 'Pick your branch as receiver and start with critical and urgent.')},
            {'screen': 'transfers.transits', 'target': 'transfers-transits-grid', 'label': T('جدول الشحنات قيد النقل', 'In-transit shipments table'), 'perm': 'transfers',
             'text': T('اضغط الشحنة تفتح تفاصيلها.', 'Click the shipment to open its details.'),
             'when': T('بعد ما الشحنة تطلع من الفرع المصدر — تابعها هنا لحد الاستلام.', 'After the shipment leaves the supplying branch — follow it here until it is received.')},
            {'screen': 'transfers.transits', 'target': 'transfers-transits-stocking', 'perm': 'transfers',
             'label': T('🗄️ ورقة الترصيص', '🗄️ Stocking sheet'),
             'text': T('اطبع ورقة الترصيص عشان ترص الأصناف بترتيب أرفف فرعك.', 'Print the stocking sheet to shelve items in your branch order.'),
             'open_hint': T('افتح أي شحنة من الجدول.', 'Open any shipment from the table.')},
            {'screen': 'transfers.transits', 'target': 'transfers-transits-receive', 'perm': 'transfers',
             'label': T('✅ تسجيل الاستلام', '✅ Record receipt'),
             'text': T('بعد العدّ سجّل الاستلام هنا، واستلم المستند في SOFTECH.', 'After counting, record receipt here, and receive the document in SOFTECH.'),
             'warn': T('استلم في SOFTECH قبل ما مهلة الإلغاء تخلص.', 'Receive in SOFTECH before the cancel window ends.'),
             'open_hint': T('افتح شحنة «قيد النقل» لفرعك.', 'Open an in-transit shipment for your branch.')},
            {'screen': 'transfers.transits', 'target': 'transfers-transits-detail-tabs', 'perm': 'transfers',
             'label': T('مطابقة 125↔25', 'Reconcile 125↔25'),
             'text': T('بعد الاستلام راجع الناقص والزايد وفروق الكميات. أي تباين اكتبه في «الملاحظات».',
                       'After receipt, check missing, extra and quantity gaps. Write any mismatch in "Notes".'),
             'open_hint': T('افتح شحنة اتستلمت أو فيها تباين.', 'Open a received shipment or one with a mismatch.')},
         ]},
        {'key': 'mobile', 'shell': 'mobile',
         'title': T('التحويلات من الموبايل', 'Transfers on the phone'),
         'summary': T('اطلب صنف من فرع تاني، وتابع الطلب، ونفّذ دورك فيه من الموبايل.',
                      'Request an item from another branch, follow it, and do your part from the phone.'),
         'steps': [
            {'screen': 'transfers.mobile_list', 'target': 'transfers-mobile-list-new', 'perm': 'transfers',
             'label': T('+', '+'), 'text': T('ابدأ طلب تحويل جديد.', 'Start a new transfer request.')},
            {'screen': 'transfers.new', 'target': 'transfers-new-branches', 'perm': 'transfers',
             'label': T('🔀 الفروع', '🔀 Branches'),
             'text': T('اختار الفرع المصدر اللي عنده الصنف.', 'Pick the supplying branch that has the item.')},
            {'screen': 'transfers.new', 'target': 'transfers-new-items', 'perm': 'transfers',
             'label': T('💊 الأصناف *', '💊 Items *'),
             'text': T('ابحث وضيف الأصناف وعدّل الكمية.', 'Search, add the items and set the quantity.')},
            {'screen': 'transfers.new', 'target': 'transfers-new-submit', 'perm': 'transfers',
             'label': T('✅ حفظ وتقديم', '✅ Save & submit'),
             'text': T('قدّم الطلب للفرع المصدر، أو «حفظ كمسودة» لو لسه هتراجعه.', 'Submit it to the supplier, or "Save as draft" to review later.')},
            {'screen': 'transfers.mobile_list', 'target': 'transfers-mobile-list-card', 'label': T('كارت الطلب', 'Request card'), 'perm': 'transfers',
             'text': T('اضغط الطلب تفتحه وتتابعه.', 'Tap the request to open and follow it.'),
             'when': T('بعد ما تلاقي طلبك في القائمة.', 'Once you find your request in the list.')},
            {'screen': 'transfers.detail', 'target': 'transfers-detail-actions', 'perm': 'transfers',
             'label': T('الإجراءات', 'Actions'),
             'text': T('بيظهر بس اللي مسموح لك: اعتماد أو رفض للمصدر، إغلاق الطلب للطالب بعد الوصول.',
                       'Only what you may do shows: approve or reject for the supplier, close for the requester on arrival.'),
             'warn': T('الرفض والإلغاء والإغلاق نهائيين — الإجراء بيتسجل باسمك.', 'Reject, cancel and close are final — recorded under your name.'),
             'open_hint': T('افتح أي طلب من القائمة.', 'Open any request from the list.')},
            {'screen': 'transfers.detail', 'target': 'transfers-detail-chatter', 'perm': 'transfers',
             'label': T('💬 المحادثة', '💬 Chat'),
             'text': T('اتكلم مع الفرع التاني على نفس الطلب عشان كل حاجة تفضل متسجلة.', 'Talk to the other branch on the request so everything stays on record.'),
             'open_hint': T('افتح أي طلب من القائمة.', 'Open any request from the list.')},
         ]},
    ],
}

_NEW_STEPS = [
    T('اختر «الفرع الطالب» (فرعك عادةً) و«الفرع المصدر» الذي لديه المخزون — لا يمكن أن يكونا نفس الفرع.',
      'Choose the "requesting branch" (usually yours) and the "supplying branch" that has the stock — they cannot be the same.'),
    T('ابحث عن الأصناف بالاسم أو الكود أو الباركود وأدخل الكمية لكل صنف؛ يظهر بجانب كل صنف مخزونه في الفرع المصدر.',
      'Search items by name, code or barcode and enter a quantity for each; each item shows its stock at the supplying branch.'),
    T('اكتب سبب الطلب في الملاحظات (مثلاً: لحجز عميل، نقص متكرر).', 'Write the reason in the notes (e.g. for a customer reservation, repeated shortage).'),
    T('«حفظ كمسودة» لو ستراجعه لاحقاً، أو «حفظ وتقديم» لإرساله للفرع المصدر مباشرةً.',
      '"Save as draft" to review later, or "Save and submit" to send it to the supplying branch now.'),
]

SCREENS = [
    {
        'key': 'transfers.list',
        'routes': ['/transfers'],
        'title': T('طلبات التحويل', 'Transfer requests'),
        'summary': T(
            'كل طلبات التحويل الداخلية بين الفروع حسب الحالة، كقائمة أو كانبان، مع البحث والفلترة بالفرع الطالب والمصدر. '
            'الشريط العلوي ينقلك بين «طلبات التحويل» و«قيد النقل».',
            'All internal transfer requests between branches by status, as a list or Kanban, with search and filters by requesting and supplying branch. '
            'The switcher at the top moves between "Transfer requests" and "In transit".'),
        'audience': T('الصيادلة والمشتريات والمشرفون ومركز الاتصال.', 'Pharmacists, purchasing, supervisors and the call center.'),
        'steps': [
            T('شرائح الحالة أعلى القائمة (مسودة، بانتظار الموافقة، معتمد…) تعرض ما في كل مرحلة. «مسوداتي» تعرض ما لم تقدّمه بعد.',
              'The status chips (draft, waiting, approved…) show what is in each stage. "My drafts" shows what you have not submitted yet.'),
            T('لو فرعك هو المصدر: راجع «بانتظار الموافقة» أولاً — هذه طلبات فروع أخرى تنتظرك.',
              'If your branch is the supplier: check "Waiting for approval" first — other branches are waiting on you.'),
            T('«طلب تحويل جديد» لإنشاء طلب.', '"New transfer request" to create one.'),
            T('اضغط رقم الطلب لفتح تفاصيله واتخاذ الإجراء.', 'Click a request number to open it and act.'),
            T('«تم التجهيز» = الفرع المصدر جهّز الشحنة وتنتظر الإدخال في SOFTECH؛ وزر «🛣 مسارات التحويل» يفتح جدول مسار كل زوج فروع.',
              '"Packed" = the supplying branch has packed the shipment and it waits for entry in SOFTECH; the "🛣 Transfer routes" button opens the route table for each branch pair.'),
        ],
        'tips': [_LIST_COUNT_TIP_PLAIN, _COLUMN_DRAG_TIP, T('الفرع بيشوف التحويل لو هو الطالب أو المورّد. المشرف ومدير الجودة بيشوفوا كل التحويلات، لكن الموافقة والإرسال والاستلام بتفضل لموظفي الفرعين والإدارة. تعديل أو حذف الطلب للفرع الطالب بس.', "A branch sees a transfer when it is the requesting or the supplying side. Supervisors and the quality manager see every transfer, but approving, sending and receiving stay with the two branches' staff and HQ. Only the requesting branch edits or deletes the request."),
            T('الطلب لا يؤثر على المخزون حتى يُصدر فعلاً في SOFTECH.', 'A request does not affect stock until it is actually issued in SOFTECH.'),
        ],
        'related': ['transfers.new', 'transfers.detail', 'transfers.transits'],
        'tour': [
            {'target': 'transfers-list-routes', 'label': T('🛣 مسارات التحويل', '🛣 Transfer routes'),
             'text': T('يفتح جدول المسارات: لكل زوج فروع «مباشر» أو «عبر المركز الرئيسي».',
                       'Opens the routes table: "Direct" or "Via HQ" for each branch pair.'),
             'when': T('لما تحب تعرف أو تغيّر مسار التحويل بين فرعين.', 'When you want to see or change the route between two branches.'),
             'open_hint': T('الجدول يظهر للجميع؛ التعديل للإدارة والمشتريات فقط.', 'Everyone sees the table; only admin and purchasing edit.')},
            {'target': 'transfers-list-module-tabs', 'label': T('🔀 طلبات التحويل · 🚛 قيد النقل', '🔀 Transfer requests · 🚛 In transit'),
             'text': T('ينقلك بين نصفي التحويل: الطلبات والموافقات هنا، والشحنات اللي صدرت فعلاً من SOFTECH في «قيد النقل».',
                       'Switches between the two halves: requests and approvals here, shipments actually issued in SOFTECH under "In transit".'),
             'when': T('بعد ما الطلب يتصرف في SOFTECH تابع الشحنة من «قيد النقل».', 'Once the request is issued in SOFTECH, follow the shipment under "In transit".')},
            {'target': 'transfers-list-new', 'label': T('+ طلب تحويل جديد', '+ New transfer request'),
             'text': T('يفتح نموذج طلب أصناف من فرع تاني عنده المخزون.', 'Opens the form to request items from another branch that has the stock.'),
             'when': T('لما فرعك محتاج صنف وفرع تاني عنده رصيد منه.', 'When your branch needs an item and another branch has it in stock.'),
             'open_hint': T('الزر بيظهر بس لو دورك عنده صلاحية إنشاء طلبات التحويل.', 'The button shows only if your role may create transfer requests.'),
             'more': T(
                 'استخدمه لما فرعك محتاج صنف موجود في فرع تاني (لحجز عميل أو نقص عندك).\n• بيفتح صفحة «طلب تحويل مخزون جديد»: الفرعين، الأصناف بالكميات، والملاحظات.\n• الطلب نفسه مش بيحرّك مخزون — الحركة الفعلية بتحصل لما الفرع المصدر يصدر التحويل في SOFTECH.',
                 'Use it when your branch needs an item that another branch has (for a customer reservation or a shortage).\n• It opens the "New stock transfer request" page: both branches, items with quantities, and notes.\n• The request itself moves no stock — the real movement happens when the supplying branch issues the transfer in SOFTECH.')},
            {'target': 'transfers-list-tabs', 'label': T('الكل · مسوداتي · بانتظار الموافقة …', 'All · My drafts · Waiting …'),
             'text': T('يحصر القائمة في مرحلة واحدة من مراحل الطلب.', 'Limits the list to one stage of the request.'),
             'when': T('لو فرعك هو المصدر ابدأ بـ«بانتظار الموافقة» — فروع تانية مستنياك.',
                       'If your branch is the supplier, start with "Waiting for approval" — other branches are waiting on you.'),
             'more': T(
                 'كل تبويب حالة بيعرض الطلبات اللي في المرحلة دي:\n• «مسوداتي»: لسه ما اتقدمتش، و«يحتاج تعديل»: الفرع المصدر رجّعها بملاحظات.\n• «بانتظار الموافقة»: لو فرعك هو المصدر، دي طلبات فروع تانية مستنياك.\n• «معتمد» ← «تم الإرسال للـ ERP» ← «مكتمل»، و«ملغي» للي اتلغى.',
                 'Each status tab shows the requests at that stage:\n• "My drafts": not submitted yet, and "Needs revision": the supplying branch sent it back with notes.\n• "Waiting for approval": if your branch is the supplier, these are other branches waiting on you.\n• "Approved" → "Sent to ERP" → "Completed", and "Cancelled" for cancelled ones.')},
            {'target': 'transfers-list-search', 'label': T('🔍 بحث برقم الطلب...', '🔍 Search by request number...'),
             'text': T('اكتب رقم الطلب (مثل TR-000123)؛ البحث بيشتغل بعد ما توقف كتابة لحظة.', 'Type the request number (like TR-000123); the search runs a moment after you stop typing.'),
             'more': T(
                 'اكتب رقم الطلب عشان توصله على طول.\n• جنبه فلاتر الفرع الطالب والفرع المصدر والتاريخ لو عايز تضيّق القائمة.',
                 'Type the request number to jump straight to it.\n• Next to it are requesting-branch, supplying-branch and date filters to narrow the list.')},
            {'target': 'transfers-list-filters', 'label': T('الفرع الطالب · الفرع المصدر · من · إلى', 'Requesting · Supplying · From · To'),
             'text': T('فلتر بالفرع الطالب أو المصدر وبفترة الإنشاء. «مسح الفلاتر» يرجّع كل حاجة.',
                       'Filter by requesting or supplying branch and by creation period. "Clear filters" resets them.')},
            {'target': 'transfers-list-view', 'label': T('☰ قائمة · ⬛ كانبان', '☰ List · ⬛ Kanban'),
             'text': T('القائمة جدول مفصّل، والكانبان أعمدة حسب المرحلة.', 'The list is a detailed table; Kanban shows columns by stage.'),
             'when': T('الكانبان مفيد للمتابعة اليومية لمين واقف فين.', 'Kanban is handy for a daily look at what is stuck where.'),
             'more': T(
                 '• «☰ قائمة»: جدول فيه رقم الطلب والفرعين والأصناف والحالة ومين عمله.\n• «⬛ كانبان»: أعمدة حسب الحالة، تشوف فيها الشغل ماشي فين بنظرة واحدة.\nالعرض بس اللي بيتغيّر — مفيش حاجة بتتحفظ.',
                 '• "☰ List": a table with request number, both branches, items, status and who created it.\n• "⬛ Kanban": columns by status, to see where the work stands at a glance.\nOnly the view changes — nothing is saved.'),
         },
            {'target': 'transfers-list-table', 'label': T('جدول طلبات التحويل', 'Transfer requests table'),
             'text': T('كل سطر طلب: الفرعين وعدد الأصناف والحالة. اضغط السطر يفتح الطلب.',
                       'Each row is a request: both branches, item count and status. Click a row to open it.'),
             'when': T('الأزرار جوه الطلب بتظهر حسب فرعك والحالة.', 'Inside the request, buttons depend on your branch and the status.'),
             'open_hint': T('الجدول في عرض «☰ قائمة» ولما يكون فيه طلبات.', 'The table shows in "☰ List" view when there are requests.')},
            {'target': 'transfers-list-kanban', 'label': T('لوحة المراحل', 'Stages board'),
             'text': T('أعمدة المراحل من «مسودة» لحد «مكتمل». اضغط أي كارت يفتح الطلب.',
                       'Stage columns from "Draft" to "Completed". Click a card to open the request.'),
             'when': T('لما تحب تشوف كل طلب واقف فين وعند مين في نظرة واحدة.', 'When you want to see at a glance where each request stands and who holds it.'),
             'open_hint': T('اختار «⬛ كانبان» من أعلى الصفحة.', 'Choose "⬛ Kanban" at the top of the page.')},
            {'target': 'transfers-list-table', 'label': T('جدول طلبات التحويل', 'Transfer requests table'), 'when': T('لما تحب تفتح طلب وتتابعه.', 'When you want to open a request and follow it up.'), 'wait': '/transfers/:id',
             'text': T('افتح أي طلب من القائمة — الجولة هتكمّل على صفحة تفاصيله. لو القائمة فاضية اضغط «إنهاء».',
                       'Open any request from the list — the tour continues on its detail page. If the list is empty, press "End".'),
             'more': TR_MORE_OPEN},
        ],
        'tour_continue': 'transfers.detail',
        'hints': [
            {'target': 'freshness-sync-now',
             'label': T('🔄 تحديث الآن', '🔄 Refresh now'),
             'text': T('يطلب مزامنة سريعة من SOFTECH للبيانات اللي الشاشة دي معتمدة عليها (قراءة بس)، والشريط يتحدّث لما تخلص.', 'Asks for a quick sync from SOFTECH of the data this screen relies on (read only); the bar updates when it finishes.'),
             'when': T('لما الشريط يقول إن البيانات قديمة وإنت محتاج أرقام دلوقتي.', 'When the bar says the data is old and you need current figures.'),
             'open_hint': T('للمدير ومسؤول النظام بس.', 'Admins and system staff only.')},
        ],
        'updated': '2026-12-19',
        'change_note': T('القائمة بتقول دلوقتي كام صف موجود فعلاً («المعروض س من ص») وفيها «تحميل المزيد» بدل ما تخفي الصفوف بعد أول دفعة. أرقام الحالات في العنوان وأعمدة الكانبان بتتعلّم «من المعروض» لحد ما تحمّل الباقي.', 'The list now says how many rows really exist ("Shown n of N") and has "Load more" instead of silently hiding rows after the first batch. The per-status numbers in the header and Kanban columns read "of the shown rows" until everything is loaded.'),
    },
    {
        'key': 'transfers.new',
        'routes': ['/transfers/new', '/m/transfers/new'],
        'title': T('طلب تحويل جديد', 'New transfer request'),
        'summary': T('نموذج طلب أصناف من فرع آخر، بعدة أصناف في طلب واحد.', 'The form to request items from another branch, several items per request.'),
        'audience': T('الفرع الذي يحتاج الصنف، أو المشرف.', 'The branch that needs the item, or a supervisor.'),
        'steps': _NEW_STEPS + [
            T('«📲 نبّه على الموبايل» (يظهر لو الإدارة فعّلته): يصل واتساب لمسؤول صرف تحويلات المخزن الرئيسي، ثم تنبيهات تغيّر الحالة لموبايل الفرع.',
              '"📲 Alert by phone" (shown when management enabled it): a WhatsApp message reaches the HQ dispatch owner, then status-change alerts go to the branch mobile.'),
        ],
        'tips': [T('لو دورك ما عندوش صلاحية الإنشاء هنا، الشاشة بتقول «ليس لديك صلاحية الإنشاء هنا» بدل النموذج — اطلب الصلاحية من المدير.', 'If your role has no create permission here, the screen says so instead of showing the form — ask your manager for the permission.'),
                 T('بعد ما تختار أو تمسح صنف، المؤشر بيروح لخانة كميته — اكتب الكمية واضغط Enter يرجع لخانة البحث للصنف اللي بعده.', 'After you pick or scan an item the cursor goes to its quantity — type it and press Enter to go back to the search for the next item.'),
            T('«حفظ وتقديم» متعلّم من الأول، فالطلب بيوصل للفرع المصدر بضغطة واحدة. شيل العلامة لو عايزه مسودة. ولو التقديم اترفض ما بيتحفظش حاجة، فالضغط تاني مش بيعمل طلب مكرر.',
              '"Save & submit" is ticked from the start, so one press sends the request. Untick it to keep a draft. A refused submit saves nothing, so pressing again never makes a duplicate.'),
            T('لو صنف «لا يوجد مخزون في أي فرع» فالتحويل لن يفيد — سجّله كطلب ضائع أو نقص للمشتريات.',
              'If an item shows "no stock in any branch", a transfer will not help — record it as lost demand or a shortage for purchasing.'),
        ],
        'related': ['transfers.list', 'demand.list', 'shortage.list'],
        'tour': [
            {'target': 'transfers-new-branches', 'label': T('الفرع الطالب * · الفرع المصدر *', 'Requesting branch * · Supplying branch *'),
             'text': T('الفرع الطالب هو اللي محتاج الصنف (فرعك عادةً؛ وصلاحية كل الفروع تختار أي فرع)، والمصدر عنده المخزون.',
                       'The requesting branch needs the item (usually yours; all-branch access picks any); the supplying branch has the stock.'),
             'warn': T('ماينفعش الفرعين يبقوا نفس الفرع. راجع الاختيار — الطلب بيروح للفرع المصدر اللي اخترته.',
                       'The two branches cannot be the same. Check your choice — the request goes to the supplier you pick.'),
             'more': T(
                 '• «الفرع الطالب»: الفرع اللي محتاج الصنف (فرعك عادةً).\n• «الفرع المصدر (يمتلك المخزون)»: الفرع اللي هيبعت.\nالاتنين إجباريين ومينفعش يكونوا نفس الفرع. اختار المصدر بدري عشان رصيده يظهر جنب كل صنف.',
                 '• "Requesting branch": the branch that needs the item (usually yours).\n• "Supplying branch (has the stock)": the branch that will send.\nBoth are required and cannot be the same branch. Pick the supplier early so its stock shows next to each item.')},
            {'target': 'transfers-new-items', 'label': T('الأصناف المطلوبة', 'Requested items'),
             'text': T('ابحث بالاسم أو الكود أو امسح الباركود، واكتب الكمية لكل صنف. تقدر تضيف أكتر من صنف.',
                       'Search by name or code or scan the barcode, and enter a quantity per item. You can add several items.'),
             'when': T('علامة ✕ جنب الصنف بتشيله من الطلب.', 'The ✕ next to an item removes it from the request.'),
             'more': T(
                 'ابحث بالاسم أو الكود أو الباركود (القارئ الضوئي شغال) وضيف كل صنف، واكتب الكمية لكل واحد (إجبارية).\n• تحت كل صنف بيظهر رصيده في الفرع المصدر وفي باقي الفروع اللي عندها منه.\n• لو ظهر «لا يوجد مخزون في أي فرع» التحويل مش هيفيد — سجّله طلب ضائع أو نقص للمشتريات.',
                 'Search by name, code or barcode (the scanner works), add each item and enter its quantity (required).\n• Under each item its stock at the supplying branch and other branches that have it is shown.\n• If "no stock in any branch" appears, a transfer will not help — record lost demand or a shortage for purchasing.')},
            {'target': 'transfers-new-stock', 'label': T('🏭 رصيد الفروع', '🏭 Branch stock'),
             'text': T('تحت كل صنف رصيده في الفرع المصدر (مميز) وفي باقي الفروع.',
                       'Under each item: its stock at the supplying branch (highlighted) and at the other branches.'),
             'when': T('لو المصدر رصيده صفر اختار فرع تاني عنده الصنف. «لا يوجد مخزون في أي فرع» = سجّله نقص للمشتريات.',
                       'If the supplier shows zero, pick another branch. "No stock in any branch" = record it as a shortage.'),
             'open_hint': T('بيظهر بعد ما تضيف صنف واحد على الأقل.', 'Appears after you add at least one item.')},
            {'target': 'transfers-new-notes', 'label': T('ملاحظات عامة (اختياري)', 'General notes (optional)'),
             'text': T('اكتب سبب الطلب أو أولويته — الفرع المصدر بيقراها وهو بيراجع.',
                       'Write the reason or priority — the supplying branch reads it while reviewing.'),
             'more': T(
                 'اكتب سبب الطلب أو أي تفاصيل للفرع المصدر (مثلاً: لحجز عميل، نقص متكرر، مستعجل).\n• اختياري، بس بيساعد الفرع المصدر يقرر بسرعة.',
                 'Write the reason or any details for the supplying branch (e.g. for a customer reservation, repeated shortage, urgent).\n• Optional, but it helps the supplying branch decide quickly.')},
            {'target': 'transfers-new-send-now', 'label': T('حفظ وتقديم الطلب مباشرةً', 'Save and submit right away'),
             'text': T('متعلّم من الأول: الطلب بيتقدّم للفرع المصدر فوراً. شيل العلامة عشان يتحفظ مسودة.',
                       'Ticked from the start: the request goes to the supplying branch at once. Untick it to keep a draft.'),
             'warn': T('بعد التقديم الفرع المصدر بيتبلّغ ومش هتقدر تعدّل الأصناف إلا لو طلب تعديل.',
                       'After submitting, the supplier is notified and you cannot edit items unless they ask for changes.'),
             'more': T(
                 '• من غير العلامة: الزر بيبقى «💾 حفظ كمسودة» والطلب بيتحفظ عندك من غير ما يوصل للفرع المصدر.\n• بالعلامة: الزر بيبقى «📤 حفظ وتقديم» والطلب بيروح «بانتظار الموافقة» عند الفرع المصدر على طول.',
                 '• Unticked: the button reads "💾 Save as draft" and the request is kept with you without reaching the supplying branch.\n• Ticked: the button reads "📤 Save & submit" and the request goes straight to "Waiting for approval" at the supplying branch.')},
            {'target': 'transfers-new-submit', 'label': T('💾 حفظ كمسودة · 📤 حفظ وتقديم', '💾 Save as draft · 📤 Save & submit'),
             'text': T('يحفظ الطلب. المسودة بترجع للقائمة، والتقديم بيفتح الطلب مباشرة.',
                       'Saves the request. A draft returns to the list; submitting opens the request.'),
             'when': T('الطلب نفسه مابيحرّكش أي مخزون — الحركة الفعلية في SOFTECH بعد الاعتماد.',
                       'The request itself moves no stock — the real movement happens in SOFTECH after approval.'),
             'more': T(
                 'بيتأكد من الفرعين والأصناف والكميات قبل الحفظ.\n• المسودة بترجعك للقائمة، و«حفظ وتقديم» بيفتح صفحة الطلب الجديد.\n• المسودة تقدر تعدّلها وتقدّمها بعدين بـ «تقديم الطلب».',
                 'It checks the branches, items and quantities before saving.\n• A draft takes you back to the list, and "Save & submit" opens the new request\'s page.\n• A draft can be edited and submitted later with "Submit".')},
        ],
        'hints': [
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
        'change_note': T('اللي ما عندوش صلاحية الإنشاء بيشوف سطر هادي بدل نموذج كان السيرفر هيرفضه، وزر «جديد هنا؟» بقى فوق تحت العنوان على الموبايل · اختيار الفرع الطالب لأي دور له صلاحية كل الفروع',
                         'Without the create permission you see a calm line instead of a form the server would refuse; on the phone the «New here?» chip now sits at the top, under the header · Any role with all-branch access picks the requesting branch'),
    },
    {
        'key': 'transfers.detail',
        'routes': ['/transfers/:id', '/m/transfers/:id'],
        'title': T('تفاصيل طلب التحويل', 'Transfer request details'),
        'summary': T(
            'طلب تحويل واحد: الفرعان، الأصناف بالكميات المطلوبة والمعتمدة والمستلمة ومخزونها في الفروع، مسار الطلب (إنشاء ← تقديم ← مراجعة ← إرسال ERP ← اكتمال)، '
            'المحادثة، ومطابقة مستند SOFTECH. الأزرار المعروضة هي فقط المسموح لك بها حسب فرعك والحالة.',
            'One transfer request: both branches, items with requested, approved and received quantities and their stock, the request path '
            '(created → submitted → reviewed → sent to ERP → completed), the chat, and the SOFTECH document match. Only the buttons you are allowed to use '
            'for your branch and the current status are shown.'),
        'audience': T('الفرع الطالب والفرع المصدر والمشرف.', 'The requesting branch, the supplying branch and supervisors.'),
        'steps': [
            T('بجوار الحالة شارة «📲» تبيّن وصول تنبيه الموبايل (أُرسل / وصل / قُرئ / استلم / صُعّد / انتهى) وملاحظة المستلم.',
              'Next to the status a "📲" chip shows how the phone alert is going (Sent / Delivered / Read / Received / Escalated / Expired) and the recipient\'s remark.'),
            T('الفرع الطالب: أضف/عدّل الأصناف في المسودة ثم «تقديم الطلب».', 'Requesting branch: add/edit items in the draft, then "Submit".'),
            T('في لوحة «تجهيز التحويل»: المجهِّز يراجع التشغيلات والأرصدة ويحفظ، ثم يقدّم الطلب. المعتمِد (مدير صيدلية الفرع المصدر أو المشتريات/الإدارة/الجودة — وليس من جهّز) يضغط «اعتماد ← إدخال يدوي» بالكمية المعتمدة لكل صنف، أو «رفض» بسبب، أو «طلب تعديل».',
              'In the "Transfer preparation" panel: the preparer reviews lots and stock, saves, then submits. The approver (supplying branch pharmacy manager or purchasing/admin/QA — never the preparer) presses "Approve → manual entry" with the approved quantity per item, or "Reject" with a reason, or "Request changes".'),
            T('بعد الاعتماد: الفرع المصدر يفتح لوحة التجهيز ويخفض أي كمية لا يقدر يشحنها (لا زيادة) ويضغط «✓ تم التجهيز» — الحالة «تم التجهيز».',
              'After approval: the supplying branch opens the packing panel, lowers any quantity it cannot ship (never raises) and presses "✓ Packed" — the status becomes "Packed".'),
            T('عند الاعتماد اختر طريقة الإدخال: «يدوي» (الافتراضي) أو «مباشر في سوفتك». «مباشر» يظهر فقط حين يكون مسموحاً (الكتابة المباشرة مفعّلة ومتاحة لك وللفرع)، وإلا يظهر سبب صغير رمادي تحت الاختيار.',
              'When approving, choose the entry route: "manual" (default) or "direct in SOFTECH". "Direct" appears only when allowed (direct writing switched on and available for you and the branch); otherwise a small grey reason shows under the choice.'),
            T('في لوحة التجهيز (الطريقة المباشرة) افتح «معاينة إذن الصرف» لترى صفوف المستند 125 كما ستُكتب في سوفتك (التكلفة «—» لمن لا يملك صلاحيتها). ضغط «✓ تم التجهيز» في الطريقة المباشرة يكتب الإذن في سوفتك فعلاً، والنتيجة تظهر بالأخضر (كُتب/تُبنّي) أو الأصفر (غير مؤكد) أو الأحمر (تعذّر/رُفض).',
              'In the packing panel (direct route) open "Issue-document preview" to see the doc 125 rows as they will be written to SOFTECH (cost shows "—" without the permission). Pressing "✓ Packed" on the direct route really writes the document to SOFTECH; the result shows green (written/adopted), amber (unclear) or red (failed/refused).'),
            T('لو ظهرت «جارٍ الإدخال في سوفتك» أو «تعذّر الإدخال — يحتاج شخصاً»: اقرأ السبب، واضغط «تحقق وأعد المحاولة»، أو (للمعتمِد) «حوّل إلى إدخال يدوي» / «إلغاء» بعد كتابة سبب من ٥ أحرف على الأقل في الخانة التي تظهر مكانها. الإلغاء مرفوض أثناء «جارٍ الإدخال» لأن الإذن قد يكون وُلد في سوفتك.',
              'If "Entering in SOFTECH" or "Entry failed — needs a person" shows: read the reason and press "Verify and retry", or (approver) "Switch to manual entry" / "Cancel" after typing a reason of at least 5 characters in the field that appears in place. Cancel is refused while "Entering" because the document may already exist in SOFTECH.'),
            T('إذا رُفض الإدخال المباشر (الرصيد أو التشغيلة تغيّرت) يرجع الطلب إلى «معتمد» والسبب يظهر في لوحة التجهيز. إعادة التجهيز تختار نفس التشغيلات، فإن بقي الرفض يضغط المعتمِد «حوّل إلى إدخال يدوي» بسبب مكتوب؛ يبقى الطلب «معتمد» ويُجهَّز بالطريقة اليدوية. وكذلك طلب «تم التجهيز» مباشر لا يمكن كتابته (الكتابة المباشرة متوقفة أو غير متاحة للفرع) يظهر له نفس الزر.',
              'If a direct entry is refused (the stock or the lot changed) the request comes back to "Approved" and the reason shows in the packing panel. Re-packing picks the same lots, so if the refusal stays the approver presses "Switch to manual entry" with a written reason; the request stays "Approved" and is packed on the manual route. A packed direct request that cannot be written (direct writing switched off or not available for the branch) shows the same button.'),
            T('قبل الإدخال المباشر: الصنف الذي لا يتتبع الصلاحية في سوفتك يُراجع على رصيده فقط، والتشغيلة تُطابق بتاريخ الصلاحية وحده. يُرفض الإدخال المباشر إذا كان نفس الإذن (نفس الفرعين ونفس الكميات) في قائمة روبوت الإدخال — ألغه هناك أو «حوّل إلى إدخال يدوي»؛ وإذا كان الروبوت حفظه بالفعل تحقق في SOFTECH ثم ألغِ الطلب أو حوّله إلى يدوي. المستند الذي أوقفه الروبوت بسبب هذا الطلب لا يمنعه. وإذا تغيّرت تكلفة صنف في سوفتك أثناء الإدخال لا يُحفظ شيء: «تحقق وأعد المحاولة».',
              'Before a direct entry: an item SOFTECH does not track by expiry is checked on its stock only, and a lot is matched on its expiry date alone. A direct entry is refused when the same issue (same two branches, same quantities) is in the RPA robot\'s queue — cancel it there or "Switch to manual entry"; if the robot already saved it, check SOFTECH, then cancel the request or switch it to manual. A robot document parked because of this request does not block it. If an item\'s cost changes in SOFTECH during the entry nothing is saved: "Verify and retry".'),
            T('على الموبايل تظهر حالة الإدخال وسببه فقط؛ «تحقق وأعد المحاولة» و«حوّل إلى إدخال يدوي» من الكمبيوتر.',
              'On the phone only the entry status and its reason show; "Verify and retry" and "Switch to manual entry" are on the desktop.'),
            T('بعد الاعتماد: أصدر التحويل في SOFTECH ثم «إرسال للـ ERP» واكتب مرجع المستند. يمكنك «تسجيل الإرسال» باسم مندوب التوصيل.',
              'After approval: issue the transfer in SOFTECH, then "Send to ERP" with the document reference. You can "Record dispatch" with the courier name.'),
            T('الفرع الطالب عند وصول الشحنة: «تأكيد الاستلام» بالكمية المستلمة فعلاً لكل صنف — هذا يغلق الطلب.',
              'Requesting branch when the shipment arrives: "Confirm receipt" with the quantity actually received per item — this closes the request.'),
            T('قسم «مطابقة مستند ERP» يعرض هل المستند في SOFTECH مطابق أو جزئي أو غير موجود، ويُفحص تلقائياً كل 30 دقيقة.',
              'The "ERP document match" section shows whether the SOFTECH document is matched, partial or missing; it is checked every 30 minutes.'),
        ],
        'tips': [
            _COLUMN_DRAG_TIP,
            T('الملف اللي عدّى مدة الاحتفاظ بيظهر مكانه «أُزيل وفق سياسة الاحتفاظ» ومعاه التاريخ.',
              'A file past its keep period shows "removed under retention" with the date.'),
            T('لو الطلب مرتبط بشحنة «قيد النقل» يظهر رابط «قيد النقل ←» لفتحها مباشرة.', 'If the request is linked to an in-transit shipment, a "In transit ←" link opens it.'),
            T('لا تعتمد كمية أكبر من المتاح فعلاً في فرعك.', 'Do not approve more than you actually have.'),
            T('«اعتماد ← كتابة في سوفتك» و«اعتماد ← الروبوت» ظاهرين معطّلين: «يأتي في المرحلة التالية». المتاح الآن «إدخال يدوي».', '"Approve → write in SOFTECH" and "Approve → robot" show disabled: "coming in the next stage". Only "manual entry" is available now.'),
            T('الصور اللي بترفقها في الرسائل والملاحظات بتتصغّر تلقائيًا (أطول ضلع ١٦٠٠ بكسل)، والكلام فيها بيفضل واضح.',
              'Photos you attach to messages and notes are shrunk automatically (longest side 1600 px); the text on them stays readable.'),
        ],
        'related': ['transfers.list', 'transfers.transits'],
        'tour': [
            {'target': 'transfers-detail-actions', 'label': T('طباعة · واتساب · أزرار الخطوة التالية', 'Print · WhatsApp · next-step buttons'),
             'text': T('شريط الإجراءات: طباعة إيصال الطلب، مشاركته واتساب، وأزرار المرحلة المسموحة لك بس.',
                       'The action bar: print the request, share it on WhatsApp, and only the stage buttons you may use.'),
             'when': T('لو مفيش زر خطوة، الدور على الفرع التاني.', 'If no stage button shows, it is the other branch turn.'),
             'more': T(
                 '«طباعة» و«واتساب» لمشاركة الطلب، وبعدهم أزرار الخطوة الجاية — بتظهر بس اللي مسموح لك حسب فرعك والحالة:\n• الفرع الطالب: «تقديم الطلب»، «إلغاء الطلب» (قبل الاعتماد)، و«🏁 تأكيد الاستلام».\n• الفرع المصدر: «اعتماد»، «رفض» بسبب، «✏️ طلب تعديل»، «🚀 إرسال للـ ERP» بعد إصدار التحويل في SOFTECH، و«🚚 تسجيل الإرسال» باسم المندوب.\n«إرسال للـ ERP» بيسجّل الحالة والمرجع هنا بس — مش بيكتب في SOFTECH.',
                 '"Print" and "WhatsApp" to share the request, then the next-step buttons — only those allowed for your branch and the status show:\n• Requesting branch: "Submit", "Cancel request" (before approval), and "🏁 Confirm receipt".\n• Supplying branch: "Approve", "Reject" with a reason, "✏️ Request changes", "🚀 Send to ERP" after issuing the transfer in SOFTECH, and "🚚 Record dispatch" with the courier name.\n"Send to ERP" only records the status and reference here — it does not write to SOFTECH.')},
            {'target': 'transfers-detail-items', 'label': T('💊 الأصناف', '💊 Items'),
             'text': T('المطلوب والمعتمد والمستلم لكل صنف ورصيده. «جزئي» و«نقص» بيوضحوا الفرق.',
                       'Requested, approved and received per item, with stock. "Partial" and "Short" show the gaps.'),
             'when': T('في المسودة أو «يحتاج تعديل» تقدر «+ إضافة صنف» أو تشيل صنف.', 'In draft or "Needs revision" you can "+ Add item" or remove one.'),
             'more': T(
                 'الأصناف بالكمية المطلوبة، والمعتمدة بعد الموافقة، والمستلمة بعد تأكيد الاستلام.\n• قارن المعتمد بالمستلم — أي فرق محتاج متابعة بين الفرعين.',
                 'The items with the requested quantity, the approved quantity after approval, and the received quantity after receipt is confirmed.\n• Compare approved with received — any gap needs follow-up between the branches.')},
            {'target': 'transfers-detail-submit', 'label': T('تقديم الطلب', 'Submit request'),
             'text': T('يبعت الطلب للفرع المصدر ويبلّغه. الحالة تبقى «بانتظار الموافقة».',
                       'Sends the request to the supplying branch and notifies it. Status becomes "Waiting for approval".'),
             'open_hint': T('يظهر للفرع الطالب لما الطلب مسودة أو «يحتاج تعديل» وفيه أصناف.', 'Shown to the requesting branch on a draft or "Needs revision" with items.')},
            {'target': 'transfers-prepare-approve', 'label': T('اعتماد ← إدخال يدوي', 'Approve → manual entry'),
             'text': T('يعتمد الطلب بالكميات المكتوبة في اللوحة — تقدر تعتمد كمية أقل (جزئي).',
                       'Approves the request with the quantities typed in the panel — you may approve less (partial).'),
             'warn': T('اعتمد اللي عندك فعلاً على الرف بس. الاعتماد بيتسجل باسمك وبيبلّغ الفرع الطالب.',
                       'Approve only what is really on your shelf. It is recorded under your name and notifies the requester.'),
             'open_hint': T('لمدير صيدلية المصدر أو المشتريات/الإدارة، والطلب «بانتظار الموافقة»، وليس لمن جهّزه.', 'For the source pharmacy manager or purchasing/admin, on a request waiting for approval, never the preparer.'),
             'more': TR_MORE_APPROVE},
            {'target': 'transfers-prepare-vehicle', 'label': T('يدوي / مباشر في سوفتك', 'Manual / Direct in SOFTECH'),
             'text': T('اختر طريقة الإدخال قبل الاعتماد: «يدوي» (الافتراضي) أو «مباشر في سوفتك».',
                       'Pick the entry route before approving: "Manual" (default) or "Direct in SOFTECH".'),
             'more': T('«يدوي»: شخص يدخل المستند في سوفتك. «مباشر في سوفتك»: النظام يكتب إذن الصرف 125 بنفسه عند «✓ تم التجهيز».',
                       '"Manual": a person types the document in SOFTECH. "Direct in SOFTECH": the system writes the issue document 125 itself when "✓ Packed" is pressed.'),
             'warn': T('«مباشر» لا يظهر إلا حين يكون مسموحاً؛ وإلا يظهر السبب تحت الاختيار.', '"Direct" shows only when allowed; otherwise the reason shows under the choice.'),
             'open_hint': T('للمعتمِد والطلب «بانتظار الموافقة».', 'For the approver, on a request that is "Waiting for approval".')},
            {'target': 'transfers-preview-125', 'label': T('معاينة إذن الصرف', 'Issue-document preview'),
             'text': T('لوحة مطويّة: رأس وصفوف المستند 125 كما ستُكتب في سوفتك.',
                       'A collapsed panel: the header and rows of doc 125 as they will be written to SOFTECH.'),
             'more': T('تُحمَّل عند الفتح فقط، مع ملاحظة رقم المستند. التكلفة «—» لمن لا يملك صلاحيتها.',
                       'Loaded only when opened, with the document-number note. Cost shows "—" without the permission.'),
             'open_hint': T('في لوحة التجهيز للطريقة المباشرة، وفي لوحة «جارٍ الإدخال / تعذّر الإدخال».', 'In the packing panel on the direct route, and in the "Entering / Entry failed" panel.')},
            {'target': 'transfers-write-panel', 'label': T('تحقق وأعد المحاولة · تحويل لليدوي', 'Verify and retry · Switch to manual'),
             'text': T('عند تعذّر الإدخال المباشر: أعد المحاولة بعد التحقق، أو حوّل لليدوي، أو ألغِ.',
                       'When the direct entry fails: verify and retry, switch to manual, or cancel.'),
             'more': T('«تحقق وأعد المحاولة» يبحث عن الإذن في سوفتك أولاً (فلا يُكتب مرتين) ثم يكتب. «حوّل إلى إدخال يدوي» أو «إلغاء» للمعتمِد، بسبب مكتوب (٥ أحرف على الأقل) في خانة تظهر مكانها دون نافذة.',
                       '"Verify and retry" looks the document up in SOFTECH first (so it is never written twice), then writes. "Switch to manual entry" or "Cancel" are for the approver, with a written reason (at least 5 characters) in a field that appears in place — no popup.'),
             'warn': T('الإلغاء مرفوض أثناء «جارٍ الإدخال» لأن الإذن قد يكون وُلد في سوفتك. تحقق أولاً.', 'Cancel is refused while "Entering" because the document may already exist in SOFTECH. Verify first.'),
             'open_hint': T('تظهر في حالتي «جارٍ الإدخال» و«تعذّر الإدخال».', 'Shown on the "Entering" and "Entry failed" statuses.')},
            {'target': 'transfers-detail-reject', 'label': T('رفض', 'Reject'),
             'text': T('يرفض الطلب بسبب مكتوب إجباري، ثم «تأكيد الرفض».', 'Rejects the request with a required written reason, then "Confirm rejection".'),
             'warn': T('الرفض نهائي — الفرع الطالب لازم يعمل طلب جديد. لو محتاج تغيير بس استخدم «طلب تعديل».',
                       'Rejection is final — the requester must start a new request. If only a change is needed, use "Request changes".'),
             'open_hint': T('للفرع المصدر والطلب «بانتظار الموافقة».', 'For the supplying branch, on a request waiting for approval.')},
            {'target': 'transfers-detail-revision', 'label': T('✏️ طلب تعديل', '✏️ Request changes'),
             'text': T('يرجّع الطلب للفرع الطالب بملاحظاتك عشان يعدّله ويقدّمه تاني.',
                       'Returns the request to the requester with your notes so they edit and resubmit it.'),
             'open_hint': T('للفرع المصدر والطلب «بانتظار الموافقة».', 'For the supplying branch, on a request waiting for approval.')},
            {'target': 'transfers-detail-send-erp', 'label': T('🚀 إرسال للـ ERP', '🚀 Send to ERP'),
             'text': T('بعد ما تصدر التحويل في SOFTECH، سجّل هنا رقم المستند. النظام بيدوّر عليه في SOFTECH.',
                       'After you issue the transfer in SOFTECH, record the document number here. The system looks it up.'),
             'warn': T('الزر مابيكتبش في SOFTECH. اضغطه بعد إصدار التحويل فعلاً، واكتب رقم المستند الصحيح.',
                       'This button does not write to SOFTECH. Press it only after the transfer is really issued, with the right number.'),
             'open_hint': T('للفرع المصدر بعد الاعتماد (الحالة «معتمد»).', 'For the supplying branch after approval (status "Approved").')},
            {'target': 'transfers-detail-dispatch', 'label': T('🚚 تسجيل الإرسال', '🚚 Record dispatch'),
             'text': T('يسجّل اسم مندوب التوصيل اللي خد الشحنة ووقت خروجها.', 'Records the courier who took the shipment and when it left.'),
             'open_hint': T('للفرع المصدر بعد «تم الإرسال للـ ERP» ولمرة واحدة.', 'For the supplying branch after "Sent to ERP", once.')},
            {'target': 'transfers-detail-receive', 'label': T('🏁 تأكيد الاستلام', '🏁 Confirm receipt'),
             'text': T('الفرع الطالب يكتب الكمية المستلمة فعلاً لكل صنف، والطلب يتقفل «مكتمل».',
                       'The requesting branch enters the quantity actually received per item, and the request closes as "Completed".'),
             'warn': T('عدّ الشحنة قبل التأكيد — الإغلاق نهائي. الاستلام في SOFTECH (مستند 25) لسه مطلوب.',
                       'Count the shipment before confirming — closing is final. The SOFTECH receipt (doc 25) is still required.'),
             'open_hint': T('للفرع الطالب لما الحالة «تم الإرسال للـ ERP».', 'For the requesting branch when the status is "Sent to ERP".')},
            {'target': 'transfers-detail-cancel-packed', 'label': T('إلغاء التحويل (بعد التجهيز)', 'Cancel transfer (after packing)'),
             'text': T('اكتب سبب الإلغاء ثم «إلغاء التحويل» (ضغطتين للتأكيد). يلغي الطلب المجهّز، ويُسجَّل السبب في سجل التدقيق والمحادثة.',
                       'Type the reason, then "Cancel transfer" (press twice to confirm). It cancels the packed request; the reason is written to the audit log and the chatter.'),
             'warn': T('السبب مطلوب. للمعتمِدين فقط (مدير صيدلية المصدر أو المشتريات/الإدارة/الجودة) — وقاعدة الشخصين لا تنطبق.',
                       'The reason is required. Approvers only (source pharmacy manager, purchasing, admin, QA); the two-person rule does not apply.'),
             'open_hint': T('يظهر لما تكون الحالة «تم التجهيز» ودورك معتمِد.', 'Shows when the status is "Packed" and you are an approver.')},
            {'target': 'transfers-detail-desktop-note', 'label': T('الاعتماد والتجهيز من الكمبيوتر', 'Approving and packing are on the desktop'),
             'text': T('على الموبايل لا يوجد اعتماد ولا تجهيز ولا إلغاء لتحويل مجهّز — تظهر هذه الملاحظة بدل الأزرار. نفّذها من شاشة الكمبيوتر.',
                       'The phone has no approve, pack or cancel-packed action — this note replaces the buttons. Do them on the desktop screen.'),
             'open_hint': T('على الموبايل، لمن يملك صلاحية الاعتماد أو التجهيز.', 'On the phone, for someone who may approve or pack.')},
            {'target': 'transfers-detail-cancel', 'label': T('إلغاء الطلب', 'Cancel request'),
             'text': T('يلغي الطلب. متاح قبل الاعتماد بس. اضغط مرتين: أول ضغطة الزر يحمرّ ويكتب «تأكيد إلغاء الطلب؟» لمدة 4 ثواني، والتانية تنفّذ.', 'Cancels the request. Only before approval. Press twice: the first press turns it red ("Confirm cancel?") for 4 s; the second does it.'),
             'warn': T('الإلغاء نهائي ومش بيترجع. لو الفرع المصدر بدأ يجهّز كلّمه الأول.',
                       'Cancelling is final. If the supplier already started preparing, call them first.'),
             'open_hint': T('للفرع الطالب لما الطلب مسودة أو بانتظار الموافقة أو يحتاج تعديل.', 'For the requesting branch on a draft, waiting or needs-revision request.')},
            {'target': 'transfers-detail-erp-match', 'label': T('مطابقة مستند ERP', 'ERP document match'),
             'text': T('هل مستند التحويل موجود في SOFTECH ومطابق للأصناف؟ مطابق / جزئي / غير موجود. بيتفحص كل 30 دقيقة.',
                       'Is the transfer document in SOFTECH and does it match the items? Matched / partial / missing. Checked every 30 min.'),
             'when': T('الإدارة والمشتريات يقدروا «🔍 فحص الآن» بدل الانتظار.', 'Admin and purchasing can press "🔍 Check now" instead of waiting.'),
             'open_hint': T('يظهر بعد «إرسال للـ ERP».', 'Appears after "Send to ERP".')},
            {'target': 'transfers-detail-chatter', 'label': T('💬 المحادثة', '💬 Chat'),
             'text': T('رسائل بين الفرعين على نفس الطلب، مع سجل كل خطوة اتعملت.',
                       'Messages between the two branches on this request, with a log of every step.'),
             'when': T('اكتب هنا أي اتفاق (موعد، بديل كمية) بدل التليفون عشان يفضل متسجل.',
                       'Write any agreement (timing, quantity change) here instead of by phone, so it stays on record.'),
             'more': T(
                 'محادثة بين الفرعين على نفس الطلب: رسائل، ومرفقات، ورسائل صوتية.\n• استخدمها بدل التليفون عشان كل حاجة تفضل متسجّلة على الطلب.',
                 'A chat between the two branches on the request: messages, attachments and voice notes.\n• Use it instead of the phone so everything stays recorded on the request.')},
            {'target': 'transfers-detail-header', 'label': T('رقم الطلب وحالته', 'Request number and status'), 'when': T('أول ما تفتح الطلب.', 'As soon as you open the request.'),  # from the GitHub-side tour
             'text': T('رقم الطلب وحالته.',
                       'The request number and its status.'),
             'more': T(
                 'رقم الطلب وحالته، وتحتهم من أنهي فرع لأنهي فرع ومين عمله وإمتى.\n• لو التحويل اتصدر في SOFTECH بيظهر زر «🚛 قيد النقل ← رقم المستند» يفتح الشحنة في شاشة «قيد النقل».',
                 'The request number and status, with from which branch to which, who created it and when.\n• Once the transfer is issued in SOFTECH a "🚛 In transit ← document number" button opens the shipment on the "In transit" screen.')},
            {'target': 'transfers-detail-details', 'label': T('📋 التفاصيل', '📋 Details'), 'when': T('لما تحب تعرف مين طلب ومن أي فرع وإمتى.', 'When you want to know who asked, from which branch and when.'),  # from the GitHub-side tour
             'text': T('التفاصيل: الفرع الطالب والمصدر والتواريخ.',
                       'Details: requesting and supplying branch, dates.'),
             'more': T(
                 'الفرع الطالب والمصدر، الحالة، مين أنشأه ومين راجعه، ومرجع ERP لو اتكتب.\n• تحته قسم «مطابقة مستند ERP» بيقولك المستند في SOFTECH مطابق ولا جزئي ولا مش موجود.',
                 'Requesting and supplying branch, status, who created and who reviewed it, and the ERP reference if entered.\n• Below it the "ERP document match" section tells you whether the SOFTECH document is matched, partial or missing.')},
        ],
        'hints': [
            {'target': 'transfers-prepare-refresh', 'label': T('⟳ تحديث الأرصدة', '⟳ Refresh balances'),
             'text': T('يعيد قراءة رصيد فرع المصدر اللحظي والتشغيلات، ومعاه وقت «حتى» للرصيد.', 'Re-reads the supplying branch live stock and lots, with the as-of time of the balance.'),
             'when': T('قبل الاعتماد بدقائق أو لو الرصيد قديم.', 'Just before approving, or when the balance looks old.'),
             'open_hint': T('يظهر في لوحة «تجهيز التحويل» لطلب مسودة أو بانتظار الموافقة.', 'Shows in the "Transfer preparation" panel on a draft or waiting request.')},
            {'target': 'transfers-prepare-grid', 'label': T('جدول التجهيز', 'Preparation grid'),
             'text': T('لكل صنف: الكمية، التشغيلة والصلاحية، رصيد المصدر اللحظي، رصيد المستلم، بيعه الشهري، وما في الطريق.', 'Per item: quantity, lot and expiry, live source stock, receiver stock and monthly sales, and goods in transit.'),
             'when': T('رتّب بالعمود، وتنقّل بالأسهم ↑↓. «؟» يعني رصيد المصدر غير متاح الآن.', 'Sort by a column and move with ↑↓. "?" means the source stock is unavailable now.'),
             'open_hint': T('في لوحة «تجهيز التحويل».', 'In the "Transfer preparation" panel.')},
            {'target': 'transfers-prepare-lots', 'label': T('حفظ التشغيلات', 'Save lots'),
             'text': T('يحفظ التشغيلات اللي عدّلتها (الأقرب صلاحية مقترح تلقائياً).', 'Saves the lots you changed (the nearest expiry is suggested automatically).'),
             'warn': T('الخادم يرفض كمية أكبر من رصيد المصدر أو التشغيلة ويكتب السبب تحت اللوحة.', 'The server refuses a quantity above the source or lot balance and shows the reason under the panel.'),
             'open_hint': T('للمجهِّز على طلب مسودة أو «يحتاج تعديل» بعد «تعديل التشغيلات».', 'For the preparer on a draft or "Needs revision" request after "Edit lots".')},
            {'target': 'transfers-pack-qty', 'label': T('الكمية المُجهَّزة', 'Packed quantity'),
             'text': T('كمية كل صنف الخارجة فعلاً؛ تنزل فقط ولا تزيد عن المعتمد (Enter يعيدها للمعتمد).', 'The quantity of each item actually leaving; it can only go down from the approved (Enter resets it).'),
             'when': T('لما صنف ناقص أو تالف عند التجهيز.', 'When an item is short or damaged at packing.'),
             'open_hint': T('للفرع المصدر لما الطلب «معتمد».', 'For the supplying branch when the request is "Approved".')},
            {'target': 'transfers-pack-done', 'label': T('✓ تم التجهيز', '✓ Packed'),
             'text': T('يسجّل التجهيز بكل الأصناف ويحوّل الطلب لـ «تم التجهيز».', 'Records the packing with every item and moves the request to "Packed".'),
             'warn': T('لو كل الكميات صفر يتقفل الطلب «ملغي» عند التجهيز.', 'If every quantity is zero the request closes as "Cancelled" at packing.'),
             'open_hint': T('للفرع المصدر لما الطلب «معتمد».', 'For the supplying branch when the request is "Approved".')},
            {'target': 'transfers-detail-reject-confirm', 'label': T('تأكيد الرفض', 'Confirm rejection'),
             'text': T('يرفض الطلب بالسبب المكتوب ويبلّغ الفرع الطالب.', 'Rejects the request with the written reason and notifies the requesting branch.'),
             'when': T('بعد كتابة السبب. لو محتاج تعديل بس استخدم «طلب تعديل».', 'After writing the reason. If it only needs changes use "Request changes".'),
             'warn': T('الرفض نهائي — الفرع الطالب لازم يعمل طلب جديد.', 'Rejection is final — the requesting branch must make a new request.'),
             'open_hint': T('اضغط «رفض» الأول.', 'Press "Reject" first.')},
            {'target': 'transfers-detail-revision-submit', 'label': T('إرسال', 'Send'),
             'text': T('يرجّع الطلب للفرع الطالب بملاحظاتك عشان يعدّله ويقدّمه تاني.', 'Returns the request to the requesting branch with your notes to edit and resubmit.'),
             'when': T('بعد كتابة ملاحظات التعديل.', 'After writing the change notes.'),
             'open_hint': T('اضغط «✏️ طلب تعديل» الأول.', 'Press "✏️ Request changes" first.')},
            {'target': 'transfers-detail-send-erp-confirm', 'label': T('تأكيد الإرسال', 'Confirm send'),
             'text': T('يسجّل إن التحويل اتعمل في SOFTECH مع المرجع لو كتبته، والنظام يبدأ يدوّر على المستند.', 'Records that the transfer was made in SOFTECH, with the reference if typed; the system starts looking for the document.'),
             'when': T('بعد ما تصدر التحويل في SOFTECH فعلاً.', 'After you actually issue the transfer in SOFTECH.'),
             'warn': T('الزر مابيكتبش في SOFTECH — لو ضغطته قبل الإصدار الطلب هيفضل «غير موجود».', 'This does not write to SOFTECH — pressed before issuing, the request stays "not found".'),
             'open_hint': T('اضغط «🚀 إرسال للـ ERP» الأول.', 'Press "🚀 Send to ERP" first.')},
            {'target': 'transfers-detail-dispatch-confirm', 'label': T('تأكيد الإرسال', 'Confirm dispatch'),
             'text': T('يسجّل اسم المندوب ووقت خروج الشحنة.', 'Records the courier name and the time the shipment left.'),
             'when': T('لحظة ما المندوب ياخد الشحنة.', 'The moment the courier takes the shipment.'),
             'open_hint': T('اضغط «🚚 تسجيل الإرسال» الأول.', 'Press "🚚 Record dispatch" first.')},
            {'target': 'transfers-detail-receive-confirm', 'label': T('تأكيد الاستلام وإغلاق الطلب', 'Confirm receipt and close'),
             'text': T('يسجّل الكمية المستلمة فعلاً لكل صنف ويقفل الطلب «مكتمل».', 'Records the quantity actually received per item and closes the request as "Completed".'),
             'when': T('بعد عدّ الشحنة صنف صنف.', 'After counting the shipment item by item.'),
             'warn': T('الإغلاق نهائي. الاستلام في SOFTECH (مستند 25) لسه مطلوب — الزر ده مابيعملوش.', 'Closing is final. The SOFTECH receipt (doc 25) is still needed — this button does not make it.'),
             'open_hint': T('اضغط «🏁 تأكيد الاستلام» الأول.', 'Press "🏁 Confirm receipt" first.')},
            {'target': 'transfers-detail-erp-check', 'label': T('🔍 فحص الآن', '🔍 Check now'),
             'text': T('يدوّر دلوقتي على مستند التحويل في SOFTECH ويقارن أصنافه بالطلب. بيقرأ بس.', 'Looks for the transfer document in SOFTECH now and compares its items to the request. Read only.'),
             'when': T('لو مش عايز تستنى الفحص التلقائي كل 30 دقيقة. بعدها استنى دقيقة قبل فحص تاني.', 'If you do not want to wait for the 30-minute auto check. Then wait a minute before checking again.')},
            {'target': 'transfers-detail-add-item', 'label': T('+ إضافة صنف', '+ Add item'),
             'text': T('يفتح خانة بحث تضيف منها صنف وكمية للطلب.', 'Opens a search box to add an item and quantity to the request.'),
             'when': T('قبل تقديم الطلب أو بعد «طلب تعديل».', 'Before submitting, or after "Request changes".'),
             'open_hint': T('يظهر بس والطلب لسه قابل للتعديل (مسودة أو مطلوب تعديله).', 'Only while the request is editable (draft or sent back for changes).')},
            {'target': 'transfers-detail-remove-item', 'label': T('✕', '✕'),
             'text': T('يشيل الصنف من الطلب على طول من غير تأكيد.', 'Removes the item from the request at once, with no confirmation.'),
             'when': T('لصنف اتضاف بالغلط وانت لسه بتعدّل الطلب.', 'For an item added by mistake while you are still editing.'),
             'open_hint': T('يظهر بس والطلب لسه قابل للتعديل.', 'Only while the request is editable.')},
            {'target': 'transfers-detail-chatter-send', 'label': T('إرسال', 'Send'),
             'text': T('يبعت رسالتك (وصورة أو تسجيل لو أرفقت) في محادثة الطلب للفرعين.', "Sends your message (and photo or voice note if attached) to the request's chat for both branches."),
             'when': T('لأي سؤال أو تنسيق على نفس الطلب بدل التليفون.', 'For any question or coordination on this request instead of a phone call.'),
             'warn': T('الرسالة بتوصل للفرعين على طول؛ الحذف بعدها بيسيب علامة «محذوفة» ظاهرة.', 'The message reaches both branches at once; deleting it later leaves a visible "deleted" mark.')},
            {'target': 'transfers-detail-delete-message', 'label': T('حذف الرسالة', 'Delete message'),
             'text': T('يحذف رسالتك. اضغط مرتين: أول ضغطة الزر يحمرّ ويكتب «حذف؟» لمدة 4 ثواني، والتانية تنفّذ.', 'Deletes your message. Press twice: the first press turns it red ("Delete?") for 4 s; the second does it.'),
             'when': T('لرسالة اتبعتت بالغلط.', 'For a message sent by mistake.'),
             'warn': T('علامة الحذف بتفضل ظاهرة للكل — الحذف مش بيخفي إنك بعت رسالة.', 'The deletion mark stays visible to everyone — it does not hide that you sent a message.'),
             'open_hint': T('يظهر على رسائلك بس، لما تقف عليها.', 'Shows on your own messages only, on hover.')},
            {'target': 'transfers-detail-transit-link', 'label': T('🚛 قيد النقل', '🚛 In transit'),
             'text': T('يفتح الشحنة في شاشة «قيد النقل» عشان تتابع خروجها واستلامها في SOFTECH.', 'Opens the shipment on the "In transit" screen to follow its dispatch and SOFTECH receipt.'),
             'when': T('بعد ما التحويل يطلع في SOFTECH كمستند 125.', 'Once the transfer shows in SOFTECH as document 125.'),
             'open_hint': T('يظهر جنب رقم الطلب لما يبقى ليه مستند قيد النقل.', 'Appears next to the request number once it has an in-transit document.')},
            {'target': 'transfers-mdetail-confirm', 'label': T('تأكيد', 'Confirm'),
             'text': T('ينفّذ الإجراء اللي اخترته (اعتماد، رفض، إرسال، إغلاق…) بالملاحظة لو مطلوبة.', 'Runs the action you picked (approve, reject, send, close…) with the note if needed.'),
             'when': T('بعد ما تراجع اسم الإجراء في أعلى النافذة.', 'After checking the action name at the top of the sheet.'),
             'warn': T('على الموبايل الاعتماد بالكمية المطلوبة كاملة، والإغلاق نهائي — للجزئي استخدم الكمبيوتر.', 'On mobile, approval is for the full requested quantity and closing is final — use the desktop for partial.'),
             'open_hint': T('اضغط زرار إجراء من «الإجراءات» الأول.', 'Press an action button under "Actions" first.')},
            {'target': 'mchatter-send',
             'label': T('إرسال', 'Send'),
             'text': T('يضيف ملاحظتك لمحادثة المهمة باسمك ووقته. Enter بيعمل نفس الحاجة.', 'Adds your note to the task chat with your name and time. Enter does the same.'),
             'warn': T('الملاحظة بيشوفها الفريق ومفيش تعديل أو حذف لها من هنا.', 'The team sees the note and it cannot be edited or deleted from here.'),
             'open_hint': T('افتح أي مهمة واكتب في «اكتب ملاحظة...».', 'Open any task and type in "Write a note...".')},
            {'target': 'print-receipt-print',
             'label': T('طباعة', 'Print'),
             'text': T('يفتح نافذة الطباعة للإيصال المعروض.', 'Opens the print dialog for the receipt shown.'),
             'open_hint': T('جوه نافذة الإيصال.', 'Inside the receipt window.')},
            {'target': 'voice-note-record',
             'label': T('تسجيل ملاحظة صوتية', 'Record voice note'),
             'text': T('يبدأ تسجيل ملاحظة صوتية من الميكروفون — المتصفح هيطلب إذن الميكروفون أول مرة.', 'Starts recording a voice note — the browser asks for microphone permission the first time.')},
            {'target': 'voice-note-stop',
             'label': T('إيقاف', 'Stop'),
             'text': T('يوقف التسجيل ويعرضه عشان تسمعه قبل ما يتحفظ.', 'Stops recording and plays it back before it is saved.'),
             'open_hint': T('يظهر أثناء التسجيل.', 'Appears while recording.')},
            {'target': 'voice-note-discard',
             'label': T('حذف', 'Delete'),
             'text': T('يمسح التسجيل ده عشان تسجّل من جديد.', 'Deletes this recording so you can record again.'),
             'warn': T('التسجيل بيتمسح ومش بيرجع.', 'The recording is gone for good.'),
             'open_hint': T('يظهر بعد ما توقف التسجيل.', 'Appears after you stop recording.')},
            {'target': 'whatsapp-share',
             'label': T('مشاركة عبر واتساب', 'Share via WhatsApp'),
             'text': T('يجهّز رسالة بالتفاصيل ويفتح واتساب — على رقم العميل لو معروف، وإلا تختار المحادثة.', "Builds a message with the details and opens WhatsApp — to the customer's number when known, else you pick the chat."),
             'when': T('الرسالة مش بتتبعت لوحدها: راجعها واضغط إرسال في واتساب.', 'Nothing is sent by itself: review it and press send in WhatsApp.')},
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
        'key': 'transfers.transits',
        'routes': ['/transits'],
        'title': T('التحويلات قيد النقل', 'Transfers in transit'),
        'summary': T(
            'الشحنات التي صدرت فعلاً من SOFTECH بين الفروع (مستند 125) ولم تُستلم بعد. كل شحنة لها لون أولوية حسب عمرها '
            '(طازج ← مراقبة ← متابعة ← طارئ ← حرج)، ومهلة إلغاء، وتنبيه للأصناف قريبة الانتهاء (FEFO). '
            'منها تُصدَّر «ورقة التجميع» للمخزن المصدر و«ورقة الترصيص» للفرع المستلم.',
            'Shipments actually issued in SOFTECH between branches (doc 125) that have not been received yet. Each has a priority colour by age '
            '(fresh → watch → follow-up → urgent → critical), a cancellation deadline, and a warning for near-expiry items (FEFO). '
            'From here you export the "picking sheet" for the supplying store and the "stocking sheet" for the receiving branch.'),
        'audience': T('الفروع (الإرسال والاستلام)، المخزن، المشتريات، المشرفون.', 'Branches (sending and receiving), the warehouse, purchasing, supervisors.'),
        'tabs': [
            {'key': 'items', 'title': T('الأصناف', 'Items'),
             'body': T('أصناف الشحنة المختارة: الكمية، تاريخ الصلاحية، التشغيلات، والتكلفة. الأصناف قريبة الانتهاء تظهر بتحذير FEFO — استلمها وصرّفها أولاً.',
                       'Items of the selected shipment: quantity, expiry date, batches and cost. Near-expiry items carry a FEFO warning — receive and sell them first.')},
            {'key': 'recon', 'title': T('مطابقة 125↔25', 'Reconcile 125↔25'),
             'body': T('يظهر بعد استلام الشحنة في SOFTECH: يقارن الصرف (125) بالاستلام (25) — أصناف ناقصة، فروق كميات، أصناف زائدة، وفرق القيمة. أي تباين يحتاج تحقيقاً.',
                       'Shows once the shipment is received in SOFTECH: compares the issue (125) with the receipt (25) — missing items, quantity differences, extra items and the value gap. Any mismatch needs investigation.')},
            {'key': 'notes', 'title': T('الملاحظات', 'Notes'),
             'body': T('ملاحظات داخلية على الشحنة (تأخير، نقص في الكرتونة، مكالمة مع الفرع).', 'Internal notes on the shipment (delay, missing carton, call with the branch).')},
            {'key': 'timeline', 'title': T('السجل', 'Timeline'),
             'body': T('سجل كل ما حدث على الشحنة: الإصدار، الملاحظات، الاستلام، الإغلاق.', 'Everything that happened: issue, notes, receipt, closing.')},
        ],
        'steps': [
            T('شريط المؤشرات أعلى الصفحة: عدد الشحنات وقيمتها، الحرج/الطارئ، ما تنتهي مهلة إلغائه خلال 24 ساعة، وما استُلم وصدر اليوم.',
              'The KPI strip at the top: number and value of shipments, critical/urgent, those whose cancellation window ends within 24 hours, and today\'s receipts and issues.'),
            T('رتّب وصفِّ بالأولوية والحالة وفرع المصدر والمستلم والعمر. ابدأ بالحرج.', 'Sort and filter by priority, status, source and receiving branch and age. Start with critical.'),
            T('اضغط شحنة لفتح لوحة تفاصيلها (التبويبات أعلاه).', 'Click a shipment to open its detail panel (tabs above).'),
            T('«ورقة التجميع» (Excel): بمسار مخزن المصدر لتجهيز الشحنة. حدد عدة شحنات لورقة تجميع موحدة.',
              '"Picking sheet" (Excel): ordered by the supplying store\'s walk path to prepare the shipment. Select several shipments for one combined sheet.'),
            T('«ورقة الترصيص» (Excel): بترتيب أرفف الفرع المستلم لتسريع وضع الأصناف على الأرفف.',
              '"Stocking sheet" (Excel): in the receiving branch\'s shelf order to put items away faster.'),
            T('«تسجيل الاستلام» عند الاستلام، أو «إغلاق قسري» بسبب مكتوب (10 أحرف على الأقل) للحالات الاستثنائية.',
              '"Record receipt" on arrival, or "Force close" with a written reason (at least 10 characters) for exceptional cases.'),
        ],
        'tips': [_LIST_COUNT_TIP, 
            _COLUMN_DRAG_TIP,
            T('الفرع بيشوف التحويلات اللي بيبعتها أو بيستلمها بس؛ المشرف ومدير الجودة بيشوفوا الكل.', 'A branch sees the transits it sends or receives only; supervisors and the quality manager see all.'),
            T('الشحنة تُربط بطلب التحويل فقط لو رقم المستند والفرع المرسل والفرع المستلم متطابقين (وتاريخ مطابقة SOFTECH في حدود 3 أيام لو موجود). أرقام مستندات SOFTECH تتكرر بين الفروع، فلو فيه أكثر من طلب بنفس الرقم لا يُربط ويظهر «❔ أكثر من طلب بنفس الرقم» في السجل.', 'A shipment links to a transfer request only when the document number, the sending branch and the receiving branch all match (and the SOFTECH match date is within 3 days when known). SOFTECH document numbers repeat across branches, so when several requests share the number nothing is linked and the log shows "❔ several requests with the same number".'),
            T('تنبيهات التأخير بقت ملخص واحد في اليوم لكل فرع مستلم: «N تحويل في انتظار الاستلام — أقدمها من X يوم» — بيوصل لصيدلي/مشرف الفرع ولمنسّق التحويلات في الرئيسي (الإعداد transit_digest_recipients، والافتراضي المديرين). مفيش إشعار لكل تحويل لكل شخص تاني.', 'Delay alerts are now one summary a day per receiving branch: "N transfers awaiting receipt — oldest X days" — sent to the branch pharmacist/supervisor and the HQ transfers coordinator (setting transit_digest_recipients; default: admins). No more one notification per transfer per person.'),
            T('لو الاتصال بـ SOFTECH وقع أثناء المزامنة، التحويل بيفضل زي ما هو (مش بيرجع «قيد النقل») ومفيش تنبيه عنه — بيتراجع في المزامنة الجاية.', 'If the SOFTECH connection drops during the sync, the transfer stays as it was (it is not flipped back to "in transit") and is not alerted — it is re-checked on the next sync.'),
            T('لو تحويل اتسجّل استلامه هنا ومستند الاستلام (25) ما ظهرش في SOFTECH بعد عدد الأيام المحدد في الإعدادات (افتراضي 3)، بيوصل تنبيه يومي للفرع المستلم والإدارة. زر «⏳ بانتظار تأكيد SOFTECH» يعرضهم كلهم.',
              'If a transfer was received here and its receipt document (25) has not appeared in SOFTECH after the number of days set in settings (default 3), a daily alert goes to the receiving branch and admins. The "⏳ Awaiting SOFTECH" button lists them all.'),
            T('«تسجيل الاستلام» هنا ما بيكتبش في SOFTECH: الشحنة بتفضل «مستلم محلياً — في انتظار تأكيد SOFTECH» لحد ما مستند الاستلام (25) يتسجّل هناك، وساعتها المزامنة بتطابق الكميات (ولو فيه فرق تظهر «تباين مع ERP»).',
              '"Record receipt" here does not write to SOFTECH: the shipment stays "received locally — awaiting SOFTECH" until the receipt document (25) is recorded there; the sync then reconciles quantities (a difference shows as "ERP mismatch").'),
            T('الشحنة يجب أن تُستلم في SOFTECH قبل انتهاء مهلة الإلغاء، وإلا تظهر «انتهت مهلة الإلغاء — يجب الاستلام».',
              'The shipment must be received in SOFTECH before its cancellation window ends, otherwise "cancellation window over — must receive" appears.'),
            T('«بطاقة مساءلة الفروع» أسفل الصفحة تعرض أداء كل فرع في الاستلام والمخزون العائم.', 'The "branch accountability card" at the bottom shows each branch\'s receiving performance and floating stock.'),
            T('علّم الشحنات بالمربع، وShift+نقر يعلّم مدى كامل، ومربع العنوان يعلّم كل الظاهر. شريط ورقة التجميع/الترصيص يظهر أسفل الشاشة بعد التعليم، والتصدير ما بيلغيش التحديد عشان تطلّع الورقة التانية لنفس الشحنات. تغيير الفلتر أو الترتيب يلغي التحديد.',
              'Tick shipments with the box, Shift+click ticks a whole range, and the header box ticks everything shown. The picking/stocking sheet bar appears at the bottom once rows are ticked; exporting keeps the ticks so you can export the other sheet for the same shipments. Changing the filter or the sort clears the ticks.'),
        ],
        'related': ['transfers.list', 'transfers.pick_zones'],
        'tour': [
            {'target': 'transfers-transits-kpis', 'label': T('قيد النقل · الحرج · مهلة الإلغاء …', 'In transit · critical · cancel window …'),
             'text': T('ملخص الشحنات اللي صدرت (125) ولسه ما اتستلمتش (25): العدد والقيمة والحرج واللي مهلته قربت تخلص.',
                       'Summary of shipments issued (125) but not received (25): count, value, critical, and windows about to end.'),
             'more': T(
                 '• «قيد النقل» وقيمتها، و«متوسط أيام النقل».\n• «حرج / طارئ»: الشحنات القديمة اللي محتاجة تدخّل.\n• «تنتهي مهلة الإلغاء» خلال 24 ساعة، و«تم الاستلام/الإصدار اليوم».\n• «تباين مع ERP»: شحنات الصرف (125) فيها مختلف عن الاستلام (25).',
                 '• "In transit" and its value, and "Average days in transit".\n• "Critical / urgent": old shipments that need action.\n• "Cancellation window ending" within 24 hours, and "Received/issued today".\n• "ERP mismatch": shipments whose issue (125) differs from the receipt (25).')},
            {'target': 'transfers-transits-filters', 'label': T('الأولوية · الحالة · الفروع · العمر', 'Priority · status · branches · age'),
             'text': T('الأولوية والحالة والفرعين تقبل أكثر من اختيار (مثلاً «حرج» و«طارئ» معاً). «مسح الفلاتر» يرجّع الكل.',
                       'Priority, status and both branches take several choices (e.g. "Critical" and "Urgent" together). "Clear filters" shows all.'),
             'when': T('ابدأ يومك بأولوية «حرج» و«طارئ» لفرعك.', 'Start your day with "Critical" and "Urgent" for your branch.'),
             'more': T(
                 'صفّي بالأولوية (طازج ← مراقبة ← متابعة ← طارئ ← حرج حسب عمر الشحنة)، والحالة، وفرع المصدر، وفرع المستلم، وعدد الأيام.\n• الأولوية والحالة والفرعين: علّم أكثر من اختيار؛ لا شىء معلّم = الكل.\n• العمر اختيار واحد (3+ أو 5+ أيام…).\n• ابدأ دايماً بالحرج والطارئ.',
                 'Filter by priority (fresh → watch → follow-up → urgent → critical, by shipment age), status, supplying branch, receiving branch and days.\n• Priority, status and both branches: tick several; nothing ticked = all.\n• Age is a single choice (3+ or 5+ days…).\n• Always start with critical and urgent.'),
         },
            {'target': 'transfers-transits-grid', 'label': T('جدول الشحنات قيد النقل', 'In-transit shipments table'),
             'text': T('كل سطر شحنة 125. اضغط عنوان العمود للترتيب، واضغط السطر يفتح لوحة تفاصيلها.',
                       'Each row is a doc-125 shipment. Click a column header to sort; click the row to open its panel.'),
             'when': T('كل يوم — دوّر على الشحنات اللي طوّلت ولسه ماتستلمتش في SOFTECH.', 'Every day — look for shipments out for long and still not received in SOFTECH.'),
             'more': T(
                 'كل صف شحنة: رقم المستند، الفرعين، العمر، الأولوية بلون على الجنب، والقيمة — الأقدم فوق.\n• اضغط الصف عشان تفتح لوحة تفاصيلها، أو علّم أكتر من شحنة لورقة تجميع موحدة.\n• تقدر ترتّب بأي عمود بالضغط على عنوانه.',
                 'Each row is a shipment: document number, both branches, age, priority colour on the side, and value — oldest on top.\n• Click a row to open its detail panel, or tick several shipments for one combined picking sheet.\n• Click a column header to sort by it.'),
         },
            {'target': 'transfers-transits-select', 'label': T('☐ تحديد الكل / المعروض', '☐ Select all / shown'),
             'text': T('علّم أكتر من شحنة (حتى 30) لورقة موحدة. لو فيه صفوف لسه ما اتحمّلتش، التحديد للمعروض بس.', 'Tick several shipments (up to 30) for one combined sheet. If more rows are not loaded yet, this ticks the shown ones only.')},
            {'target': 'transfers-transits-bulk-sheets', 'label': T('🚚 ورقة التجميع (n) · 🗄️ ورقة الترصيص (n)', '🚚 Picking sheet (n) · 🗄️ Stocking (n)'),
             'text': T('Excel واحد للشحنات المحددة: التجميع بمسار مخزن المصدر، والترصيص بترتيب أرفف المستلم.',
                       'One Excel for the selected shipments: picking by the source store path, stocking by the receiver shelves.'),
             'warn': T('الحد الأقصى 30 إذن في الورقة؛ فوق كده الزرين بيتعطلوا.', 'At most 30 orders per sheet; above that both buttons are disabled.'),
             'open_hint': T('حدد شحنة واحدة على الأقل من الجدول.', 'Select at least one shipment in the table.')},
            {'target': 'transfers-transits-picking', 'label': T('🚚 ورقة التجميع · 🗄️ ورقة الترصيص', '🚚 Picking sheet · 🗄️ Stocking sheet'),
             'text': T('نفس الأوراق لشحنة واحدة من لوحة تفاصيلها.', 'The same sheets for one shipment, from its detail panel.'),
             'open_hint': T('افتح أي شحنة من الجدول. الزر معطّل لحد ما أصنافها تتزامن.', 'Open any shipment from the table. Disabled until its items sync.')},
            {'target': 'transfers-transits-detail-tabs', 'label': T('الأصناف · المطابقة · الملاحظات · السجل', 'Items · Reconcile · Notes · Log'),
             'text': T('أصناف الشحنة بالصلاحية (تحذير FEFO)، والمطابقة بعد الاستلام، والملاحظات الداخلية، والسجل.',
                       'Shipment items with expiry (FEFO warning), the match after receipt, internal notes and the log.'),
             'open_hint': T('افتح أي شحنة. «مطابقة 125↔25» بتظهر بعد الاستلام أو لو فيه تباين.', 'Open any shipment. "Reconcile 125↔25" shows after receipt or on a mismatch.')},
            {'target': 'transfers-transits-receive', 'label': T('✅ تسجيل الاستلام', '✅ Record receipt'),
             'text': T('يسجّل هنا إن الشحنة وصلت فرعك. المزامنة الجاية بتأكد الاستلام من SOFTECH.',
                       'Records here that the shipment reached your branch. The next sync confirms receipt from SOFTECH.'),
             'warn': T('ده مش استلام SOFTECH — لازم تستلم المستند في SOFTECH قبل ما مهلة الإلغاء تخلص.',
                       'This is not the SOFTECH receipt — receive the document in SOFTECH before the cancel window ends.'),
             'open_hint': T('للفرع المستلم أو الإدارة والمشتريات، وشحنة «قيد النقل».', 'For the receiving branch, admin or purchasing, on an in-transit shipment.')},
            {'target': 'transfers-transits-force-close', 'label': T('🔒 إغلاق قسري', '🔒 Force close'),
             'text': T('يقفل الشحنة هنا بسبب مكتوب (10 أحرف على الأقل) للحالات الاستثنائية.',
                       'Closes the shipment here with a written reason (at least 10 characters) for exceptional cases.'),
             'warn': T('نهائي ومتسجل باسمك، ومابيغيرش أي حاجة في SOFTECH. استخدمه بعد التحقيق بس.',
                       'Final and recorded under your name; it changes nothing in SOFTECH. Use it only after investigating.'),
             'open_hint': T('للإدارة والمشتريات بس، في شحنة «قيد النقل».', 'Admin and purchasing only, on an in-transit shipment.')},
            {'target': 'transfers-transits-sync', 'label': T('🔄 مزامنة SOFTECH', '🔄 Sync SOFTECH'),
             'text': T('يقرا مستندات 125 و25 من SOFTECH دلوقتي بدل ما تستنى المزامنة الدورية. قراءة بس.',
                       'Reads doc 125 and 25 from SOFTECH now instead of waiting for the scheduled sync. Read only.'),
             'open_hint': T('للإدارة والمشتريات بس.', 'Admin and purchasing only.')},
            {'target': 'transfers-transits-pick-zones', 'label': T('📍 مناطق التجميع', '📍 Pick zones'),
             'text': T('يفتح إعداد المناطق والقواعد اللي بتحدد ترتيب الأصناف في الأوراق.', 'Opens the zones and rules that set the item order on the sheets.')},
            {'target': 'transfers-transits-scorecard', 'label': T('🏆 بطاقة المساءلة', '🏆 Accountability card'),
             'text': T('أداء الفروع: الأسرع والأبطأ استلاماً، أعلى مخزون عائم، وأكتر تباينات 125↔25.',
                       'Branch performance: fastest and slowest receivers, highest floating stock, most 125↔25 mismatches.'),
             'more': T(
                 'بيفتح «بطاقة مساءلة الفروع»: أداء كل فرع في استلام التحويلات والمخزون العائم (المصروف ولسه ما اتستلمش).\n• تختار الفترة (30 أو 90 أو 180 يوم أو سنة). للعرض بس.',
                 'Opens the "Branch accountability card": each branch\'s transfer-receiving performance and floating stock (issued but not yet received).\n• Choose the period (30, 90, 180 days or a year). View only.')},
            {'target': 'transfers-transits-tabs', 'label': T('🔀 طلبات التحويل · 🚛 قيد النقل', '🔀 Transfer requests · 🚛 In transit'), 'when': T('لما تحب تنقل بين الطلبات والنقل.', 'When you want to switch between requests and transits.'),  # from the GitHub-side tour
             'text': T('تبويبات موديول التحويلات.',
                       'The transfers module tabs.'),
             'more': T(
                 'الشريط ده بينقلك بين نصّين التحويل:\n• «🔀 طلبات التحويل»: الطلب والموافقة جوه النظام.\n• «🚛 قيد النقل»: الشحنات اللي اتصدرت فعلاً من SOFTECH (مستند 125) ولسه ما اتستلمتش.',
                 'This bar switches between the two halves of a transfer:\n• "🔀 Transfer requests": the request and approval inside the system.\n• "🚛 In transit": shipments actually issued in SOFTECH (doc 125) and not received yet.')},
            {'target': 'transfers-transits-awaiting-erp', 'label': T('⏳ بانتظار تأكيد SOFTECH', '⏳ Awaiting SOFTECH confirmation'), 'when': T('لما تحب تتابع استلامات لسه ما ظهرتش في SOFTECH.', 'When you want to follow receipts not yet showing in SOFTECH.'),  # from the GitHub-side tour
             'text': T('«⏳ بانتظار تأكيد SOFTECH»: اللي اتسجّل استلامها هنا ولسه مستند الاستلام (25) ما ظهرش في SOFTECH.',
                       '"⏳ Awaiting SOFTECH": shipments received here whose receipt document (25) is not in SOFTECH yet.'),
             'more': T(
                 'بيعرض الشحنات اللي اتسجّل استلامها هنا ولسه مستند الاستلام (25) ما ظهرش في SOFTECH.\n• دي اللي لازم الفرع المستلم يسجّل استلامها في SOFTECH.\n• لو فضلت كده أكتر من عدد الأيام في الإعدادات (افتراضي 3) بيوصل تنبيه يومي. اضغطه تاني عشان ترجع للعرض العادي.',
                 'Shows shipments received here whose receipt document (25) has not appeared in SOFTECH yet.\n• These are the ones the receiving branch must still receive in SOFTECH.\n• If they stay like that longer than the days set in settings (default 3), a daily alert is sent. Press it again to return to the normal view.')},
        ],
        'hints': [
            {'target': 'saved-views', 'label': T('⭐ العروض المحفوظة', '⭐ Saved views'),
             'text': T('احفظ الفلاتر الحالية باسم، واختر عرضاً لتطبيقه بضغطة. ★ = يفتح به الشاشة كل مرة. «مشاركة» تُظهره لزملاء دورك.',
                       'Save the current filters under a name, and pick a view to apply it in one click. ★ = the screen opens with it. "Share" shows it to colleagues with your role.'),
             'when': T('العرض يحفظ الفلاتر فقط — صلاحياتك وفروعك كما هي.', 'A view keeps filters only — your rights and branches stay the same.')},
            {'target': 'transfers-transits-bulk-stocking', 'label': T('🗄️ ورقة الترصيص', '🗄️ Stocking sheet'),
             'text': T('يصدّر ملف Excel واحد للأذونات المحددة بترتيب أرفف الفرع المستلم، عشان الترصيص يمشي بالمسار.', "Exports one Excel file for the ticked transfers in the receiving branch's shelf order, so stocking follows the route."),
             'when': T('لما الشحنة توصل الفرع وتحب ترصّها بالترتيب.', 'When the shipment reaches the branch and you want to shelve it in order.'),
             'open_hint': T('حدد إذن أو أكتر في الجدول.', 'Tick one or more transfers in the table.')},
            {'target': 'transfers-transit-notes', 'label': T('إرسال', 'Send'),
             'text': T('يضيف ملاحظة داخلية على الإذن، بتظهر بالاسم والوقت لكل اللي بيتابعوه.', 'Adds an internal note on the transfer, shown with name and time to everyone following it.'),
             'when': T('لتسجيل سبب تأخير أو فرق أو تنسيق مع المخزن.', 'To record a delay reason, a difference or coordination with the store.'),
             'open_hint': T('افتح إذن، ثم تبويب الملاحظات.', 'Open a transfer, then the notes tab.')},
        ],
        'updated': '2026-12-19',
        'change_note': T('القائمة بتقول دلوقتي كام صف موجود فعلاً («المعروض س من ص») وفيها «تحميل المزيد» بدل ما تخفي الصفوف بعد أول دفعة.', 'The list now says how many rows really exist ("Shown n of N") and has "Load more" instead of silently hiding rows after the first batch.'),
    },
    {
        'key': 'transfers.pick_zones',
        'routes': ['/pick-zones'],
        'title': T('مناطق التجميع والترصيص', 'Picking & stocking zones'),
        'summary': T(
            'إعداد كيف تُرتَّب الأصناف في «ورقة التجميع» (مسار السير في المخزن المورد) و«ورقة الترصيص» (ترتيب أرفف الفرع المستلم، ويُستخدم أيضاً في أوراق الجرد). '
            'كل صنف يُصنَّف في منطقة بهذا الترتيب: تخصيص يدوي للصنف ← ثلاجة ← حد الغوالي ← القواعد بالترتيب (أول تطابق يفوز) ← غير مصنف.',
            'Configure how items are ordered on the "picking sheet" (the walk path in the supplying store) and the "stocking sheet" (the receiving branch\'s shelf order, also used on stock-count sheets). '
            'Each item gets a zone in this order: manual item assignment → fridge → high-value threshold → rules in order (first match wins) → uncategorized.'),
        'audience': T('يراها من له صلاحية التحويلات؛ التعديل للمدير والمشتريات.', 'Anyone with transfers access can view; admin and purchasing edit.'),
        'tabs': [
            {'key': 'zones', 'title': T('المناطق', 'Zones'),
             'body': T('المناطق (مثل: ممر 2، رف B) بترتيب المسار — الأصغر يُجمَّع أولاً. لكل منطقة موقع وتفعيل وأدوار خاصة: «غوالي» (الأصناف فوق حد السعر)، «ثلاجة»، «غير مصنف».',
                       'Zones (e.g. aisle 2, shelf B) in path order — the lowest is picked first. Each has a location, an on/off switch and special roles: "high-value" (items above the price threshold), "fridge", "uncategorized".')},
            {'key': 'rules', 'title': T('القواعد', 'Rules'),
             'body': T('قواعد تضع الصنف في منطقة: بكلمات في اسم الصنف أو بأعمدة الكتالوج (شكل الصنف، نوع الدواء، العائلة، الشركة، المنشأ، الوحدة). '
                       'الترتيب مهم (أول قاعدة تتطابق تفوز) — استخدم الأسهم لإعادة الترتيب، و«اختبار التصنيف الحي» لتجربة اسم صنف.',
                       'Rules that put an item in a zone: by words in the item name or by catalog columns (form, drug type, family, company, origin, unit). '
                       'Order matters (the first matching rule wins) — use the arrows to reorder, and the "live classification test" to try an item name.')},
            {'key': 'uncategorized', 'title': T('❓ غير مصنف', '❓ Uncategorized'),
             'body': T('أصناف الكتالوج التي لم تطابق أي قاعدة — خصّص لها منطقة أو أضف قاعدة تغطيها.', 'Catalog items that matched no rule — assign them a zone or add a rule that covers them.')},
            {'key': 'overrides', 'title': T('التخصيصات', 'Item assignments'),
             'body': T('تخصيص صنف معيّن لمنطقة يدوياً (يتغلب على كل القواعد) مع وسوم وموقع.', 'Manually assign a specific item to a zone (beats all rules), with tags and a location.')},
        ],
        'steps': [
            T('اختر الغرض: «تجميع» (مخزن المصدر) أو «ترصيص» (أرفف الفرع).', 'Choose the purpose: "Picking" (supplying store) or "Stocking" (branch shelves).'),
            T('اختر الموقع: الإعداد الافتراضي أو مخزن/فرع بعينه. «نسخ الإعداد الافتراضي» يبدأ إعداد فرع من الافتراضي.',
              'Choose the location: the default setup or a specific store/branch. "Copy default setup" starts a branch setup from the default.'),
            T('حدد «حد سعر الغوالي» (ج.م): الأصناف بسعر أعلى أو يساويه تذهب لمنطقة الغوالي.', 'Set the "high-value price threshold" (EGP): items priced at or above it go to the high-value zone.'),
        ],
        'related': ['transfers.transits', 'stockcount.sessions'],
        'tour': [
            {'target': 'transfers-pick-zones-purpose', 'label': T('🚚 تجميع · 🗄️ ترصيص', '🚚 Picking · 🗄️ Stocking'),
             'text': T('التجميع = مسار السير في مخزن المصدر. الترصيص = ترتيب أرفف الفرع المستلم (وأوراق الجرد).',
                       'Picking = the walk path in the source store. Stocking = the receiving branch shelf order (and count sheets).'),
             'more': T(
                 '• «🚚 تجميع — مخزن المصدر»: ترتيب الأصناف في ورقة التجميع حسب مسار السير في المخزن اللي بيصرف.\n• «🗄️ ترصيص — أرفف الفرع»: ترتيب ورقة الترصيص للفرع المستلم، وبيُستخدم كمان في أوراق الجرد.\nكل غرض ليه مناطق وقواعد لوحده.',
                 '• "🚚 Picking — source store": item order on the picking sheet by the walking path of the issuing store.\n• "🗄️ Stocking — branch shelves": order of the receiving branch\'s stocking sheet, also used on stock-count sheets.\nEach purpose has its own zones and rules.')},
            {'target': 'transfers-pick-zones-location', 'label': T('الموقع:', 'Location:'),
             'text': T('الإعداد الافتراضي العام أو فرع بعينه. الفرع اللي مالوش إعداد بيتبع الافتراضي.',
                       'The general default setup or one branch. A branch without its own setup follows the default.'),
             'more': T(
                 'كل مخزن أو فرع ممكن يبقى له إعداده الخاص؛ اللي ملوش إعداد بيمشي على «الإعداد الافتراضي».\n• لو اخترت موقع ملوش إعداد، بيظهر زر «📋 نسخ الإعداد المطبق حالياً كنقطة بداية» تبدأ منه وتعدّل.',
                 'Each store or branch can have its own setup; one without a setup follows the "Default setup".\n• If you pick a location without a setup, a "📋 Copy the setup currently applied as a starting point" button appears so you can start from it and edit.')},
            {'target': 'transfers-pick-zones-copy', 'label': T('📋 نسخ الإعداد المطبق حالياً كنقطة بداية', '📋 Copy the current setup as a start'),
             'text': T('ينسخ المناطق والقواعد المطبقة دلوقتي للموقع ده عشان تعدّل عليها.', 'Copies the zones and rules in use now to this location so you can adjust them.'),
             'open_hint': T('يظهر للإدارة والمشتريات لما الموقع المختار مالوش إعداد.', 'Shown to admin and purchasing when the chosen location has no setup.')},
            {'target': 'transfers-pick-zones-tabs', 'label': T('المناطق · القواعد · غير مصنف · تخصيصات', 'Zones · Rules · Uncategorized · Items'),
             'text': T('التصنيف بيمشي كده: تخصيص يدوي ← ثلاجة ← حد الغوالي ← القواعد بالترتيب ← غير مصنف.',
                       'Classification order: manual assignment → fridge → high-value threshold → rules in order → uncategorized.'),
             'more': T(
                 '• «المناطق»: الممرات والرفوف بترتيب المسار.\n• «القواعد»: بتحط الصنف في منطقة بكلمات في الاسم أو أعمدة الكتالوج — أول قاعدة تطابق تكسب.\n• «غير مصنف»: أصناف ما طابقتش أي قاعدة.\n• «تخصيصات الأصناف»: صنف معيّن في منطقة يدوي، وبيتغلب على كل القواعد.',
                 '• "Zones": aisles and shelves in path order.\n• "Rules": put an item in a zone by words in its name or catalog columns — the first matching rule wins.\n• "Uncategorized": items that matched no rule.\n• "Item assignments": a specific item placed in a zone by hand, beating all rules.')},
            {'target': 'transfers-pick-zones-settings', 'label': T('⚙️ إعدادات التصنيف', '⚙️ Classification settings'),
             'text': T('حد سعر الغوالي (عام لكل المخازن)، واختيار منطقة الغوالي والثلاجة وغير المصنف.',
                       'The high-value price threshold (global), and which zone is high-value, fridge and uncategorized.'),
             'warn': T('الحد عام لكل المخازن — تغييره بيغيّر تصنيف أصناف كتير في كل الأوراق.',
                       'The threshold is global — changing it reclassifies many items on every sheet.'),
             'open_hint': T('في تبويب «📍 المناطق». التعديل للإدارة والمشتريات.', 'On the "📍 Zones" tab. Admin and purchasing edit.'),
             'more': T(
                 '• «حد سعر الغوالي (ج.م)»: عام لكل المخازن؛ الصنف بسعر أعلى أو يساويه بيروح منطقة الغوالي.\n• الأدوار الخاصة: أنهي منطقة هي «غوالي» وأنهي «ثلاجة» وأنهي «غير مصنف».\n• ترتيب التصنيف: تخصيص يدوي ← ثلاجة ← حد الغوالي ← القواعد ← غير مصنف. التعديل للإدارة والمشتريات.',
                 '• "High-value price threshold (EGP)": global for all stores; items priced at or above it go to the high-value zone.\n• Special roles: which zone is "high-value", which is "fridge" and which is "uncategorized".\n• Classification order: manual assignment → fridge → high-value threshold → rules → uncategorized. Editing is for admin and purchasing.')},
            {'target': 'transfers-pick-zones-zone-row', 'label': T('ترتيب المسار · اسم المنطقة · الموقع', 'Path order · zone name · location'),
             'text': T('كل منطقة: رقم المسار (الأصغر يتجمع الأول)، الاسم، مكانها، وتفعيلها. «حفظ» بيظهر لما تعدّل.',
                       'Each zone: path number (lowest picked first), name, place and on/off. "Save" appears when you edit.'),
             'open_hint': T('في تبويب «📍 المناطق».', 'On the "📍 Zones" tab.')},
            {'target': 'transfers-pick-zones-delete-zone', 'label': T('🗑️', '🗑️'),
             'text': T('يحذف المنطقة بعد تأكيد.', 'Deletes the zone after a confirmation.'),
             'warn': T('بيحذف معاها قواعدها وتخصيصات أصنافها. لو مش متأكد شيل علامة «مفعّلة» بدل الحذف.',
                       'It also deletes its rules and item assignments. If unsure, untick "Active" instead of deleting.'),
             'open_hint': T('في تبويب «📍 المناطق» للإدارة والمشتريات.', 'On the "📍 Zones" tab, for admin and purchasing.')},
            {'target': 'transfers-pick-zones-tester', 'label': T('🧪 اختبار التصنيف الحي', '🧪 Live classification test'),
             'text': T('اكتب اسم صنف (والسعر أو ثلاجة لو حابب) واضغط «اختبر» تشوف هيروح أنهي منطقة وليه.',
                       'Type an item name (and price or fridge if you like) and press "Test" to see its zone and why.'),
             'open_hint': T('في تبويب «📐 القواعد».', 'On the "📐 Rules" tab.')},
            {'target': 'transfers-pick-zones-add-rule', 'label': T('+ إضافة', '+ Add'),
             'text': T('قاعدة جديدة: المنطقة، نوع المطابقة (كلمات الاسم أو عمود في الكتالوج)، والكلمات أو القيم.',
                       'A new rule: the zone, the match type (name words or a catalog column), and the words or values.'),
             'when': T('أول قاعدة تتطابق هي اللي بتكسب — رتّب بالأسهم.', 'The first matching rule wins — reorder with the arrows.'),
             'open_hint': T('في تبويب «📐 القواعد» للإدارة والمشتريات.', 'On the "📐 Rules" tab, for admin and purchasing.')},
            {'target': 'transfers-pick-zones-assign', 'label': T('➕ تخصيص صنف لمنطقة', '➕ Assign an item to a zone'),
             'text': T('اختار صنف ومنطقة (ووسم/رف لو حابب) — التخصيص اليدوي بيغلب كل القواعد.',
                       'Pick an item and a zone (and a tag/shelf if you like) — a manual assignment beats every rule.'),
             'open_hint': T('في تبويب «🏷️ تخصيصات الأصناف» للإدارة والمشتريات.', 'On the "🏷️ Item assignments" tab, for admin and purchasing.')},
            {'target': 'transfers-pick-zones-zones', 'label': T('جدول المناطق', 'Zones table'), 'when': T('لما تحب تضبط ترتيب مسار التجميع.', 'When you want to set the picking route order.'),  # from the GitHub-side tour
             'text': T('جدول المناطق بترتيب المسار: الأصغر يُجمَّع الأول، مع الموقع/الرف والأدوار والتفعيل.',
                       'The zones table in path order: the lowest is picked first, with location/shelf, roles and on/off.'),
             'more': T(
                 'كل صف منطقة: ترتيب المسار، الاسم، الموقع/الرف، الأدوار الخاصة، عدد القواعد والتخصيصات، والتفعيل.\n• الرقم الأصغر بيتجمّع الأول — رتّبهم زي ما الموظف بيمشي فعلاً في المخزن.',
                 'Each zone row: path order, name, location/shelf, special roles, number of rules and assignments, and on/off.\n• The lowest number is picked first — order them the way staff actually walk the store.')},
        ],
        'hints': [
            {'target': 'transfers-pick-zones-threshold-save', 'label': T('حفظ', 'Save'),
             'text': T('يحفظ حد سعر الغوالي الجديد. أي صنف سعره فوق الحد بيروح لمنطقة الغوالي.', 'Saves the new expensive-item price threshold. Any item priced above it goes to the expensive zone.'),
             'when': T('بعد ما تغيّر الرقم في خانة «حد سعر الغوالي».', 'After changing the number in "Expensive price threshold".'),
             'warn': T('الحد عام لكل المخازن والفروع — بيغيّر تصنيف أصناف كتير في كل أوراق التجميع.', 'The threshold applies to every store and branch — it reclassifies many items on every picking sheet.'),
             'open_hint': T('للمشتريات والمدير: يظهر بعد ما تغيّر الرقم.', 'Purchasing and admins: appears after you change the number.')},
            {'target': 'transfers-pick-zones-zone-save', 'label': T('حفظ', 'Save'),
             'text': T('يحفظ تعديل ترتيب المسار أو اسم المنطقة أو موقعها.', "Saves the change to the zone's path order, name or location."),
             'when': T('بعد تعديل أي خانة في صف المنطقة.', 'After editing any field in the zone row.'),
             'open_hint': T('يظهر في صف المنطقة لما تعدّل فيه.', 'Appears in the zone row once you edit it.')},
            {'target': 'transfers-pick-zones-add-zone', 'label': T('+ إضافة', '+ Add'),
             'text': T('يضيف منطقة جديدة بالترتيب والاسم والموقع المكتوبين في آخر صف.', 'Adds a new zone with the order, name and location typed in the last row.'),
             'when': T('لما يبقى فيه ممر أو رف جديد عايز ورقة التجميع تمشي عليه.', 'When there is a new aisle or shelf you want the picking sheet to follow.'),
             'open_hint': T('للمشتريات والمدير، آخر صف في جدول المناطق.', 'Purchasing and admins, the last row of the zones table.')},
            {'target': 'transfers-pick-zones-rule-move', 'label': T('▲ ▼', '▲ ▼'),
             'text': T('يحرّك القاعدة لفوق أو لتحت. القواعد بتتجرّب بالترتيب وأول قاعدة تنطبق هي اللي بتكسب.', 'Moves the rule up or down. Rules are tried in order and the first match wins.'),
             'when': T('لو صنف بيروح لمنطقة غلط لأن قاعدة عامة سابقة قاعدة أدق.', 'If an item lands in the wrong zone because a broad rule sits above a narrower one.'),
             'open_hint': T('للمشتريات والمدير، تبويب «القواعد».', 'Purchasing and admins, the "Rules" tab.')},
            {'target': 'transfers-pick-zones-rule-save', 'label': T('حفظ', 'Save'),
             'text': T('يحفظ الكلمات أو القيم والملاحظة الجديدة للقاعدة.', 'Saves the rule\'s new words or values and note.'),
             'when': T('بعد تعديل كلمات القاعدة. جرّب صنف في «🧪 اختبار التصنيف الحي» بعدها.', 'After editing the rule words. Try an item in "🧪 Live classification test" afterwards.'),
             'open_hint': T('يظهر لما تعدّل في القاعدة.', 'Appears once you edit the rule.')},
            {'target': 'transfers-pick-zones-delete-rule', 'label': T('🗑️', '🗑️'),
             'text': T('يحذف القاعدة بعد تأكيد. أصنافها بتروح للقاعدة اللي بعدها أو «غير مصنف».', 'Deletes the rule after a confirmation. Its items fall to the next rule or "Uncategorized".'),
             'when': T('لقاعدة مبقتش لازمة أو بتصنّف غلط.', 'For a rule no longer needed or that classifies wrongly.'),
             'warn': T('الحذف نهائي — مفيش رجوع، ولازم تكتبها تاني لو احتجتها.', 'Deletion is final — no undo; you would have to retype it.')},
            {'target': 'transfers-pick-zones-uncat-assign', 'label': T('تخصيص', 'Assign'),
             'text': T('يخصص الصنف غير المصنف للمنطقة المختارة (ووسم/رف لو كتبته) للموقع والغرض الحاليين.', 'Assigns the uncategorized item to the chosen zone (and tag/shelf if typed) for the current location and purpose.'),
             'when': T('بعد اختيار المنطقة في نفس الصف. الصنف بيختفي من القائمة.', 'After picking the zone in the same row. The item leaves the list.'),
             'open_hint': T('للمشتريات والمدير، تبويب «غير مصنف».', 'Purchasing and admins, the "Uncategorized" tab.')},
            {'target': 'transfers-pick-zones-uncat-rescan', 'label': T('🔄 إعادة الفحص', '🔄 Re-scan'),
             'text': T('يعيد فحص الكتالوج ويجيب الأصناف اللي مفيش قاعدة ولا تخصيص بيصنّفها.', 'Re-scans the catalog for items no rule or assignment classifies.'),
             'when': T('بعد ما تضيف أو تعدّل قواعد، عشان تشوف اللي فاضل.', 'After adding or editing rules, to see what is left.')},
            {'target': 'transfers-pick-zones-override-tag-save', 'label': T('✓', '✓'),
             'text': T('يحفظ الوسم أو الرف الجديد للصنف المخصص.', 'Saves the new tag or shelf for the assigned item.'),
             'when': T('بعد تعديل خانة «وسم/رف». تغيير المنطقة نفسه بيتحفظ لوحده.', 'After editing "Tag/shelf". A zone change saves by itself.'),
             'open_hint': T('يظهر لما تعدّل الوسم في تبويب «تخصيصات».', 'Appears when you edit the tag on the assignments tab.')},
            {'target': 'transfers-pick-zones-delete-override', 'label': T('🗑️', '🗑️'),
             'text': T('يلغي التخصيص اليدوي للصنف بعد تأكيد، فيرجع يتصنّف بالقواعد العامة.', "Removes the item's manual assignment after a confirmation; it goes back to the general rules."),
             'when': T('لما الصنف اتنقل مكانه والقواعد بقت بتصنّفه صح.', 'When the item moved and the rules classify it correctly now.'),
             'warn': T('الصنف ممكن يروح لمنطقة تانية في ورقة التجميع الجاية — جرّبه في الاختبار الأول.', 'The item may land in another zone on the next picking sheet — test it first.')},
        ],
        'tips': [_COLUMN_DRAG_TIP, T('تخصيص صنف: ابحث بالاسم أو الكود أو الباركود (* أو % لأي حروف)، أو Ctrl+F1 للبحث المتقدم.', 'Assign an item: search by name, code or barcode (* or % for any characters), or Ctrl+F1 for advanced search.')],
        'updated': '2026-12-17',
        'change_note': T('الأعمدة بقت تتحرك: اسحب عنوان العمود لمكان تاني (أو Alt+←/→) والترتيب بيتحفظ ليك؛ «استعادة الترتيب» يرجّعه للأصل.', 'Columns can now be moved: drag a header to a new place (or Alt+←/→); the order is saved for you, and «استعادة الترتيب» restores it.'),
    },
    {
        'key': 'transfers.mobile_list',
        'routes': ['/m/transfers'],
        'title': T('طلبات التحويل (موبايل)', 'Transfer requests (mobile)'),
        'summary': T('طلبات التحويل التي فرعك طالب فيها أو مصدر لها، على الموبايل، مع شرائح الحالة.',
                     'Transfer requests where your branch is requesting or supplying, on the phone, with status chips.'),
        'audience': T('العاملون في الفرع.', 'Branch staff.'),
        'steps': [
            T('اضغط طلباً لعرضه والقيام بالإجراء المتاح لك (تقديم، اعتماد، رفض، استلام…).', 'Tap a request to view it and take the action available to you (submit, approve, reject, receive…).'),
            T('زر «+» لطلب تحويل جديد.', 'The "+" button creates a new transfer request.'),
            T('الاعتماد والتجهيز (حالة «تم التجهيز») من شاشة الكمبيوتر فقط — على الموبايل تظهر ملاحظة بدل الزر.',
              'Approving and packing (the "Packed" status) are done on the desktop screen only — the phone shows a note instead of a button.'),
        ],
        'related': ['transfers.new', 'transfers.detail'],
        'tour': [
            {'target': 'transfers-mobile-list-filters', 'label': T('بانتظار الموافقة · الكل · مسودة …', 'Waiting · All · Draft …'),
             'text': T('بيفتح على «بانتظار الموافقة». اختار مرحلة تانية أو «الكل».', 'Opens on "Waiting for approval". Pick another stage or "All".'),
             'more': T(
                 'شرائح الحالة: «بانتظار الموافقة» (الافتراضي)، الكل، مسودة، معتمد، يحتاج تعديل، أُرسل للـ ERP، مكتمل، مرفوض.\n• لو فرعك مصدر، «بانتظار الموافقة» هي اللي مستنياك.',
                 'Status chips: "Waiting for approval" (the default), all, draft, approved, needs revision, sent to ERP, completed, rejected.\n• If your branch supplies, "Waiting for approval" is what is waiting on you.'),
         },
            {'target': 'transfers-mobile-list-list', 'label': T('قائمة التحويلات', 'Transfers list'),
             'text': T('الطلبات اللي فرعك طالب فيها أو مصدر ليها. «تحميل المزيد» تحت بيجيب الباقي.',
                       'Requests where your branch is requesting or supplying. "Load more" at the bottom fetches the rest.'),
             'when': T('لما تتابع طلبات فرعك، سواء طالب أو مصدر.', "When following your branch's requests, as requester or supplier."),
             'open_hint': T('بتظهر لما يكون فيه طلبات في الفلتر المختار.', 'Shows when the chosen filter has requests.'),
             'more': T(
                 'قائمة طلبات التحويل اللي بتطابق الفلتر، والأحدث فوق.\n• «تحميل المزيد» في الآخر لو فيه طلبات أكتر.',
                 'The transfer requests matching the filter, newest on top.\n• "Load more" at the end when there are more requests.'),
         },
            {'target': 'transfers-mobile-list-card', 'label': T('كارت الطلب', 'Request card'),
             'text': T('رقم الطلب، ومن أنهي فرع لأنهي فرع، وعدد الأصناف. اضغط الكارت يفتح الطلب.',
                       'Request number, from which branch to which, and item count. Tap the card to open it.'),
             'when': T('لما تحتاج تراجع الأصناف أو تتابع الطلب بنفسك.', 'When you need to review the items or follow the request yourself.'),
             'open_hint': T('بتظهر لما يكون فيه طلبات في الفلتر المختار.', 'Shows when the chosen filter has requests.'),
             'more': T(
                 'الكارت فيه رقم الطلب، ومن أنهي فرع لأنهي فرع، والحالة.\n• اضغطه يفتح التفاصيل والإجراءات المتاحة لك.',
                 'The card shows the request number, from which branch to which, and the status.\n• Tap it to open the details and the actions available to you.'),
         },
            {'target': 'transfers-mobile-list-status', 'label': T('حالة الطلب', 'Request status'),
             'text': T('حالة الطلب دلوقتي — بتقولك الدور على مين.', 'The request status now — it tells you whose turn it is.'),
             'when': T('قبل ما تكلّم الفرع التاني — الحالة بتقولك الطلب مستني مين.', 'Before calling the other branch — the status tells you who the request waits on.'),
             'open_hint': T('على كل كارت طلب.', 'On every request card.'),
             'more': T(
                 'حالة الطلب الحالية بلونها: مسودة، بانتظار الموافقة، معتمد، يحتاج تعديل، أُرسل للـ ERP، مكتمل، مرفوض أو ملغي.\n• الحالة بتحدد الأزرار اللي هتلاقيها جوه.',
                 "The request's current status with its colour: draft, waiting for approval, approved, needs revision, sent to ERP, completed, rejected or cancelled.\n• The status decides which buttons you find inside."),
         },
            {'target': 'transfers-mobile-list-new', 'label': T('+', '+'),
             'text': T('يفتح طلب تحويل جديد من الموبايل.', 'Opens a new transfer request on the phone.'),
             'more': T(
                 'بيفتح «طلب تحويل جديد» على الموبايل: الفرعين، الأصناف بالكميات، والملاحظات.\n• في الآخر تختار «حفظ كمسودة» أو «✅ حفظ وتقديم».',
                 'Opens "New transfer request" on the phone: both branches, items with quantities, and notes.\n• At the end choose "Save as draft" or "✅ Save & submit".')},
        ],
        'updated': '2026-11-29',
        'change_note': T('حالة «تم التجهيز» والاعتماد من الكمبيوتر فقط', 'The "Packed" status; approving is desktop-only'),
    },
    {
        'key': 'transfers.routes',
        'routes': ['/transfers/routes'],
        'title': T('مسارات التحويل بين الفروع', 'Transfer routes'),
        'summary': T('جدول يحدد لكل زوج فروع (من ← إلى) هل التحويل «مباشر» من الفرع المصدر للفرع الطالب أم «عبر المركز الرئيسي». المسار غير المحدد يُعامل «عبر المركز الرئيسي» ويظهر «لم يُحدَّد المسار».',
                     'A table that sets, for each branch pair (from → to), whether the transfer goes "direct" from the supplying to the requesting branch or "via HQ". An unset pair behaves as "via HQ" and shows "Route not set".'),
        'audience': T('الإدارة والمشتريات (التعديل)، والباقي يطّلع.', 'Admin and purchasing (editing); everyone else reads.'),
        'steps': [
            T('رتّب الجدول بأي عمود، أو تنقّل بين الصفوف بالأسهم ↑↓.', 'Sort the table by any column, or move between rows with ↑↓.'),
            T('غيّر المسار في القائمة المنسدلة لأي صف — يظهر «غير محفوظ» حتى تحفظ.', 'Change the route in any row dropdown — it shows "Unsaved" until you save.'),
            T('اضغط «حفظ المسارات» — يُحفظ المتغيّر فقط. لو دورك لا يسمح تختفي القوائم وزر الحفظ ويبقى الجدول للقراءة.', 'Press "Save routes" — only the changed pairs are saved. If your role may not edit, the dropdowns and the save button are hidden and the table is read-only.'),
        ],
        'tips': [
            T('الخادم هو من يحدد من يعدّل — لو دورك لا يسمح تشوف الجدول للقراءة بدون قوائم أو زر حفظ.', 'The server decides who may edit — if your role may not, you see the table read-only, without dropdowns or a save button.'),
            T('كل تغيير مسار يُسجَّل في سجل التدقيق باسمك.', 'Every route change is written to the audit log under your name.'),
        ],
        'related': ['transfers.list', 'transfers.detail'],
        'tour': [
            {'target': 'transfers-routes-grid', 'label': T('جدول المسارات', 'Routes table'),
             'text': T('كل صف زوج فروع: من ← إلى، والمسار الحالي، وهل هو محدد.', 'Each row is a branch pair: from → to, the current route and whether it is set.'),
             'when': T('لما تحب تعرف أي أزواج لسه «لم يُحدَّد المسار».', 'When you want to see which pairs are still "Route not set".'),
             'more': T('«مباشر»: تحويل واحد من المصدر للطالب.\n• «عبر المركز الرئيسي»: تحويل للمخزن الرئيسي ثم من المخزن للفرع الطالب.\n• غير المحدد يُعامل عبر المركز الرئيسي.',
                       '"Direct": one transfer from the supplier to the requester.\n• "Via HQ": a transfer to HQ, then from HQ to the requesting branch.\n• An unset pair behaves as via HQ.')},
            {'target': 'transfers-routes-mode', 'label': T('المسار', 'Route'),
             'text': T('اختر «مباشر» أو «عبر المركز الرئيسي» لهذا الزوج.', 'Pick "Direct" or "Via HQ" for this pair.'),
             'open_hint': T('في أي صف من الجدول.', 'In any table row.')},
            {'target': 'transfers-routes-save', 'label': T('حفظ المسارات', 'Save routes'),
             'text': T('يحفظ الأزواج اللي غيّرتها فقط.', 'Saves only the pairs you changed.'),
             'warn': T('يغيّر مسار التحويلات الجديدة بين الفرعين من لحظة الحفظ. للإدارة والمشتريات فقط.', 'Changes the route of new transfers between the two branches from the moment it saves. Admin and purchasing only.'),
             'open_hint': T('يتفعل بعد تغيير مسار واحد على الأقل.', 'Enabled after changing at least one route.')},
        ],
        'updated': '2026-11-29',
        'change_note': T('شاشة جديدة: مسارات التحويل بين الفروع', 'New screen: transfer routes between branches'),
    },
]
