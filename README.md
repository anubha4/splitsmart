# SplitSmart

A backend API for splitting shared expenses within a group (like Splitwise), with a
**debt-simplification algorithm** that reduces the number of payments needed to settle up.

Built with **Python, FastAPI, SQLAlchemy and SQLite**, with JWT authentication and a pytest test suite.

## Features
- Register and log in with **JWT authentication** (passwords hashed with bcrypt)
- Create groups and add members by email, with **members-only access control**
- Add expenses with three split types: **equal, exact and percentage**
- Per-person **balances** for a group
- **Settlement suggestions**: the fewest-possible-style payments to clear all debts, using a heap-based greedy algorithm
- Paginated expense history
- Interactive API docs (Swagger UI) at `/docs`

## Tech stack
Python 3 · FastAPI · SQLAlchemy 2.0 · SQLite · Pydantic · PyJWT · passlib (bcrypt) · pytest

## Project structure
```
app/
├── main.py            # FastAPI app and router registration
├── database.py        # engine, session, get_db dependency
├── models.py          # users, groups, group_members, expenses, splits
├── schemas.py         # Pydantic request/response models
├── auth.py            # password hashing, JWT creation, get_current_user
├── routers/           # auth, groups, expenses, balances endpoints
└── services/
    ├── splits.py      # equal / exact / percentage split logic
    └── settlement.py  # net balances and debt simplification
tests/                 # unit tests and API tests (pytest)
```

## Run locally
```
python -m venv venv
venv\Scripts\activate          # Windows  (Mac/Linux: source venv/bin/activate)
pip install -r requirements.txt
uvicorn app.main:app --reload
```
Open http://127.0.0.1:8000/docs

## Run the tests
```
pytest
```

## API overview
| Method | Endpoint | Description |
|---|---|---|
| POST | `/auth/register` | Create an account |
| POST | `/auth/login` | Get a JWT access token |
| GET | `/auth/me` | Current user |
| POST | `/groups` | Create a group (creator joins automatically) |
| GET | `/groups` | List my groups |
| GET | `/groups/{id}` | Group details and members |
| POST | `/groups/{id}/members` | Add a member by email |
| POST | `/groups/{id}/expenses` | Add an expense (equal / exact / percentage) |
| GET | `/groups/{id}/expenses?skip=0&limit=20` | Paginated expense list |
| GET | `/groups/{id}/balances` | Net balance of each member |
| GET | `/groups/{id}/settle` | Simplified payments to settle the group |

Amounts are sent in **paise** (Rs 500 = `50000`).

## Design decisions
- **Money is stored as integer paise, never floats.** Floating point gives errors such as
  `0.1 + 0.2 = 0.30000000000000004`, which is not acceptable for money.
- **Splits always add up exactly.** Equal splits give leftover paise to the first people one by one;
  percentage splits use the largest-remainder method.
- **Expense and splits are saved in one transaction**, so a failure never leaves half-saved data.
- **Indexes** on foreign keys and `created_at`, **aggregate queries** (`SUM ... GROUP BY`) for balances,
  and `selectinload` to avoid the N+1 query problem in the expense list.
- **Authorization is separate from authentication**: a logged-in user still gets `403` for groups they do not belong to.
- **Business logic is kept in pure functions** (`services/`), separate from the database, so it is easy to test.

## Settlement algorithm
1. For each person, net balance = amount paid - their share. Positive means they should receive money,
   negative means they owe money. All balances sum to zero.
2. Keep creditors and debtors in two heaps. Repeatedly match the person who owes the most with the person
   owed the most and settle `min(owed, due)`.
3. Each step clears at least one person, so there are at most `n - 1` payments. Time complexity: **O(n log n)**.

This greedy approach does not always give the absolute minimum number of payments (finding the true minimum
is NP-hard), but it always settles everyone with at most `n - 1` payments.

## Possible improvements
- Docker setup and deployment
- External API integration (currency conversion or email notifications)
- Edit and delete expenses
- PostgreSQL and database migrations (Alembic)

## Author
Anubha Mittal · [GitHub](https://github.com/anubha4) · [LinkedIn](https://linkedin.com/in/anubha-mittal04)
