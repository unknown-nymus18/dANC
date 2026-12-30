# Digital Antenatal (dANC)

A digital version of Ghana's Maternal and Child Health (MCH) Record Book, for antenatal care. Health workers record a
pregnancy from the first visit to the birth, and mothers can read their own book on their phone.

> **Not ready for real patients yet.** A clinician must confirm the medical limits and danger alerts first. See
> [Before real use](#before-real-use).

## What it does

**For health workers**

- Records mothers, pregnancies, visits, lab results, scans, vaccinations, counselling and births
- Shows danger signs and risks on the mother's page. A click opens the place where each one is written
- Asks for a reason when something is unusual, such as a medicine given too early
- Works out the due date, weeks of pregnancy, BMI and obstetric history

**For mothers**

- Log in with a code sent by text message, without a password
- Read their book, their next visit and their danger signs in plain words. They cannot change anything

## Who can do what

| Person | Sees | Can do |
| --- | --- | --- |
| Mother | Her own book | Read |
| Health worker | Mothers of their own facility | Add and edit patient records |
| In charge | Mothers of their own facility | The same, and add or remove staff there |
| Administrator | Everyone | Everything, including facilities, lists, phone numbers and deleting |

A health worker can open the record of a mother from another facility for 24 hours, with her exact phone or NHIS number
and a reason.

## Privacy and security

- The app logs who opened which mother's record, and every change to patient records and staff logins
- HIV results stay covered until someone presses **Show**
- A progress note can be marked **Only for staff**, which hides it from the mother
- Staff are logged out after 15 minutes without activity, and can be logged in on one computer at a time
- Wrong passwords and text message codes are limited

## How it is built

| Folder | What it holds | More |
| --- | --- | --- |
| `backend/` | The API and admin site: Python, Django and Django REST Framework, with MySQL, PostgreSQL or SQLite | [backend/README.md](backend/README.md) |
| `web/` | The website: React and Vite | [web/README.md](web/README.md) |
| `deploy/` | Settings for the Caddy web server, which adds https on a real server | [Caddyfile](deploy/Caddyfile) |

## Run it on your computer

You need [Python](https://www.python.org) 3.10 or newer and [Node.js](https://nodejs.org) 22.12 or newer. These commands
are for PowerShell on Windows. The READMEs in `backend/` and `web/` show what differs elsewhere.

**1. Set up the backend**

```powershell
git clone https://github.com/unknown-nymus18/dANC.git
cd dANC\backend
python -m venv venv
venv\Scripts\python.exe -m pip install -r requirements.txt
copy .env.example .env
venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(50))"
```

Open `.env` and paste the key that the last command printed after `DJANGO_SECRET_KEY=`. With `DB_NAME` empty, the app uses
a local SQLite file, which is enough for trying it out.

**2. Create the database and your administrator login, and start the backend**

```powershell
venv\Scripts\python.exe manage.py migrate
venv\Scripts\python.exe manage.py create_roles
venv\Scripts\python.exe manage.py createsuperuser
venv\Scripts\python.exe manage.py runserver
```

**3. Start the website, in a second terminal**

```powershell
cd dANC\web
npm.cmd install
npm.cmd run dev
```

**4. Open http://127.0.0.1:5600/** and log in with your administrator username and password. Add a facility under
**Lists**, then the health workers under **Staff**. They choose their own password with a code.

Without an mNotify key in `.env`, codes are printed in the backend's terminal. With one, every code is a real, paid text.

## Run the tests

From `backend/`:

```powershell
venv\Scripts\python.exe manage.py test
```

## Before real use

- Have a clinician confirm the limits in `backend/antenatal/limits.py` and `backend/antenatal/alerts.py`
- Use a real server with debug off, https, and a MySQL login made for the app. The steps are under "Run it on a server" in
  [backend/README.md](backend/README.md)
- Set up daily backups, and try to bring one back
- Decide who checks the access log, and how often
- Find out what Ghana's Data Protection Act, 2012 (Act 843) requires for health records

Never commit `.env`. It holds the passwords and keys.
