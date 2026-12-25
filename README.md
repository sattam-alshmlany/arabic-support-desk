# Wasl (وصل): Arabic support desk

A support ticket system in Arabic. "Wasl" means both "receipt" and "arrived". It reads each new ticket, picks the department and priority, and suggests a reply for an employee to review.

**Try it:** https://sattam-support-desk.streamlit.app

## What it does

**Customer**
- Opens a ticket and gets its number and a follow-up code.
- Uses the code to follow the status. Replies appear without a refresh.

**Employee**
- Works from an inbox: new tickets arrive on their own, with search, filters and sorting.
- Replies, closes tickets, and corrects the department or priority.
- Checks a dashboard: unsolved tickets, high-priority tickets, average time to reply and solve, and the last 14 days.

## How a ticket is sorted

1. A model (TF-IDF and logistic regression, scikit-learn) predicts the department.
2. Below 45% confidence, the ticket is marked "غير مصنف" and a person decides.
3. Fixed rules set the priority. Complaints and words such as "عاجل" or "اختراق" make it high.

In 5-fold cross-validation, the model is right on 83% of 200 example sentences (average of 10 runs). Simple keyword rules get 63%.

## Limits

- The example sentences and demo tickets are made up. Accuracy on real messages may be lower.
- The online version is a shared demo: every visitor sees the same tickets.
- There is no employee login, so it is not ready for real customers.

## Run it

```bash
pip install -r requirements.txt
streamlit run app.py
```

By default the tickets are saved in a temporary file. To keep them, set `DATABASE_URL` to a PostgreSQL link or a file path. Set `DEMO=no` to start without the made-up tickets:

```bash
DEMO=no DATABASE_URL=tickets.db streamlit run app.py
```

To run the tests, install `pytest` and run `python -m pytest`. They use SQLite. Set `TEST_POSTGRES` to the link of an empty PostgreSQL database to run them there too: they delete its tickets.

## Files

| File | Purpose |
|---|---|
| `app.py` | Pages for the customer and the employee |
| `views.py`, `style.css` | The design: tickets, conversation, charts and colours |
| `database.py` | Saves and reads tickets (PostgreSQL online, SQLite on one computer) |
| `triage.py` | Picks the department and priority |
| `classifier.py` | The trained model and the keyword rules |
| `evaluate.py` | Measures the accuracy |
| `replies.py` | Suggested replies |
| `demo_data.py` | Made-up tickets for the demo |

Built with the help of AI.
