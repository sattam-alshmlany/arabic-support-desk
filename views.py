"""Pieces of HTML used by the pages. Everything a person typed goes through escape()."""
from datetime import datetime
from html import escape

from database import now
from tickets import SOLVED, STATUSES
from triage import UNSURE

PAPER = {
    "تسجيل الدخول": "login",
    "العقود": "contracts",
    "الرواتب": "salaries",
    "شكوى": "complaint",
    "استفسار عام": "general",
    UNSURE: "unsure",
}


def paper(ticket):
    return f"paper-{PAPER[ticket['category']]}"


def counted(number, one, two, few, many):
    """Arabic changes the noun with the number: تذكرة، تذكرتين، 3 تذاكر، 11 تذكرة."""
    if number in (1, 2):
        return one if number == 1 else two
    return f"{number} {few if 3 <= number % 100 <= 10 else many}"


def time_ago(text):
    minutes = int((now() - datetime.fromisoformat(text)).total_seconds() // 60)
    if minutes < 1:
        return "الآن"
    if minutes < 60:
        return "قبل " + counted(minutes, "دقيقة", "دقيقتين", "دقائق", "دقيقة")
    if minutes < 24 * 60:
        return "قبل " + counted(minutes // 60, "ساعة", "ساعتين", "ساعات", "ساعة")
    return "قبل " + counted(minutes // (24 * 60), "يوم", "يومين", "أيام", "يوم")


def duration(hours):
    if hours is None:
        return "لا يوجد بعد"
    if hours < 1:
        return counted(max(1, round(hours * 60)), "دقيقة", "دقيقتين", "دقائق", "دقيقة")
    return counted(round(hours), "ساعة", "ساعتين", "ساعات", "ساعة")


def deadline(ticket):
    """What the employee needs to know about time, and whether it is late."""
    if ticket["status"] == SOLVED:
        return "محلولة", ""
    if ticket["due"] is None:
        return "بانتظار العميل", ""
    minutes = int((ticket["due"] - now()).total_seconds() // 60)
    if minutes < 0:
        return "متأخرة " + duration(-minutes / 60), "late"
    return "باقي للرد " + duration(minutes / 60), "soon" if minutes < 60 else ""


def printed_ticket(ticket, printing=False):
    if ticket is None:
        body = (
            '<div class="ticket blank"><div class="number"><span>رقمك</span><b>؟</b></div>'
            '<div><div class="where">تذكرتك تنطبع هنا</div>'
            "<p>فيها رقمها، والقسم اللي راحت له، ومتى يوصلك الرد.</p></div></div>"
        )
    else:
        where = "موظف يحدد القسم" if ticket["category"] == UNSURE else ticket["category"]
        promise = f"<dt>نرد خلال</dt><dd>{duration(ticket['hours_allowed'])}</dd>" if ticket["due"] else ""
        body = (
            f'<div class="ticket {paper(ticket)}">'
            f'<div class="number"><span>رقمك</span><b>{ticket["id"]}</b></div>'
            f'<div><div class="where">{where}</div><dl>'
            f"<dt>رمز المتابعة</dt><dd>{ticket['code']}</dd>"
            f"<dt>الحالة</dt><dd>{ticket['status']}</dd>{promise}</dl></div></div>"
        )
    return f'<div class="printer{" printing" if printing else ""}"><div>{body}</div></div>'


def steps(status):
    reached = STATUSES.index(status)
    items = (
        f'<li class="{"done" if number <= reached else ""}">{name}</li>'
        for number, name in enumerate(STATUSES)
    )
    return f'<ol class="steps">{"".join(items)}</ol>'


def conversation(ticket, replies):
    def bubble(from_customer, text, name, time):
        return (
            f'<div class="bubble {"customer" if from_customer else "staff"}">'
            f'<p class="typed">{escape(text)}</p><small>{escape(name)}، {time_ago(time)}</small></div>'
        )

    bubbles = [bubble(True, ticket["message"], ticket["customer"], ticket["created_at"])]
    for reply in replies:
        if reply["internal"]:
            bubbles.append(
                f'<div class="internal"><p class="typed">{escape(reply["text"])}</p>'
                f"<small>ملاحظة داخلية، {escape(reply['author'])}، {time_ago(reply['created_at'])}</small></div>"
            )
            continue
        name = ticket["customer"] if reply["from_customer"] else reply["author"] or "فريق الدعم"
        bubbles.append(bubble(reply["from_customer"], reply["text"], name, reply["created_at"]))
    return f'<div class="talk">{"".join(bubbles)}</div>'


def ticket_row(ticket, is_open=False, show_employee=False):
    time, kind = deadline(ticket)
    classes = ["row", paper(ticket)]
    classes += ["open"] * is_open + ["solved"] * (ticket["status"] == SOLVED)
    high = '<span class="high">أولوية عالية</span>' if ticket["priority"] == "عالية" else ""
    if ticket["came_back"]:
        high = f'<span class="back">راجعة، ابدأ بها</span>{high}'
    employee = f"<span>{escape(ticket['employee'] or 'بدون موظف')}</span>" if show_employee else ""
    return (
        f'<div class="{" ".join(classes)}"><b>{ticket["id"]}</b><div>'
        f"<p><strong>{escape(ticket['customer'])}</strong><span class=\"time {kind}\">{time}</span></p>"
        f'<span class="said">{escape(ticket["message"])}</span>'
        f"<p><span>{time_ago(ticket['created_at'])}</span>{employee}{high}</p></div></div>"
    )


def ticket_head(ticket, with_code=True):
    time, kind = deadline(ticket)
    code = f"، رمز المتابعة <b class=\"code\">{ticket['code']}</b>" if with_code else ""
    employee = escape(ticket["employee"] or "بدون موظف")
    return (
        f'<div class="head {paper(ticket)}"><b>{ticket["id"]}</b><div>'
        f"<strong>{escape(ticket['customer'])}</strong><span>عند {employee}{code}</span></div>"
        f'<em class="time {kind}">{time}</em></div>'
    )


def model_guess(ticket):
    percent = round(ticket["confidence"] * 100)
    return (
        f'<div class="guess paper-{PAPER[ticket["predicted"]]}"><p>تصنيف الذكاء الاصطناعي</p>'
        f"<strong>{ticket['predicted']}</strong><p>واثق بنسبة {percent}%</p>"
        f'<div><i style="width:{percent}%"></i></div></div>'
    )


def tile(name, value, kind=""):
    return f'<div class="tile {kind}"><span>{name}</span><b>{value}</b></div>'


def measure(name, value, change, better):
    """One average, and how it compares with the period before."""
    note = f'<small class="{"good" if better else "bad"}">{change}</small>' if change else ""
    return f'<div class="measure"><span>{name}</span><b>{value}</b>{note}</div>'


def measures(items):
    return f'<div class="measures">{"".join(items)}</div>'


def period_chart(title, bars_data):
    """bars_data: (label, opened, solved) for each part of the period."""
    top = max(max(opened, solved) for _, opened, solved in bars_data) or 1
    bars = "".join(
        f'<div title="{label}: انفتحت {opened}، انحلّت {solved}"><span>'
        f'<i style="height:{100 * opened / top:.0f}%"></i><i style="height:{100 * solved / top:.0f}%"></i>'
        f"</span><small>{label}</small></div>"
        for label, opened, solved in bars_data
    )
    return (
        f'<div class="panel"><h2>{title}</h2><div class="days">{bars}</div>'
        '<p class="key"><span>انفتحت</span><span>انحلّت</span></p></div>'
    )


def departments_chart(counts):
    top = max(counts.values(), default=1)
    bars = "".join(
        f'<div class="paper-{PAPER[name]}"><span>{name}</span>'
        f'<b style="width:{100 * count / top:.0f}%">{count}</b></div>'
        for name, count in counts.items()
    )
    body = f'<div class="rolls">{bars}</div>' if counts else '<p class="note">ما انفتحت تذاكر في هذه المدة.</p>'
    return f'<div class="panel"><h2>وش يطلبون العملاء؟</h2>{body}</div>'


MOVES = {
    "correction": "تغيير القسم",
    "return": "رجعت، القسم كان صحيح",
    "workload": "تحويل بسبب الضغط",
    "supervisor": "تحويل من المشرف",
}


def alert(text, serious=False):
    return f'<p class="alert {"serious" if serious else ""}">{escape(text)}</p>'


def move_row(move):
    if move["kind"] == "return":
        return return_row(move)
    if move["from_employee"] == move["to_employee"]:
        path = f"عند {escape(move['to_name'] or 'بدون موظف')}"
    else:
        path = f"من {escape(move['from_name'] or 'بدون موظف')} إلى {escape(move['to_name'] or 'بدون موظف')}"
    if move["old_category"] != move["new_category"]:
        why = f"من {move['old_category']} إلى {move['new_category']}"
    else:
        why = escape(move["reason"] or "")
    return (
        f'<div class="move {move["kind"]}"><b>{move["ticket_id"]}</b><strong>{MOVES[move["kind"]]}</strong>'
        f"<span>{path}</span><span>{why}</span><small>{escape(move['actor_name'])}، {time_ago(move['created_at'])}</small></div>"
    )


def return_row(move):
    """The whole story in one row: who changed the department, who sent it back, and whose mistake it was."""
    refused = move["refused"]
    changed, right, wrong = escape(refused["actor_name"]), refused["old_category"], refused["new_category"]
    sender = escape(move["actor_name"])
    return (
        f'<div class="move return"><b>{move["ticket_id"]}</b><strong>{MOVES["return"]}</strong>'
        f'<span class="story">التغيير: {changed}، من {right} إلى {wrong}<br>'
        f"الإرجاع: {sender}، إلى {right}</span>"
        f'<span class="blame">المسؤول: {changed}</span>'
        f"<small>{sender}، {time_ago(move['created_at'])}</small></div>"
    )


def ticket_facts(ticket):
    """What the boxes beside a ticket say, for someone who may not change them."""
    rows = (("القسم", ticket["category"]), ("الأولوية", ticket["priority"]), ("الحالة", ticket["status"]))
    facts = "".join(f"<dt>{name}</dt><dd>{value}</dd>" for name, value in rows)
    return (
        f'<dl class="facts">{facts}</dl>'
        '<p class="note">أنت في وضع المشاهدة. الرد والتغيير للموظف والمشرف فقط.</p>'
    )


def supervisor_name(name, username, is_me):
    me = " (أنت)" if is_me else ""
    return f'<p class="note"><strong>{escape(name)}</strong>{me}<br><b class="code">{escape(username)}</b></p>'


def member_head(name, departments, available):
    chips = "".join(f'<i class="paper-{PAPER[each]}">{each}</i>' for each in departments)
    state = "متاح للتذاكر الجديدة" if available else "غير متاح للتذاكر الجديدة"
    return (
        f'<div class="member"><h1>{escape(name)}</h1><div class="chips">{chips}</div>'
        f'<p class="{"on" if available else "off"}">{state}</p></div>'
    )


def workload(name, departments, available, open_count, late_count, solved_count, reply_time, top, moves):
    chips = "".join(f'<i class="paper-{PAPER[each]}">{each}</i>' for each in departments)
    late = f'<em class="time late">{late_count} متأخرة</em>' if late_count else ""
    away = "" if available else '<em class="time">غير متاح</em>'
    return (
        f'<div class="load"><div><strong>{escape(name)}</strong>{away}{late}</div><div class="chips">{chips}</div>'
        f'<div class="bar"><i style="width:{100 * open_count / max(top, 1):.0f}%"></i></div>'
        f"<p><span>مفتوحة {open_count}</span><span>حل {solved_count}</span><span>أول رد: {reply_time}</span></p>"
        f"<p><span>تغيير قسم {moves['correction']}</span><span>راجعة {moves['return']}</span>"
        f"<span>تحويل {moves['workload']}</span></p></div>"
    )
