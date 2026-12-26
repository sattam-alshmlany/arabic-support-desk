# Wasl (وصل): Arabic support desk

A support system that helps a team answer customers faster. Each ticket goes straight to an employee who knows the subject and has the least work, with a time to answer by. The supervisor sees where the delay is and can act on it.

**Try it:** https://sattam-support-desk.streamlit.app

To see the team's side, open "دخول فريق الدعم" and choose "شوف لوحة المشرف" to see the dashboard without changing anything, or any demo employee. To try another one, sign out first. The real supervisor signs in with a password.

## Who uses it

**Customer:** one page. Opens a ticket, gets a number and a code, talks to the employee, and closes or reopens the ticket.

**Employee:** sees only their own tickets, the next answer due first, with a suggested reply to edit. Can correct the department, or pass a ticket to a colleague after keeping it for a few minutes.

**Supervisor:** sees everything.
- A dashboard for the last hour, day, week or month. Click a number to open the tickets behind it.
- The load on each employee, how the times compare with the period before, and how often employees had to correct the model.
- A page for each employee: open tickets, solved tickets, times, and tickets that came back.
- Controls: who is available, which departments they know, how long each priority may wait, and when a ticket may be passed on.
- Automatic alerts and a log of every change of department or employee, with the reason.

## How a ticket finds its employee

1. A model (TF-IDF and logistic regression, scikit-learn) predicts the department. Below 45% confidence it is marked "غير مصنف" and a person decides.
2. Fixed rules set the priority. Complaints and words such as "عاجل" or "اختراق" make it high.
3. The ticket goes to the available employee who knows that department and has the fewest open tickets. If they are equal, to the one who has received fewer so far.
4. If the department is corrected, or the employee becomes unavailable, the ticket moves by the same rule.
5. The time to answer starts when the ticket opens, and again each time the customer writes back.

In 5-fold cross-validation, the model is right on 83% of 200 example sentences (average of 10 runs). Simple keyword rules get 63%.

## Keeping it fair

An employee could change the department only to get rid of a ticket. So the colleague who receives it can say the department was right. The ticket goes back to the top of the list with a higher priority, because the customer lost time. The employee cannot change it again, the log names who made the mistake, and the supervisor gets an alert if it happens twice in a week. The alerts are fixed rules, not AI.

## Email alerts (n8n)

Two n8n workflows read the tickets from PostgreSQL and email the supervisor through Gmail:

- **Late tickets:** checks every hour and sends one email about the tickets that became late. Each ticket is sent once, and again only if it gets a new deadline and misses it.
- **Daily report:** at 8 am, what came in and what was solved yesterday, what is open now, and who has the late tickets.

n8n signs in with its own database account. It can read one list, without customer names, messages or codes, and cannot change anything.

To use them, run `automation/reader.sql` on the database and set a password for `n8n_reader`. Then import the two files into n8n, add your PostgreSQL and Gmail accounts, and change the recipient.

## Limits

- The example sentences and demo tickets are made up. Accuracy on real messages may be lower.
- The time to answer counts every hour of the day, not only working hours.
- The online version is a shared demo. Anyone can use the demo accounts, and the made-up tickets start again every 3 hours. Tickets opened by visitors stay.

## Run it

```bash
pip install -r requirements.txt
streamlit run app.py
```

Settings, as environment variables or Streamlit secrets:

| Name | Meaning |
|---|---|
| `DATABASE_URL` | A PostgreSQL link or a file path. Without it, tickets are saved in a temporary file |
| `DEMO` | Set to `no` to start without the made-up team and tickets |
| `ADMIN_PASSWORD` | The first password of the supervisor account `admin`. Change it in the app, and this one stops working. Without it there is no supervisor |

To run the tests, install `pytest` and run `python -m pytest`. They use SQLite. Set `TEST_POSTGRES` to the link of an empty PostgreSQL database to run them there too: they delete its tables.

## Files

| File | Purpose |
|---|---|
| `app.py` | The frame around the pages, and who may open each one |
| `customer.py`, `staff.py`, `supervisor.py` | The pages |
| `views.py`, `style.css` | The design |
| `tickets.py` | Assigning, moving and answering tickets, deadlines and numbers |
| `team.py` | Accounts, signing in and availability |
| `database.py`, `shared.py` | The database connection, and what all pages share |
| `triage.py`, `classifier.py`, `evaluate.py` | Department and priority, the model, and its accuracy |
| `replies.py`, `demo_data.py` | Suggested replies, and the made-up team and tickets |
| `automation/` | The two n8n workflows, and the database account they read with |

Built with the help of AI.
