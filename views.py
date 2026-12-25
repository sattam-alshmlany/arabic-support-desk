"""Pieces of HTML used by the pages. Everything a person typed goes through escape()."""
from datetime import datetime
from html import escape

from database import SOLVED, STATUSES, now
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


def printed_ticket(ticket, printing=False):
    if ticket is None:
        body = (
            '<div class="ticket blank"><div class="number"><span>رقمك</span><b>؟</b></div>'
            '<div><div class="where">تذكرتك تنطبع هنا</div>'
            "<p>فيها رقمها، والقسم اللي راحت له، ورمز تتابعها فيه.</p></div></div>"
        )
    else:
        where = "موظف يحدد القسم" if ticket["category"] == UNSURE else ticket["category"]
        body = (
            f'<div class="ticket {paper(ticket)}">'
            f'<div class="number"><span>رقمك</span><b>{ticket["id"]}</b></div>'
            f'<div><div class="where">{where}</div><dl>'
            f"<dt>رمز المتابعة</dt><dd>{ticket['code']}</dd>"
            f"<dt>الأولوية</dt><dd>{ticket['priority']}</dd>"
            f"<dt>الحالة</dt><dd>{ticket['status']}</dd></dl></div></div>"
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
    def bubble(side, text, time):
        return (
            f'<div class="bubble {side}"><p class="typed">{escape(text)}</p>'
            f"<small>{time_ago(time)}</small></div>"
        )

    bubbles = [bubble("customer", ticket["message"], ticket["created_at"])]
    bubbles += [bubble("staff", reply["text"], reply["created_at"]) for reply in replies]
    return f'<div class="talk">{"".join(bubbles)}</div>'


def ticket_row(ticket, is_open=False):
    classes = " ".join(
        ["row", paper(ticket), "open" if is_open else "", "solved" if ticket["status"] == SOLVED else ""]
    )
    high = ' <span class="high">أولوية عالية</span>' if ticket["priority"] == "عالية" else ""
    return (
        f'<div class="{classes}"><b>{ticket["id"]}</b><div>'
        f"<p><strong>{escape(ticket['customer'])}</strong><span>{time_ago(ticket['created_at'])}</span></p>"
        f'<span class="said">{escape(ticket["message"])}</span>'
        f"<p><span>{ticket['status']}</span>{high}</p></div></div>"
    )


def ticket_head(ticket):
    return (
        f'<div class="head {paper(ticket)}"><b>{ticket["id"]}</b><div>'
        f"<strong>{escape(ticket['customer'])}</strong>"
        f"<span>رمز المتابعة {ticket['code']}</span></div></div>"
    )


def model_guess(ticket):
    percent = round(ticket["confidence"] * 100)
    return (
        f'<div class="guess paper-{PAPER[ticket["predicted"]]}"><p>تصنيف الذكاء الاصطناعي</p>'
        f"<strong>{ticket['predicted']}</strong><p>واثق بنسبة {percent}%</p>"
        f'<div><i style="width:{percent}%"></i></div></div>'
    )


def figures(values):
    items = "".join(f"<div><dt>{name}</dt><dd>{value}</dd></div>" for name, value in values.items())
    return f'<dl class="figures">{items}</dl>'


def days_chart(days):
    """days: (label, opened, solved) for each day."""
    top = max(max(opened, solved) for _, opened, solved in days) or 1
    bars = "".join(
        f'<div title="{label}: انفتحت {opened}، انحلّت {solved}"><span>'
        f'<i style="height:{100 * opened / top:.0f}%"></i><i style="height:{100 * solved / top:.0f}%"></i>'
        f"</span><small>{label}</small></div>"
        for label, opened, solved in days
    )
    return (
        f'<div class="panel"><h2>التذاكر في آخر {len(days)} يوم</h2><div class="days">{bars}</div>'
        '<p class="key"><span>انفتحت</span><span>انحلّت</span></p></div>'
    )


def departments_chart(counts):
    top = max(counts.values())
    bars = "".join(
        f'<div class="paper-{PAPER[name]}"><span>{name}</span>'
        f'<b style="width:{100 * count / top:.0f}%">{count}</b></div>'
        for name, count in counts.items()
    )
    return f'<div class="panel"><h2>التذاكر حسب القسم</h2><div class="rolls">{bars}</div></div>'


def waiting_list(tickets):
    if tickets:
        body = f'<div class="waiting">{"".join(ticket_row(ticket) for ticket in tickets)}</div>'
    else:
        body = '<p class="note">كل التذاكر انحلّت.</p>'
    return f'<div class="panel"><h2>الأطول انتظاراً</h2>{body}</div>'
