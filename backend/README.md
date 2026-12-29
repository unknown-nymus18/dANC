# Digital Antenatal backend

A Django REST API and admin site for antenatal records, from registering the pregnancy up to the birth.
It follows the 22-table design taken from the MCH Record Book user guide (September 2021).

## Set up

You need Python 3.10 or later.

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # Windows: copy .env.example .env
```

Open `.env` and fill in `DJANGO_SECRET_KEY`. The file shows the command that makes one.

```bash
python manage.py migrate           # creates the tables and fills the lab tests, checklists and topics
python manage.py create_roles      # creates the "Health worker" group
python manage.py createsuperuser   # your administrator login
python manage.py runserver
```

- Admin site: http://127.0.0.1:8000/admin/
- API guide: http://127.0.0.1:8000/api/docs/ (log in to the admin site first)

### Use MySQL

You need MySQL 8.0.16 or later. Create an empty database:

```sql
CREATE DATABASE antenatal CHARACTER SET utf8mb4;
```

Give the app its own MySQL user instead of `root`. The second grant is for the database that the tests make and remove:

```sql
CREATE USER 'antenatal_app'@'localhost' IDENTIFIED BY 'a long password';
GRANT ALL PRIVILEGES ON antenatal.* TO 'antenatal_app'@'localhost';
GRANT ALL PRIVILEGES ON test_antenatal.* TO 'antenatal_app'@'localhost';
```

Fill in the `DB_` lines in `.env` before you run `migrate`:

```
DB_ENGINE=mysql
DB_NAME=antenatal
DB_USER=antenatal_app
DB_PASSWORD=your MySQL password
DB_HOST=127.0.0.1
DB_PORT=3306
```

PostgreSQL 14 or later also works, with `DB_ENGINE=postgresql` and port 5432. With `DB_NAME` empty, it runs on a
local SQLite file so you can try it out.

On MariaDB (which XAMPP installs), Django needs version 10.5 or later. There, Django alone checks that a mother
has one current spouse and that a facility is not listed twice, because MariaDB cannot.

## Add a health worker

In the admin site, add the facility and the health worker. Then add a user, choose that health worker,
and put the user in the "Health worker" group. They can read everything, and add and edit patient records.
They cannot delete records, or change facilities, staff and reference lists.

They sign visits, progress notes and nutrition counselling only as themselves. Leave `health_worker` out and the API
fills it in. Someone who may edit the staff list can name any health worker, for example to copy in an old paper book.

## Use the API

Send a username and password to `POST /api/login/`, then send the token with every request:
`Authorization: Token <token>`. The token stops working at `expires_at` (12 hours, set by `DJANGO_TOKEN_HOURS`).

That login is for staff. Mothers have their own, below.

### Login for mothers

Mothers have no username or password. They use the phone number on their record:

1. `POST /api/mother/request-code/` with `telephone` texts a 6-digit code. The reply is the same for unknown numbers.
2. `POST /api/mother/login/` with `telephone` and `code` returns a token.
3. Send `Authorization: Mother <token>` with each request. `GET /api/mother/me/` returns her id, name and number,
   `GET /api/mother/book/` returns her MCH Record Book, one for each registered pregnancy, and
   `POST /api/mother/logout/` ends the login on that device.

A code lasts 2 minutes, works once, and stops after 5 wrong tries. A new code replaces the old one, and a number can
ask for 5 an hour. The token lasts 7 days (`DJANGO_MOTHER_TOKEN_DAYS`) and ends if her phone number is changed. It does
not open any staff endpoint, and gives no way to change the book. What she sees is listed in `antenatal/api/mother_book.py`:
what the paper book holds, with HIV as 279 or 280, and the danger alerts in words for her (`antenatal/mother_dangers.py`).

While developing, the code is printed in the terminal.

To send real messages with [mNotify](https://bms.africa/):

1. In the mNotify dashboard, register a sender ID **as an OTP sender ID** and wait until it is approved. It asks for
   your application's name and a link to it. The name appears in every message, "Your [name] OTP is 482913. Do not
   share with anyone.", so choose one that does not reveal a pregnancy to others who see the phone.
2. Create an API key under Developer settings.
3. Put both in `.env` as `MNOTIFY_API_KEY` and `MNOTIFY_SENDER`, and restart the server.

From then on every code is really sent and paid for, also while developing. A message that fails is written to the
server's log with mNotify's reason, while the mother sees the usual reply. Foreign numbers are mostly not delivered.
Without a key, a server with `DJANGO_DEBUG=false` answers 503 to step 1.

For another company, write a function `send(telephone, code)` and name it in `SMS_BACKEND`.

### Records

| Step | Endpoint |
| --- | --- |
| 1. Mother, spouse, earlier Td doses | `mothers/`, `spouses/`, `td-vaccinations/` |
| 2. Each past pregnancy and how it ended | `pregnancies/`, `deliveries/`, `babies/` |
| 3. This pregnancy and its MCH book | `pregnancies/`, `registrations/` |
| 4. First-visit history and exam | `checklist-items/`, `checklist-answers/` |
| 5. Each visit | `visits/`, `visit-counselling/`, `nutrition-counselling/`, `progress-notes/` |
| 6. Tests and scans | `lab-tests/`, `lab-results/`, `scans/` |
| 7. The birth | `deliveries/`, `babies/` |

- `pregnancies/<id>/history/` is the obstetric history of that pregnancy: the pregnancies before it, and the totals.
  `POST` to it records step 2 in one go, from what the mother tells: `pregnancy_no`, `pregnancy_problems`, `delivery`
  and a list of `babies`. When this pregnancy already has that number, it moves up by one.
  With `pregnancy` (an id) in place of `pregnancy_no`, it completes an earlier pregnancy that is in the system already.
- The totals of the book's Obstetric History page are stored on the pregnancy: `pregnancy_no` (number of pregnancies, with
  this one), `births`, `spontaneous_abortions` and `induced_abortions`. When one is empty it is counted from the records.
- `DELETE` on a pregnancy that has other records, such as a registration or a delivery, answers 409 with a list of them.
  Send it again with `?with_records=<total>` to delete them all. The audit trail keeps the old values.
- `mothers/<id>/alerts/` gives danger signs in this pregnancy and risks in her history, and what was not checked yet. The
  limits are at the top of `antenatal/alerts.py`. **Have a clinician confirm them before real use.**
- `checklist-answers/` and `visit-counselling/` also accept a list, saved in full or not at all.
- `registrations/<id>/summary/` gives the due date, BMI, desired weight, obstetric totals and CoC card.
- `mothers/?search=` looks in the name, NHIS number, telephone, serial number and registration number.
- No two mothers can have the same `telephone`. Numbers are stored as `0200111222`, and a search finds them however they
  are typed (`+233 20 011 1222`). Foreign numbers start with `+`. Leave it empty for a mother without a phone.
- The id of a registration or delivery is the id of its pregnancy.
- Dates in the future are refused, and so are visits, scans and births outside the pregnancy (0 to 45 weeks).
- A record cannot move to another mother or pregnancy. An administrator can correct a mistake in the admin site.
- A reply of 409 means someone else saved a clashing record first, or that other records still use the one you delete.

## Where things are

| Path | What it holds |
| --- | --- |
| `antenatal/models/` | The 22 tables and their rules |
| `antenatal/services.py` | Values that are calculated and never stored |
| `antenatal/alerts.py` | The danger alerts and their limits |
| `antenatal/api/` | Serializers, views, permissions and URLs |
| `antenatal/admin.py` | The admin site |
| `accounts/` | Staff logins, the mothers' login by text message, and the audit trail |

## Tests

```bash
python manage.py test
```

## Run it on a server

Set `DJANGO_DEBUG=false` and fill in the rest of `.env`. Then:

```bash
python manage.py migrate
python manage.py collectstatic
waitress-serve --listen=127.0.0.1:8000 --threads=8 --no-clear-untrusted-proxy-headers config.wsgi:application
```

Put a proxy that handles https in front, set `DJANGO_BEHIND_PROXY=true`, and let only the proxy reach port 8000. The
proxy must set `X-Forwarded-Proto` itself, and add the caller's address to `X-Forwarded-For`.

Run one server process. Login attempts are counted in its memory, so each extra process would allow 10 more a minute.

## Audit trail

Every added, changed or deleted antenatal record is written to **Audit entries** in the admin site, with the user, the
time, and the old and new values. Nobody can edit entries there. They hold patient data, so only administrators see them.
Changes made with SQL, `QuerySet.update()` or `bulk_create()` are not recorded.

## Differences from the SQL design

- Every single-column key is named `id`, which is Django's default (`mother_id` in `mother` is now `id`).
  Links to other tables keep their names, such as `mother_id` in `pregnancy`.
- `lab_result` points to its option by `option_id` instead of by the option's code.
- Tables whose key was two columns (such as `baby`: pregnancy + number) have an `id`, and the two columns are
  unique together. Django's admin site and foreign keys need a single-column key.
- Some rules are checked by Django and not by the database: a lab result must fit its test, a region must be one of
  Ghana's 16, and dates must make sense. The API and admin site apply them. Scripts that write rows directly do not.
- The SQL views are Python code in `services.py` and the models.

## Before real patients use it

- Any health worker can see every mother, at every facility, including HIV results. Decide whether that is right.
- Set `DJANGO_DEBUG=false`, use https and MySQL or PostgreSQL, and set up backups.
