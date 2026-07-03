import os
from datetime import datetime, timezone

from flask import Flask, render_template, request, redirect, url_for, jsonify, session
from flask_sqlalchemy import SQLAlchemy
from flask_login import (
    LoginManager, UserMixin, login_user, logout_user,
    login_required, current_user
)
from flask_socketio import SocketIO, emit, join_room, leave_room
from werkzeug.security import generate_password_hash, check_password_hash

basedir = os.path.abspath(os.path.dirname(__file__))

app = Flask(__name__)
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'dev-secret-change-me')

# Use DATABASE_URL env var (set in Render) for production (Supabase PostgreSQL),
# fall back to local SQLite for development.
_db_url = os.environ.get('DATABASE_URL', f"sqlite:///{os.path.join(basedir, 'chat.db')}")
# SQLAlchemy requires 'postgresql://' but Render/Supabase supplies 'postgres://'
if _db_url.startswith('postgres://'):
    _db_url = _db_url.replace('postgres://', 'postgresql://', 1)
app.config['SQLALCHEMY_DATABASE_URI'] = _db_url
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = 'login'
# Use gevent async_mode for production (gunicorn + gevent-websocket on Render)
socketio = SocketIO(app, cors_allowed_origins="*", async_mode='gevent')

AVATAR_COLORS = ['#1db954', '#5865f2', '#eb459e', '#f2a900', '#00b7c2',
                  '#ff6b6b', '#845ef7', '#20c997', '#fd7e14', '#4dabf7']


def color_for(seed: str) -> str:
    return AVATAR_COLORS[sum(ord(c) for c in seed) % len(AVATAR_COLORS)]


# ---------------------------------------------------------------- Models ----

class User(db.Model, UserMixin):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    last_seen = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    def to_dict(self):
        return {
            'id': self.id,
            'username': self.username,
            'color': color_for(self.username),
            'initial': self.username[0].upper(),
        }


class Message(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    sender_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    receiver_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    content = db.Column(db.Text, nullable=False)
    timestamp = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    read = db.Column(db.Boolean, default=False)

    def to_dict(self):
        return {
            'id': self.id,
            'sender_id': self.sender_id,
            'receiver_id': self.receiver_id,
            'content': self.content,
            'timestamp': self.timestamp.isoformat(),
            'read': self.read,
        }


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


# in-memory map of user_id -> set of socket ids currently connected
online_users = {}


# --------------------------------------------------------------- Routes -----

@app.route('/')
@login_required
def index():
    return render_template('index.html', user=current_user.to_dict())


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        data = request.form
        user = User.query.filter_by(username=data.get('username', '').strip()).first()
        if user and check_password_hash(user.password_hash, data.get('password', '')):
            login_user(user)
            return redirect(url_for('index'))
        return render_template('login.html', error='Invalid username or password')
    return render_template('login.html')


@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        data = request.form
        username = data.get('username', '').strip()
        password = data.get('password', '')
        if not username or not password:
            return render_template('register.html', error='Username and password required')
        if User.query.filter_by(username=username).first():
            return render_template('register.html', error='Username already taken')
        user = User(username=username, password_hash=generate_password_hash(password))
        db.session.add(user)
        db.session.commit()
        login_user(user)
        return redirect(url_for('index'))
    return render_template('register.html')


@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('login'))


@app.route('/api/contacts')
@login_required
def api_contacts():
    users = User.query.filter(User.id != current_user.id).order_by(User.username).all()
    contacts = []
    for u in users:
        last_msg = Message.query.filter(
            ((Message.sender_id == current_user.id) & (Message.receiver_id == u.id)) |
            ((Message.sender_id == u.id) & (Message.receiver_id == current_user.id))
        ).order_by(Message.timestamp.desc()).first()
        unread = Message.query.filter_by(
            sender_id=u.id, receiver_id=current_user.id, read=False
        ).count()
        d = u.to_dict()
        d['online'] = u.id in online_users and len(online_users[u.id]) > 0
        d['last_message'] = last_msg.content if last_msg else None
        d['last_time'] = last_msg.timestamp.isoformat() if last_msg else None
        d['unread'] = unread
        contacts.append(d)
    contacts.sort(key=lambda c: c['last_time'] or '', reverse=True)
    return jsonify(contacts)


@app.route('/api/messages/<int:other_id>')
@login_required
def api_messages(other_id):
    msgs = Message.query.filter(
        ((Message.sender_id == current_user.id) & (Message.receiver_id == other_id)) |
        ((Message.sender_id == other_id) & (Message.receiver_id == current_user.id))
    ).order_by(Message.timestamp.asc()).all()

    # mark incoming messages as read
    Message.query.filter_by(sender_id=other_id, receiver_id=current_user.id, read=False) \
        .update({'read': True})
    db.session.commit()

    return jsonify([m.to_dict() for m in msgs])


# ------------------------------------------------------------- SocketIO -----

def room_name(a, b):
    return f"dm-{min(a, b)}-{max(a, b)}"


@socketio.on('connect')
def on_connect():
    if not current_user.is_authenticated:
        return False
    online_users.setdefault(current_user.id, set()).add(request.sid)
    join_room(f"user-{current_user.id}")
    emit('presence', {'user_id': current_user.id, 'online': True}, broadcast=True)


@socketio.on('disconnect')
def on_disconnect():
    if not current_user.is_authenticated:
        return
    sids = online_users.get(current_user.id, set())
    sids.discard(request.sid)
    if not sids:
        online_users.pop(current_user.id, None)
        user = db.session.get(User, current_user.id)
        if user:
            user.last_seen = datetime.now(timezone.utc)
            db.session.commit()
        emit('presence', {'user_id': current_user.id, 'online': False}, broadcast=True)


@socketio.on('send_message')
def on_send_message(data):
    if not current_user.is_authenticated:
        return
    receiver_id = int(data.get('receiver_id'))
    content = (data.get('content') or '').strip()
    if not content:
        return

    msg = Message(sender_id=current_user.id, receiver_id=receiver_id, content=content)
    db.session.add(msg)
    db.session.commit()

    payload = msg.to_dict()
    emit('new_message', payload, room=f"user-{receiver_id}")
    emit('new_message', payload, room=f"user-{current_user.id}")


@socketio.on('typing')
def on_typing(data):
    if not current_user.is_authenticated:
        return
    receiver_id = int(data.get('receiver_id'))
    emit('typing', {'user_id': current_user.id, 'is_typing': data.get('is_typing', False)},
         room=f"user-{receiver_id}")


with app.app_context():
    db.create_all()


if __name__ == '__main__':
    debug_mode = os.environ.get('FLASK_DEBUG', '0') == '1'
    socketio.run(app, host='0.0.0.0', port=5000, debug=debug_mode,
                 use_reloader=False, allow_unsafe_werkzeug=True)
