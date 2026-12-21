# SplitSmart

![Tests](https://github.com/anubha4/splitsmart/actions/workflows/tests.yml/badge.svg)

A backend API for splitting shared expenses within a group (like Splitwise), with a
**debt-simplification algorithm** that reduces the number of payments needed to settle up.

Built with **Python, FastAPI, SQLAlchemy and SQLite**, with JWT authentication and a pytest test suite.

**Live demo:** https://splitsmart-3w28.onrender.com/docs

## Features
- Register and log in with **JWT authentication** (passwords hashed with bcrypt)
- Create groups and add members by email, with **members-only access control**
- Add expenses with three split types: **equal, exact and percentage**
- Per-person **balances** for a group
- **Settlement suggestions**: the fewest-possible-style payments to clear all debts, using a heap-based greedy algorithm
- Edit and delete expenses (only the payer or the group creator)
- Paginated expense history
- **Currency conversion** using the free Frankfurter exchange-rate API (foreign amount to INR paise), with timeout, error handling and in-memory caching
- Interactive API docs (Swagger UI) at `/docs`
- Multi-currency expenses: foreign amounts are converted to INR using live exchange rates, and the original amount, currency and rate are stored

## Tech stack
Python 3 · FastAPI · SQLAlchemy 2.0 · SQLite · Pydantic · PyJWT · passlib (bcrypt) · httpx · pytest

## Project structure
```
app/
├── main.py            # FastAPI app and router registration
├── config.py          # settings from environment variables / .env
├── database.py        # engine, session, get_db dependency
├── models.py          # users, groups, group_members, expenses, splits
├── schemas.py         # Pydantic request/response models
├── auth.py            # password hashing, JWT creation, get_current_user
├── routers/           # auth, groups, expenses, balances, currency endpoints
└── services/
    ├── splits.py      # equal / exact / percentage split logic
    ├── settlement.py  # net balances and debt simplification
    └── currency.py    # external exchange-rate API client with caching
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

## Configuration
Settings come from environment variables or a local `.env` file (copy `.env.example`).
In `ENVIRONMENT=production` the app refuses to start with the default `SECRET_KEY`.

## Run with Docker
```
# .env must contain a private SECRET_KEY
docker compose up --build
```
This starts the API and a PostgreSQL database. Open http://localhost:8000/docs

## Deploy (Render)
1. Create a free PostgreSQL database on Render and copy its internal database URL.
2. Create a Web Service from this GitHub repo with the **Docker** runtime.
3. Set the environment variables `ENVIRONMENT=production`, `SECRET_KEY` (a long random string) and `DATABASE_URL`.
4. Set the health check path to `/health`.

## Database migrations
Schema changes are managed with Alembic.

```
alembic upgrade head                           # apply all migrations
alembic revision --autogenerate -m "message"   # create a migration after changing models.py
```

A test fails if the models and the migrations get out of sync. The Docker image runs `alembic upgrade head` on start.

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
| PUT | `/groups/{id}/expenses/{expense_id}` | Replace an expense (payer or group creator) |
| DELETE | `/groups/{id}/expenses/{expense_id}` | Delete an expense (payer or group creator) |
| GET | `/groups/{id}/balances` | Net balance of each member |
| GET | `/groups/{id}/settle` | Simplified payments to settle the group |
| GET | `/currency/convert?amount=10&from_currency=USD` | Convert a foreign amount to INR paise (external API) |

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
- **External API calls are defensive**: 5-second timeout, errors mapped to clean HTTP responses (400 unknown currency, 502 service down), and rates cached for an hour. Tests mock the API so they never depend on the network.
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
- Store a currency on each expense and convert automatically (today the conversion is a separate endpoint)
- Email notifications
- Database migrations (Alembic)

## Author
Anubha Mittal · [GitHub](https://github.com/anubha4) · [LinkedIn](https://linkedin.com/in/anubha-mittal04)
