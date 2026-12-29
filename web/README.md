# Digital Antenatal test website

A basic website for trying out the backend. It needs Python and nothing else.

1. Start the backend in one terminal, from `backend/`:

   ```
   venv\Scripts\activate
   python manage.py runserver
   ```

2. Start the website in another, from `web/`:

   ```
   python serve.py
   ```

3. Open http://127.0.0.1:5600/ and log in with a staff username and password.
   `python manage.py createsuperuser` makes one. Add a facility and a health worker under **Lists** first.

To sign visits, notes and nutrition counselling, link the login to a health worker in the
[admin site](http://127.0.0.1:8000/admin/), or choose the health worker in the form as an administrator.

The bar at the bottom lists every API call with what was sent and answered. Passwords, tokens and codes are hidden there.

**Login for mothers:** when `MNOTIFY_API_KEY` is set in `backend/.env`, asking for a code sends a real, paid text.
Leave it empty while testing, and the code is printed in the backend's terminal.

`serve.py` passes `/api/` on to the backend, so `DJANGO_CORS_ORIGINS` can stay empty. It is for testing on this
computer, not for a real server.

| File | What it holds |
| --- | --- |
| `app.js` | The pages |
| `alerts.js` | The danger alerts on a mother's page |
| `history.js` | The obstetric history of one pregnancy and its form |
| `import.js` | What a new pregnancy takes over from the previous one |
| `ui.js` | Forms, tables and record cards. The forms come from the backend's own field descriptions |
| `api.js` | Calls to the backend, and the login |
| `serve.py` | The local web server |
