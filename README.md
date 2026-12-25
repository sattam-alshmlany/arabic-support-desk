# Arabic Support Desk

A support ticket system in Arabic. It reads each new ticket, picks the department and priority, and suggests a reply for an employee to review.

**Try it:** https://sattam-support-desk.streamlit.app

## What it does

**Customer**
- Opens a ticket and gets its number and a follow-up code.
- Uses the code to see the status and replies.

**Employee**
- Sees every ticket, sorts by newest or priority, and filters by status or department.
- Corrects the department or priority, changes the status and replies.
- Checks a dashboard: unsolved tickets, high-priority tickets and average time to solve.

## How a ticket is sorted

1. A model (TF-IDF and logistic regression, scikit-learn) predicts the department.
2. Below 45% confidence, the ticket is marked "غير مصنف" and a person decides.
3. Fixed rules set the priority. Complaints and words such as "عاجل" or "اختراق" make it high.

In 5-fold cross-validation, the model is right on 83% of 200 example sentences (average of 10 runs). Simple keyword rules get 63%.

## Limits

- The example sentences and demo tickets are made up. Accuracy on real messages may be lower.
- The online version is a shared demo: every visitor sees the same tickets. The free host may erase them when it restarts.
- There is no employee login, so it is not ready for real customers.

## Run it

```bash
pip install -r requirements.txt
streamlit run app.py
```

To keep the tickets in a file, set `TICKETS_DB` first:

```bash
TICKETS_DB=tickets.db streamlit run app.py
```

To run the tests, install `pytest` and run `python -m pytest`.

## Files

| File | Purpose |
|---|---|
| `app.py` | Pages for the customer and the employee |
| `database.py` | Saves and reads tickets (SQLite) |
| `triage.py` | Picks the department and priority |
| `classifier.py` | The trained model and the keyword rules |
| `evaluate.py` | Measures the accuracy |
| `replies.py` | Suggested replies |
| `demo_data.py` | Made-up tickets for the demo |

Built with the help of AI.
