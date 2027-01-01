# Compliance Tracker

**A web app that helps Saudi companies track permits, licenses and employee documents, so nothing expires unnoticed.**

Built with Python and Django by **Mashail** as a portfolio project.

**Live demo:** https://compliance-tracker-y0vq.onrender.com (click *Try the live demo*; the free server may take up to a minute to wake up)

![Dashboard](docs/screenshots/dashboard.png)

---

## The problem

Small and medium companies in Saudi Arabia juggle dozens of documents with different expiry dates: the commercial registration, a municipal license and civil defense certificate for every branch, GOSI and Zakat certificates, plus an iqama, work permit and medical insurance for every employee. They usually live in spreadsheets and someone's memory. A missed renewal means fines, blocked government services or a branch that can't operate.

## What the app does

| | |
|---|---|
| **One register for every document** | 13 standard Saudi document types are built in (Commercial Registration السجل التجاري, Municipal License رخصة البلدية, Civil Defense, Chamber of Commerce, GOSI, Zakat, Saudization, Environmental Permit, Iqama الإقامة, Work Permit, Medical Insurance, Driving License, Professional Accreditation). Each document is linked to a branch, and to an employee where relevant. |
| **Clear status for each document** | Every document is automatically *Valid*, *Due in 60 days*, *Due in 30 days* or *Expired*, based on today's date. |
| **Email alerts before fines** | A daily job emails the responsible person 60, 30 and 7 days before expiry, plus an overdue notice. An alert log makes sure each reminder goes out only once. |
| **Renewals with an audit trail** | Recording a renewal keeps the previous and new expiry dates, who renewed it and whether it was on time. |
| **Management dashboard** | Compliance rate, documents due soon, expired documents, on-time renewal rate, compliance by branch, highest-risk document types, renewal workload for the next 12 months, and the Saudization share of the workforce. |
| **Export for Power BI** | One click exports the filtered register to CSV (UTF-8 with BOM, so Arabic opens correctly in Excel) for further analysis in Power BI. |
| **Company workspaces and roles** | Every company only sees its own data. Roles: *Admin*, *Compliance manager* and *Viewer (read-only)*. |
| **Live demo** | A read-only demo company with three branches in Dammam, Khobar and Jubail, rebuilt with fresh dates on every deploy. |

| Alerts | Documents |
|---|---|
| ![Alerts](docs/screenshots/alerts.png) | ![Documents](docs/screenshots/documents.png) |

## How the numbers are calculated

- **Days left** = expiry date − today (Asia/Riyadh time).
- **Status**: expired if days left < 0; due in 30 days if 0–30; due in 60 days if 31–60; valid otherwise.
- **Compliance rate** = documents that are not expired ÷ all documents.
- **On-time renewal rate** = renewals recorded on or before the previous expiry date ÷ all renewals.
- **Saudization** = active Saudi employees ÷ all active employees (an input to Nitaqat, not the official Nitaqat calculation).

The status counts are computed in the database with conditional aggregation (`Count(..., filter=Q(...))`), so the dashboard stays fast as the register grows.

## Data model

```mermaid
erDiagram
    Company ||--o{ Membership : has
    User ||--o{ Membership : has
    Company ||--o{ Branch : has
    Company ||--o{ Employee : employs
    Branch ||--o{ Employee : "works at"
    Company ||--o{ Document : owns
    Branch ||--o{ Document : "located at"
    Employee ||--o{ Document : holds
    DocumentType ||--o{ Document : "is a"
    Document ||--o{ RenewalLog : "renewal history"
    Document ||--o{ AlertLog : "reminders sent"
```

## Tech stack

- **Backend:** Python, Django 6
- **Database:** SQLite locally, PostgreSQL in production (through `DATABASE_URL`)
- **Frontend:** Django templates, custom CSS, Chart.js
- **Deployment:** Render, Gunicorn, WhiteNoise for static files
- **Tests:** Django's test framework (status rules, data isolation between companies, roles, renewals, alerts, demo data)

## Run it locally

```bash
git clone https://github.com/mashail5598/compliance-tracker.git
cd compliance-tracker
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env             # then set DEBUG=True
python manage.py migrate
python manage.py seed_demo       # fictional demo company
python manage.py runserver
```

Open http://127.0.0.1:8000 and click **Try the live demo**, or create your own workspace.

Other useful commands:

```bash
python manage.py test                        # run the test suite
python manage.py send_expiry_alerts --dry-run  # preview today's reminder emails
python manage.py createsuperuser             # access /admin
```

## Deploy on Render

1. Create a **Web Service** from this repository.
2. **Build command:** `./build.sh` (installs packages, collects static files, runs migrations and rebuilds the demo data).
3. **Start command:** `gunicorn mashailm.wsgi`
4. **Environment variables:** `SECRET_KEY` (use Render's *Generate*), `DEBUG=False`, and `DATABASE_URL` pointing to a PostgreSQL database. Without `DATABASE_URL` the app uses SQLite, which is fine for the demo but is reset whenever the service restarts.
5. To send reminders every day, add a **Cron Job** on Render that runs `python manage.py send_expiry_alerts`, and set the `EMAIL_*` variables from `.env.example`.

## Security notes

- No secrets are stored in the repository. All keys are read from environment variables, and `.env` is ignored by git.
- Every view is scoped to the user's company, and tests check that one company can never read another company's documents or export.
- The demo account has no password and is read-only. It is only reachable through the demo button.

## Roadmap

- Upload scanned documents to cloud storage
- Arabic interface (RTL)
- SMS and WhatsApp reminders
- Government fee estimates per renewal

---

All names, companies and document numbers in the demo are fictional.
