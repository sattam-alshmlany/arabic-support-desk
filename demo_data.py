"""Made-up tickets, so a visitor does not see an empty system."""
from datetime import timedelta

from database import SOLVED, add_reply, add_ticket, now, update_ticket
from replies import REPLIES
from triage import choose_category, choose_priority

# customer, message, days ago, hours until solved (None: replied only, 0: untouched)
TICKETS = [
    ("نورة", "الموقع يقول كلمة السر غلط وأنا متأكد منها", 13, 3),
    ("فهد", "متى ينزل راتب الشهر هذا", 12, 5),
    ("ريم", "وين ألقى نسخة من عقدي", 12, 8),
    ("ماجد", "أوقات الدوام عندكم كم", 11, 2),
    ("سارة", "لي أسبوع أنتظر الرد ومحد خدمني", 10, 20),
    ("عبدالله", "رمز الدخول ما وصلني على الجوال", 9, 4),
    ("هند", "انخصم من راتبي مبلغ وما أعرف السبب", 8, 26),
    ("تركي", "أبغى ألغي العقد مع الشركة", 7, 12),
    ("لمى", "كيف أتواصل معكم بالهاتف", 6, 1),
    ("يوسف", "حسابي مقفل ولازم أدخل اليوم ضروري", 5, 2),
    ("أمل", "الموظف تعامل معي بأسلوب سيئ", 4, 30),
    ("بندر", "راتبي ناقص عن العقد", 3, 9),
    ("جود", "ما أقدر أسجل دخول من الجوال الجديد", 2, None),
    ("سلمان", "عقدي انتهى وأبي أجدده", 2, None),
    ("منى", "تأخر الراتب عن موعده", 1, None),
    ("خالد", "أحد دخل حسابي وأشك إنه اختراق", 1, 0),
    ("وليد", "أبي أرفع شكوى على تأخير المعاملة", 1, 0),
    ("دانة", "هل فيه موقف سيارات قريب من فرع جدة", 0, 0),
    ("راكان", "الصفحة تحمل ببطء", 0, 0),
]


def fill(db, workspace, model):
    for number, (customer, message, days, hours) in enumerate(TICKETS):
        opened = now() - timedelta(days=days, minutes=20 + 7 * number)
        category, confidence = choose_category(model, message)
        priority = choose_priority(message, category)
        code = add_ticket(db, workspace, customer, message, category, confidence, priority, opened)
        ticket_id = db.execute("SELECT id FROM tickets WHERE code = ?", (code,)).fetchone()["id"]
        if hours != 0:
            reply = REPLIES.get(category, REPLIES["استفسار عام"])
            add_reply(db, ticket_id, reply, opened + timedelta(minutes=30))
        if hours:
            update_ticket(db, ticket_id, category, priority, SOLVED, opened + timedelta(hours=hours))
