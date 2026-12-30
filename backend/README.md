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
python manage.py create_roles      # creates the groups "Health worker" and "In charge"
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

Give the app its own MySQL user instead of `root`. The second grant is for the databases that the tests make and remove:

```sql
CREATE USER 'antenatal_app'@'localhost' IDENTIFIED BY 'a long password';
GRANT ALL PRIVILEGES ON antenatal.* TO 'antenatal_app'@'localhost';
GRANT ALL PRIVILEGES ON `test\_antenatal%`.* TO 'antenatal_app'@'localhost';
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

On the website, open **Staff** and add their name, phone number, job and facility. That also makes their login. They
choose a password on the login page with a code texted to that number, and then log in with the number and password. A
forgotten password works the same way. **Remove access** logs someone out at once, and what they recorded stays.

They can read, add and edit the patient records of their own facility. They cannot delete records, or change facilities,
staff and reference lists. Someone who is **in charge** can also add and remove staff of their own facility. Only an administrator
can change facilities and the other lists, change the phone number of someone who has a login, or move a person to another
facility, which also logs that person out. Whoever holds the phone number can choose a new password, so changing it is
as good as taking over the login.

An administrator (`createsuperuser`) logs in with a username, and can never get in with a texted code. A forgotten one is
changed with `python manage.py changepassword <username>`.

In the API these are `staff/`, `staff/<id>/remove-access/` and `staff/<id>/give-access/`, for whoever is in charge, and
`login/request-code/` and `login/set-password/`, for anyone. A staff code lasts 10 minutes.

They sign visits, progress notes and nutrition counselling only as themselves. Leave `health_worker` out and the API
fills it in. Someone who may edit the staff list can name any health worker, for example to copy in an old paper book.

### How logins are protected

- **One login at a time.** Logging in ends that person's login on any other computer. It ends by itself after 12 hours, and
  the website ends it after 15 minutes without a touch (`IDLE_LIMIT` in `web/src/idle.js`).
- **Wrong passwords.** After 10 in 15 minutes a login is locked until those 15 minutes are over. A texted code and a new
  password open it at once.
- **Codes.** A number can ask for 5 an hour and 20 a day. A second request within a minute sends no text.
- **Strangers cannot use up someone's tries.** A browser that has logged in to an account before has its own count. The
  login reply holds `device`: keep it, and send it along with the next login or request for a code. It logs nobody in.
- The counts are in the server's memory, see `accounts/devices.py`. A restart empties them.

## Who sees which mother

Everyone on the staff works at one facility, and sees the whole record of each mother who belongs to it. A mother belongs
to the facility that added her, and to each one that registered her, saw her at a visit, or delivered her in a registered
pregnancy. That lasts, also after she goes elsewhere. Administrators see everyone.

The page **Visits** lists only a person's own visits: those they signed, or wrote a note or nutrition counselling for.
Whoever is in charge sees all visits of the facility's mothers there. On a mother's own page, everyone who can open her
sees all her visits, because missing one could harm her.

For a mother from another facility, press **Mother from another facility** on the page **Mothers**, and give her exact
phone or NHIS number and a reason. Her record opens at once, for that person only, for 24 hours. Recording a visit at the
own facility makes it last. A person can try 20 numbers an hour.

**Access entries** in the admin site list who saw whose record and when, at most once an hour for each mother: opened, seen
in a list, or opened from another facility with the reason. Someone must look at it now and then. Lists in the admin site
itself are not written down, and only administrators can log in there.

The same woman can get two records when another facility adds her without a phone or NHIS number, because nobody is told
that another facility knows her name. A phone or NHIS number that is in use is always refused.

The rules are in `accounts/access.py`. In the API, opening is `POST /api/mothers/open/` with `number` and `reason`.

## Use the API

Send a `username` (or phone number) and `password` to `POST /api/login/`, then send the token with every request:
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
ask for 5 an hour and 20 a day. The token lasts 7 days (`DJANGO_MOTHER_TOKEN_DAYS`) and ends if her phone number is changed. It does
not open any staff endpoint, and gives no way to change the book. What she sees is listed in `antenatal/api/mother_book.py`:
what the paper book holds, with HIV as 279 or 280, and the danger alerts in words for her (`antenatal/mother_dangers.py`).
A progress note with `staff_only` is left out. She does read the other notes and remarks, and the forms say so.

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
| 1. Mother, spouse | `mothers/`, `spouses/` |
| 2. Each past pregnancy and how it ended | `pregnancies/`, `deliveries/`, `babies/` |
| 3. This pregnancy and its MCH book | `pregnancies/`, `registrations/` |
| 4. First-visit history and exam | `checklist-items/`, `checklist-answers/` |
| 5. Each visit | `visits/`, `visit-counselling/`, `nutrition-counselling/`, `progress-notes/` |
| 6. Tests, scans and tetanus-diphtheria (Td) doses | `lab-tests/`, `lab-results/`, `scans/`, `td-vaccinations/` |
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
- `visits/` without `?registration=` holds only your own visits, see above.
- Every list and record only covers the mothers you can see. Anything else is answered as if it does not exist.
- `mothers/?search=` looks in the name, NHIS number, telephone, serial number and registration number.
- No two mothers can have the same `telephone`. Numbers are stored as `0200111222`, and a search finds them however they
  are typed (`+233 20 011 1222`). Foreign numbers start with `+`. Leave it empty for a mother without a phone.
- The id of a registration or delivery is the id of its pregnancy.
- Each pregnancy has its own tetanus-diphtheria (Td) doses, counted from 1.
- The net, IPTp and deworming are ticked on the visit where they are given, which gives their date and gestational age.
  The IPTp doses are numbered from the visit dates. The G6PD status is a lab result.
- Dates in the future are refused, and so are visits, scans, lab results, Td doses and births outside the pregnancy
  (0 to 45 weeks). Blood group, Rh, sickling and G6PD never change, so an older result is accepted.
- Also refused: a visit after the birth, Td doses with dates out of order, a mother under 10, and a new pregnancy while
  an earlier one has no delivery. Add an empty delivery when nothing is known about it.
- What is unusual but possible is saved only with a reason: IPTp or deworming before 16 weeks, IPTp doses less than 4
  weeks apart, IPTp with a G6PD defect or co-trimoxazole, a skipped Td dose, a mother under 15 or over 50, and one with
  the name and date of birth of another. The reply is 400 with `cautions`. Send the record again with that list as
  `confirmed_cautions` and with a `caution_reason`. Both go to the audit trail. The admin site asks for a reason too, but only
  warns about a skipped Td dose, after saving.
- `python manage.py check_records` lists the saved records that do not follow these rules, mothers who belong to no
  facility, and staff without one. It changes nothing.
- The limits are in `antenatal/limits.py`. **Have a clinician confirm them before real use.**
- A record cannot move to another mother or pregnancy. An administrator can correct a mistake in the admin site.
- A reply of 409 means someone else saved a clashing record first, or that other records still use the one you delete.

## Where things are

| Path | What it holds |
| --- | --- |
| `antenatal/models/` | The 22 tables and their rules |
| `antenatal/services.py` | Values that are calculated and never stored |
| `antenatal/alerts.py` | The danger alerts and their limits |
| `antenatal/limits.py`, `cautions.py` | The limits for records, and what is saved only with a reason |
| `antenatal/api/` | Serializers, views, permissions and URLs |
| `antenatal/admin.py` | The admin site |
| `accounts/` | Staff logins, the mothers' login by text message, and the audit trail |
| `accounts/access.py` | Who sees which mother, and the log of who opened her record |
| `accounts/devices.py` | The limits on wrong passwords and texted codes |
| `accounts/management/commands/backup.py` | The daily backup |

## Tests

```bash
python manage.py test
```

## Run it on a server

In `.env`, set `DJANGO_DEBUG=false`, `DJANGO_ALLOWED_HOSTS` to the website's name and `DJANGO_BEHIND_PROXY=true`. With debug on,
error pages show patient data, so the app does not start with debug on and a public name. Build the website with
`npm run build` in `web/`. Then start the app:

```bash
python manage.py migrate
python manage.py collectstatic
waitress-serve --listen=127.0.0.1:8000 --threads=8 --no-clear-untrusted-proxy-headers config.wsgi:application
```

[Caddy](https://caddyserver.com) goes in front, and gets the https certificate by itself. It needs a name that points to
this computer, and ports 80 and 443 open. From `deploy/`, in PowerShell:

```powershell
$env:DANC_ADDRESS = "antenatal.example.org"
caddy run
```

Let nothing but Caddy reach port 8000. Another proxy works too, when it sets `X-Forwarded-Proto` itself and adds the
caller's address to `X-Forwarded-For`.

Run one server process. Wrong passwords and codes are counted in its memory, so each extra process would allow more.

### Backups

```bash
python manage.py backup "D:\dANC backups"
```

This saves all records in one file, with date and time in its name, and keeps the newest 30 (`--keep`). The folder must exist
already, so that a disk that is not plugged in gives an error. **The file holds patient data and is not encrypted.** Use a disk that
is encrypted, for example with BitLocker, and that is kept away from the server.

To run it every evening on Windows, once in PowerShell, with your own paths:

```powershell
$app = "C:\dANC\backend"
$do = New-ScheduledTaskAction -Execute "$app\venv\Scripts\python.exe" -Argument "`"$app\manage.py`" backup `"D:\dANC backups`""
$when = New-ScheduledTaskTrigger -Daily -At 20:00
$also = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName "dANC backup" -Action $do -Trigger $when -Settings $also
```

It also runs on battery, and later when the computer was off at that time, but only while you are logged in to Windows,
unless you change that in Task Scheduler. Look in the folder now and then: a backup that fails tells nobody.

To bring a backup back, use a **new, empty** database, because `flush` deletes everything in the one that `.env` names:

```bash
python manage.py migrate
python manage.py flush
python manage.py loaddata "D:\dANC backups\antenatal-2026-12-30-200000.json.gz"
```

Everyone has to log in again after that. Try it once before you need it.

## Audit trail

Every added, changed or deleted antenatal record is written to **Audit entries** in the admin site, with the user, the
time, and the old and new values. So is every change of a login: who was added, put in charge, removed, or got another
number. Filter **By table** on `accounts_user` to see these. That a password changed is written, but never what it is. Nobody can edit entries there. They hold patient data, so only administrators see them.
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

- Decide who looks at the access entries, and how often.
- Follow "Run it on a server" above: debug off, https, MySQL with a login of its own, and daily backups.
- Find out what the Data Protection Act, 2012 (Act 843) asks of you, such as registering with the Data Protection Commission.
