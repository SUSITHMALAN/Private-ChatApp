# NovaChat

A real-time WhatsApp-style chat web app: Flask + SQLite backend, WebSockets (Flask-SocketIO) for instant messaging, session-based auth.

## Features
- Register / login with hashed passwords (Flask-Login)
- Contact list = every other registered user, with search
- Live online/offline presence dots
- "Typing..." indicator
- Real-time message delivery over WebSockets, persisted to SQLite
- Unread message badges, last-message preview, date separators
- Dark WhatsApp-style UI (sidebar + chat window + bubbles)

## Setup

```bash
python3 -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

Then open **http://localhost:5000** in two different browsers (or one normal + one incognito window) to chat between two accounts.

The SQLite database (`chat.db`) is created automatically on first run in the project folder.

## Project structure
```
app.py                  Flask app, models, routes, SocketIO events
templates/
  login.html
  register.html
  index.html             Main chat UI
static/
  css/style.css
  js/chat.js              Frontend logic (SocketIO client, rendering)
requirements.txt
```

## Notes / next steps
- Currently uses SQLite for simplicity — swap `SQLALCHEMY_DATABASE_URI` for a Postgres/Supabase URL to deploy (e.g. on Render).
- For production, run behind gunicorn + eventlet/gevent instead of the Flask dev server, and set a real `SECRET_KEY` via environment variable.
- Easy additions: group chats, file/image attachments, message editing/deleting, read receipts (double-tick UI), push notifications.
