# Digital Antenatal website

A basic website for trying out the backend, made with [React](https://react.dev) and [Vite](https://vite.dev). It needs
[Node.js](https://nodejs.org) 22.12 or newer.

1. Start the backend in one terminal, from `backend/`:

   ```
   venv\Scripts\python.exe manage.py runserver
   ```

2. Start the website in another, from `web/`. The first line is needed once, and again when `package.json` changes:

   ```
   npm.cmd install
   npm.cmd run dev
   ```

   Outside Windows, leave out `.cmd`. On Windows, plain `npm` fails in a PowerShell that does not allow scripts.

3. Open http://127.0.0.1:5600/ and log in with your administrator username and password.
   `venv\Scripts\python.exe manage.py createsuperuser`, from `backend/`, makes one. Add a facility under **Lists**, and
   then the health workers under **Staff**. They choose a password on the login page and log in with their phone number.

A change in `src/` shows in the browser as soon as the file is saved.

Health workers sign visits, notes and nutrition counselling as themselves. An administrator chooses the health worker in
the form.

Staff see the mothers of their own facility. **Mother from another facility**, on the page Mothers, opens one with her exact
number and a reason. HIV results are covered until someone presses **Show**.

Someone on the staff is logged out after 15 minutes without a touch, with a warning in the last minute. Mothers stay logged
in on their own phone. To see the calls to the backend while developing, use the browser's own tools (F12, Network).

**Codes by text message**, for mothers and for staff who choose a password: when `MNOTIFY_API_KEY` is set in `backend/.env`, asking for a code sends a real, paid text.
Leave it empty while testing, and the code is printed in the backend's terminal.

The website passes `/api/` on to the backend, so `DJANGO_CORS_ORIGINS` can stay empty. For a backend at another address,
set `BACKEND_URL`. This is for testing on this computer. For a real server, `npm.cmd run build` puts the finished website
in `dist/`. `deploy/Caddyfile` serves it with https and passes `/api/` on. See "Run it on a server" in `backend/README.md`.

| In `src/` | What it holds |
| --- | --- |
| `App.jsx` | The frame: which page is open, the menu, the dialog and the messages |
| `context.js` | `useApp`, what a component may ask of the app, and `useLoad`, which loads data for a page |
| `api.js` | Calls to the backend, and the login |
| `fields.js` | How the backend's fields are named, read and filled in |
| `previousCare.js` | What a new pregnancy takes over from the previous one |
| `pages/` | One file for each page |
| `components/records.jsx` | Tables and record cards, with their buttons |
| `components/RecordForm.jsx` | The form for any record. It comes from the backend's own field descriptions |
| `components/Form.jsx`, `Control.jsx` | The form itself with its errors, and the box for each kind of field |
| `pages/BookPage.jsx` | What a mother sees after her own login: her MCH Record Book, for reading only |
| `components/Dangers.jsx`, `VisitCalendar.jsx` | Her dangers and her visits on a calendar, in that book |
| `components/Alerts.jsx` | The danger alerts on a mother's page |
| `components/ObstetricHistory.jsx`, `PreviousPregnancyForm.jsx` | The obstetric history of one pregnancy and its forms |
| `components/ImportCare.jsx`, `Checklist.jsx`, `Counselling.jsx` | Importing earlier answers, the first-visit checklist and the counselling topics |
| `components/OpenElsewhere.jsx`, `Private.jsx` | Opening a mother from another facility, and the cover on HIV results |
| `idle.js`, `components/IdleLogout.jsx` | Logging out someone who has walked away |
