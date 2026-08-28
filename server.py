import os
import re
import time
import secrets
import sqlite3

from flask import (
    Flask,
    jsonify,
    request,
    send_from_directory,
    session
)
from flask_socketio import SocketIO, emit, join_room, leave_room
from werkzeug.security import generate_password_hash, check_password_hash


# ============================================================
# CONFIG
# ============================================================

BASE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(BASE, "discord_clone.db")

SECRET_KEY = os.environ.get(
    "DISCORD_CLONE_SECRET",
    secrets.token_hex(32)
)

app = Flask(
    __name__,
    static_folder=".",
    static_url_path=""
)

app.config["SECRET_KEY"] = SECRET_KEY
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

socketio = SocketIO(
    app,
    cors_allowed_origins="*",
    async_mode="threading"
)


# ============================================================
# DATABASE
# ============================================================

def db():
    connection = sqlite3.connect(DB, timeout=15)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def init_db():
    c = db()

    c.executescript("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT NOT NULL UNIQUE COLLATE NOCASE,
        password_hash TEXT NOT NULL,
        avatar TEXT NOT NULL DEFAULT '',
        bio TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT 'online',
        created_at REAL NOT NULL
    );

    CREATE TABLE IF NOT EXISTS servers (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        icon TEXT NOT NULL DEFAULT '',
        owner_id INTEGER NOT NULL,
        invite_code TEXT NOT NULL UNIQUE,
        created_at REAL NOT NULL,
        FOREIGN KEY(owner_id) REFERENCES users(id) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS server_members (
        server_id INTEGER NOT NULL,
        user_id INTEGER NOT NULL,
        joined_at REAL NOT NULL,
        PRIMARY KEY(server_id, user_id),
        FOREIGN KEY(server_id) REFERENCES servers(id) ON DELETE CASCADE,
        FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS channels (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        server_id INTEGER NOT NULL,
        name TEXT NOT NULL,
        type TEXT NOT NULL DEFAULT 'text',
        created_at REAL NOT NULL,
        FOREIGN KEY(server_id) REFERENCES servers(id) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        channel TEXT NOT NULL,
        username TEXT NOT NULL,
        avatar TEXT NOT NULL DEFAULT '',
        content TEXT NOT NULL,
        created_at REAL NOT NULL,
        edited_at REAL
    );

    CREATE TABLE IF NOT EXISTS reactions (
        message_id INTEGER NOT NULL,
        username TEXT NOT NULL,
        emoji TEXT NOT NULL,
        PRIMARY KEY(message_id, username, emoji),
        FOREIGN KEY(message_id) REFERENCES messages(id) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS friendships (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        requester_id INTEGER NOT NULL,
        receiver_id INTEGER NOT NULL,
        status TEXT NOT NULL DEFAULT 'pending',
        created_at REAL NOT NULL,
        UNIQUE(requester_id, receiver_id),
        FOREIGN KEY(requester_id) REFERENCES users(id) ON DELETE CASCADE,
        FOREIGN KEY(receiver_id) REFERENCES users(id) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS sessions (
        token TEXT PRIMARY KEY,
        user_id INTEGER NOT NULL,
        created_at REAL NOT NULL,
        FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
    );
    """)

    c.commit()

    # Default demo server is created only if the database has no servers.
    row = c.execute(
        "SELECT id FROM servers LIMIT 1"
    ).fetchone()

    if not row:
        owner = c.execute(
            "SELECT id FROM users ORDER BY id LIMIT 1"
        ).fetchone()

        # No default server until somebody has an account.
        if owner:
            create_server_db(
                c,
                owner["id"],
                "My Server",
                ""
            )

    c.commit()
    c.close()


init_db()


# ============================================================
# HELPERS
# ============================================================

def clean_username(value):
    value = str(value or "").strip()

    value = re.sub(
        r"[^a-zA-Z0-9_.\- ]",
        "",
        value
    )

    value = value[:32].strip()

    return value


def clean_text(value, limit=2000):
    return (
        str(value or "")
        .replace("\x00", "")
        .strip()
        [:limit]
    )


def clean_server_name(value):
    value = clean_text(value, 100)

    if not value:
        value = "My Server"

    return value


def current_user():
    token = session.get("token")

    if not token:
        return None

    c = db()

    row = c.execute("""
        SELECT users.*
        FROM sessions
        JOIN users ON users.id = sessions.user_id
        WHERE sessions.token=?
    """, (token,)).fetchone()

    c.close()

    return dict(row) if row else None


def user_by_username(username):
    username = clean_username(username)

    c = db()

    row = c.execute(
        "SELECT * FROM users WHERE username=? COLLATE NOCASE",
        (username,)
    ).fetchone()

    c.close()

    return dict(row) if row else None


def public_user(row):
    if not row:
        return None

    return {
        "id": row["id"],
        "username": row["username"],
        "avatar": row["avatar"],
        "bio": row["bio"],
        "status": row["status"]
    }


def create_server_db(c, owner_id, name, icon=""):
    invite = secrets.token_urlsafe(8)

    cur = c.execute("""
        INSERT INTO servers
        (name, icon, owner_id, invite_code, created_at)
        VALUES (?, ?, ?, ?, ?)
    """, (
        name,
        icon[:500],
        owner_id,
        invite,
        time.time()
    ))

    server_id = cur.lastrowid

    c.execute("""
        INSERT INTO server_members
        (server_id, user_id, joined_at)
        VALUES (?, ?, ?)
    """, (
        server_id,
        owner_id,
        time.time()
    ))

    c.execute("""
        INSERT INTO channels
        (server_id, name, type, created_at)
        VALUES (?, ?, 'text', ?)
    """, (
        server_id,
        "general",
        time.time()
    ))

    return server_id, invite


def user_is_member(user_id, server_id):
    c = db()

    row = c.execute("""
        SELECT 1
        FROM server_members
        WHERE user_id=? AND server_id=?
    """, (
        user_id,
        server_id
    )).fetchone()

    c.close()

    return bool(row)


def online_users():
    return sorted(
        set(connected.values()),
        key=lambda x: x.lower()
    )


# ============================================================
# CONNECTION STATE
# ============================================================

connected = {}
user_sids = {}


# ============================================================
# WEB PAGES
# ============================================================

@app.get("/")
def index():
    return send_from_directory(BASE, "index.html")


@app.get("/health")
def health():
    return jsonify({
        "ok": True,
        "service": "discord-clone",
        "time": time.time()
    })


# ============================================================
# AUTH
# ============================================================

@app.post("/api/register")
def register():
    data = request.get_json(silent=True) or {}

    username = clean_username(data.get("username"))
    password = str(data.get("password") or "")

    if len(username) < 2:
        return jsonify({
            "ok": False,
            "error": "Username must be at least 2 characters."
        }), 400

    if len(password) < 6:
        return jsonify({
            "ok": False,
            "error": "Password must be at least 6 characters."
        }), 400

    c = db()

    existing = c.execute(
        "SELECT id FROM users WHERE username=? COLLATE NOCASE",
        (username,)
    ).fetchone()

    if existing:
        c.close()

        return jsonify({
            "ok": False,
            "error": "That username is already taken."
        }), 409

    password_hash = generate_password_hash(password)

    cur = c.execute("""
        INSERT INTO users
        (username, password_hash, avatar, bio, status, created_at)
        VALUES (?, ?, '', '', 'online', ?)
    """, (
        username,
        password_hash,
        time.time()
    ))

    user_id = cur.lastrowid

    token = secrets.token_urlsafe(48)

    c.execute("""
        INSERT INTO sessions(token, user_id, created_at)
        VALUES (?, ?, ?)
    """, (
        token,
        user_id,
        time.time()
    ))

    # Automatically create a server for the first account.
    server_id = None

    count = c.execute(
        "SELECT COUNT(*) n FROM servers"
    ).fetchone()["n"]

    if count == 0:
        server_id, invite = create_server_db(
            c,
            user_id,
            "My Server"
        )

    c.commit()

    user = c.execute(
        "SELECT * FROM users WHERE id=?",
        (user_id,)
    ).fetchone()

    c.close()

    session["token"] = token

    return jsonify({
        "ok": True,
        "token": token,
        "user": public_user(user),
        "server_id": server_id
    })


@app.post("/api/login")
def login():
    data = request.get_json(silent=True) or {}

    username = clean_username(data.get("username"))
    password = str(data.get("password") or "")

    c = db()

    user = c.execute(
        "SELECT * FROM users WHERE username=? COLLATE NOCASE",
        (username,)
    ).fetchone()

    if not user or not check_password_hash(
        user["password_hash"],
        password
    ):
        c.close()

        return jsonify({
            "ok": False,
            "error": "Invalid username or password."
        }), 401

    token = secrets.token_urlsafe(48)

    c.execute("""
        INSERT INTO sessions(token, user_id, created_at)
        VALUES (?, ?, ?)
    """, (
        token,
        user["id"],
        time.time()
    ))

    c.execute(
        "UPDATE users SET status='online' WHERE id=?",
        (user["id"],)
    )

    c.commit()
    c.close()

    session["token"] = token

    return jsonify({
        "ok": True,
        "token": token,
        "user": public_user(user)
    })


@app.post("/api/logout")
def logout():
    token = session.get("token")

    if token:
        c = db()

        row = c.execute(
            "SELECT user_id FROM sessions WHERE token=?",
            (token,)
        ).fetchone()

        if row:
            c.execute(
                "UPDATE users SET status='offline' WHERE id=?",
                (row["user_id"],)
            )

        c.execute(
            "DELETE FROM sessions WHERE token=?",
            (token,)
        )

        c.commit()
        c.close()

    session.clear()

    return jsonify({"ok": True})


@app.get("/api/me")
def me():
    user = current_user()

    if not user:
        return jsonify({
            "ok": False,
            "error": "Not logged in."
        }), 401

    return jsonify({
        "ok": True,
        "user": public_user(user)
    })


# ============================================================
# PROFILE
# ============================================================

@app.patch("/api/profile")
def update_profile():
    user = current_user()

    if not user:
        return jsonify({
            "ok": False,
            "error": "Not logged in."
        }), 401

    data = request.get_json(silent=True) or {}

    username = clean_username(
        data.get("username", user["username"])
    )

    avatar = str(
        data.get("avatar", user["avatar"])
        or ""
    )[:500]

    bio = clean_text(
        data.get("bio", user["bio"]),
        190
    )

    status = clean_text(
        data.get("status", user["status"]),
        32
    )

    allowed_statuses = {
        "online",
        "idle",
        "dnd",
        "offline"
    }

    if status not in allowed_statuses:
        status = "online"

    if len(username) < 2:
        return jsonify({
            "ok": False,
            "error": "Username is too short."
        }), 400

    c = db()

    duplicate = c.execute("""
        SELECT id
        FROM users
        WHERE username=? COLLATE NOCASE
        AND id != ?
    """, (
        username,
        user["id"]
    )).fetchone()

    if duplicate:
        c.close()

        return jsonify({
            "ok": False,
            "error": "Username is already taken."
        }), 409

    c.execute("""
        UPDATE users
        SET username=?, avatar=?, bio=?, status=?
        WHERE id=?
    """, (
        username,
        avatar,
        bio,
        status,
        user["id"]
    ))

    c.commit()

    updated = c.execute(
        "SELECT * FROM users WHERE id=?",
        (user["id"],)
    ).fetchone()

    c.close()

    # Update active Socket.IO identity.
    for sid, old_name in list(connected.items()):
        if old_name.lower() == user["username"].lower():
            connected[sid] = username

    user_sids.pop(user["username"], None)
    user_sids[username] = next(
        (
            sid for sid, name in connected.items()
            if name.lower() == username.lower()
        ),
        None
    )

    socketio.emit(
        "profile_updated",
        {"user": public_user(updated)}
    )

    return jsonify({
        "ok": True,
        "user": public_user(updated)
    })


@app.get("/api/users/<username>")
def get_user(username):
    user = user_by_username(username)

    if not user:
        return jsonify({
            "ok": False,
            "error": "User not found."
        }), 404

    return jsonify({
        "ok": True,
        "user": public_user(user),
        "online": user["username"] in online_users()
    })


@app.get("/api/users")
def search_users():
    q = clean_text(
        request.args.get("q"),
        32
    )

    c = db()

    if q:
        rows = c.execute("""
            SELECT *
            FROM users
            WHERE username LIKE ?
            ORDER BY username
            LIMIT 50
        """, (
            f"%{q}%",
        )).fetchall()
    else:
        rows = c.execute("""
            SELECT *
            FROM users
            ORDER BY username
            LIMIT 50
        """).fetchall()

    c.close()

    return jsonify({
        "ok": True,
        "users": [
            public_user(row)
            for row in rows
        ]
    })


# ============================================================
# SERVERS
# ============================================================

@app.get("/api/servers")
def get_servers():
    user = current_user()

    if not user:
        return jsonify({
            "ok": False,
            "error": "Not logged in."
        }), 401

    c = db()

    rows = c.execute("""
        SELECT
            servers.*,
            users.username AS owner_username
        FROM servers
        JOIN server_members
            ON server_members.server_id=servers.id
        JOIN users
            ON users.id=servers.owner_id
        WHERE server_members.user_id=?
        ORDER BY servers.id
    """, (
        user["id"],
    )).fetchall()

    c.close()

    return jsonify({
        "ok": True,
        "servers": [
            {
                "id": r["id"],
                "name": r["name"],
                "icon": r["icon"],
                "owner_id": r["owner_id"],
                "owner_username": r["owner_username"],
                "invite_code": r["invite_code"]
            }
            for r in rows
        ]
    })


@app.post("/api/servers")
def create_server():
    user = current_user()

    if not user:
        return jsonify({
            "ok": False,
            "error": "Not logged in."
        }), 401

    data = request.get_json(silent=True) or {}

    name = clean_server_name(data.get("name"))
    icon = str(data.get("icon") or "")[:500]

    c = db()

    server_id, invite = create_server_db(
        c,
        user["id"],
        name,
        icon
    )

    c.commit()

    server = c.execute(
        "SELECT * FROM servers WHERE id=?",
        (server_id,)
    ).fetchone()

    c.close()

    return jsonify({
        "ok": True,
        "server": dict(server)
    }), 201


@app.post("/api/servers/join")
def join_server():
    user = current_user()

    if not user:
        return jsonify({
            "ok": False,
            "error": "Not logged in."
        }), 401

    data = request.get_json(silent=True) or {}

    invite = clean_text(
        data.get("invite_code"),
        100
    )

    c = db()

    server = c.execute("""
        SELECT *
        FROM servers
        WHERE invite_code=?
    """, (
        invite,
    )).fetchone()

    if not server:
        c.close()

        return jsonify({
            "ok": False,
            "error": "Invalid invite."
        }), 404

    existing = c.execute("""
        SELECT 1
        FROM server_members
        WHERE server_id=? AND user_id=?
    """, (
        server["id"],
        user["id"]
    )).fetchone()

    if not existing:
        c.execute("""
            INSERT INTO server_members
            (server_id, user_id, joined_at)
            VALUES (?, ?, ?)
        """, (
            server["id"],
            user["id"],
            time.time()
        ))

    c.commit()
    c.close()

    socketio.emit(
        "server_member_joined",
        {
            "server_id": server["id"],
            "username": user["username"]
        },
        room=f"server_{server['id']}"
    )

    return jsonify({
        "ok": True,
        "server": dict(server)
    })


@app.get("/api/servers/<int:server_id>")
def get_server(server_id):
    user = current_user()

    if not user:
        return jsonify({
            "ok": False,
            "error": "Not logged in."
        }), 401

    if not user_is_member(user["id"], server_id):
        return jsonify({
            "ok": False,
            "error": "You are not a member of this server."
        }), 403

    c = db()

    server = c.execute(
        "SELECT * FROM servers WHERE id=?",
        (server_id,)
    ).fetchone()

    channels = c.execute("""
        SELECT *
        FROM channels
        WHERE server_id=?
        ORDER BY id
    """, (
        server_id,
    )).fetchall()

    members = c.execute("""
        SELECT users.*
        FROM users
        JOIN server_members
            ON server_members.user_id=users.id
        WHERE server_members.server_id=?
        ORDER BY users.username
    """, (
        server_id,
    )).fetchall()

    c.close()

    return jsonify({
        "ok": True,
        "server": dict(server),
        "channels": [dict(x) for x in channels],
        "members": [
            public_user(x)
            for x in members
        ]
    })


@app.post("/api/servers/<int:server_id>/channels")
def create_channel(server_id):
    user = current_user()

    if not user:
        return jsonify({
            "ok": False,
            "error": "Not logged in."
        }), 401

    c = db()

    server = c.execute(
        "SELECT * FROM servers WHERE id=?",
        (server_id,)
    ).fetchone()

    if not server:
        c.close()

        return jsonify({
            "ok": False,
            "error": "Server not found."
        }), 404

    if server["owner_id"] != user["id"]:
        c.close()

        return jsonify({
            "ok": False,
            "error": "Only the server owner can create channels."
        }), 403

    data = request.get_json(silent=True) or {}

    name = clean_text(
        data.get("name"),
        50
    ).lower()

    name = re.sub(
        r"[^a-z0-9\-]",
        "-",
        name
    ).strip("-")

    channel_type = data.get("type", "text")

    if channel_type not in ("text", "voice"):
        channel_type = "text"

    if not name:
        c.close()

        return jsonify({
            "ok": False,
            "error": "Channel name is required."
        }), 400

    cur = c.execute("""
        INSERT INTO channels
        (server_id, name, type, created_at)
        VALUES (?, ?, ?, ?)
    """, (
        server_id,
        name,
        channel_type,
        time.time()
    ))

    channel_id = cur.lastrowid

    c.commit()

    channel = c.execute(
        "SELECT * FROM channels WHERE id=?",
        (channel_id,)
    ).fetchone()

    c.close()

    socketio.emit(
        "channel_created",
        {"channel": dict(channel)},
        room=f"server_{server_id}"
    )

    return jsonify({
        "ok": True,
        "channel": dict(channel)
    }), 201


# ============================================================
# FRIENDS
# ============================================================

@app.get("/api/friends")
def friends():
    user = current_user()

    if not user:
        return jsonify({
            "ok": False,
            "error": "Not logged in."
        }), 401

    c = db()

    rows = c.execute("""
        SELECT
            friendships.*,
            requester.username AS requester_username,
            requester.avatar AS requester_avatar,
            requester.bio AS requester_bio,
            requester.status AS requester_status,
            receiver.username AS receiver_username,
            receiver.avatar AS receiver_avatar,
            receiver.bio AS receiver_bio,
            receiver.status AS receiver_status
        FROM friendships
        JOIN users requester
            ON requester.id=friendships.requester_id
        JOIN users receiver
            ON receiver.id=friendships.receiver_id
        WHERE requester_id=? OR receiver_id=?
        ORDER BY friendships.created_at DESC
    """, (
        user["id"],
        user["id"]
    )).fetchall()

    c.close()

    result = []

    for r in rows:
        if r["requester_id"] == user["id"]:
            other = {
                "id": r["receiver_id"],
                "username": r["receiver_username"],
                "avatar": r["receiver_avatar"],
                "bio": r["receiver_bio"],
                "status": r["receiver_status"]
            }
        else:
            other = {
                "id": r["requester_id"],
                "username": r["requester_username"],
                "avatar": r["requester_avatar"],
                "bio": r["requester_bio"],
                "status": r["requester_status"]
            }

        result.append({
            "id": r["id"],
            "status": r["status"],
            "other": other
        })

    return jsonify({
        "ok": True,
        "friends": result
    })


@app.post("/api/friends/request")
def friend_request():
    user = current_user()

    if not user:
        return jsonify({
            "ok": False,
            "error": "Not logged in."
        }), 401

    data = request.get_json(silent=True) or {}

    target_name = clean_username(
        data.get("username")
    )

    target = user_by_username(target_name)

    if not target:
        return jsonify({
            "ok": False,
            "error": "User not found."
        }), 404

    if target["id"] == user["id"]:
        return jsonify({
            "ok": False,
            "error": "You cannot add yourself."
        }), 400

    c = db()

    existing = c.execute("""
        SELECT *
        FROM friendships
        WHERE
        (requester_id=? AND receiver_id=?)
        OR
        (requester_id=? AND receiver_id=?)
    """, (
        user["id"],
        target["id"],
        target["id"],
        user["id"]
    )).fetchone()

    if existing:
        c.close()

        return jsonify({
            "ok": False,
            "error": "Friend request already exists."
        }), 409

    c.execute("""
        INSERT INTO friendships
        (requester_id, receiver_id, status, created_at)
        VALUES (?, ?, 'pending', ?)
    """, (
        user["id"],
        target["id"],
        time.time()
    ))

    c.commit()
    c.close()

    target_sid = user_sids.get(target["username"])

    if target_sid:
        socketio.emit(
            "friend_request",
            {
                "from": public_user(user)
            },
            to=target_sid
        )

    return jsonify({
        "ok": True
    }), 201


@app.post("/api/friends/respond")
def respond_friend():
    user = current_user()

    if not user:
        return jsonify({
            "ok": False,
            "error": "Not logged in."
        }), 401

    data = request.get_json(silent=True) or {}

    request_id_value = data.get("request_id")
    action = data.get("action")

    if action not in ("accept", "decline"):
        return jsonify({
            "ok": False,
            "error": "Action must be accept or decline."
        }), 400

    c = db()

    friendship = c.execute("""
        SELECT *
        FROM friendships
        WHERE id=?
        AND receiver_id=?
        AND status='pending'
    """, (
        request_id_value,
        user["id"]
    )).fetchone()

    if not friendship:
        c.close()

        return jsonify({
            "ok": False,
            "error": "Friend request not found."
        }), 404

    if action == "accept":
        c.execute("""
            UPDATE friendships
            SET status='accepted'
            WHERE id=?
        """, (
            request_id_value,
        ))

        new_status = "accepted"

    else:
        c.execute(
            "DELETE FROM friendships WHERE id=?",
            (request_id_value,)
        )

        new_status = "declined"

    c.commit()
    c.close()

    sender_sid = None

    c = db()

    sender = c.execute(
        "SELECT * FROM users WHERE id=?",
        (friendship["requester_id"],)
    ).fetchone()

    c.close()

    if sender:
        sender_sid = user_sids.get(
            sender["username"]
        )

    if sender_sid:
        socketio.emit(
            "friend_response",
            {
                "username": user["username"],
                "status": new_status
            },
            to=sender_sid
        )

    return jsonify({
        "ok": True,
        "status": new_status
    })


# ============================================================
# MESSAGES
# ============================================================

def get_messages(channel, limit=100):
    c = db()

    rows = c.execute("""
        SELECT *
        FROM messages
        WHERE channel=?
        ORDER BY id DESC
        LIMIT ?
    """, (
        channel,
        limit
    )).fetchall()

    c.close()

    return [
        dict(r)
        for r in reversed(rows)
    ]


@app.get("/api/messages/<path:channel>")
def api_messages(channel):
    user = current_user()

    if not user:
        return jsonify({
            "ok": False,
            "error": "Not logged in."
        }), 401

    return jsonify({
        "ok": True,
        "messages": get_messages(channel)
    })


# ============================================================
# SOCKET.IO
# ============================================================

@socketio.on("connect")
def connected_event():
    emit(
        "connected",
        {"ok": True}
    )


@socketio.on("identify")
def identify(data):
    data = data or {}

    username = clean_username(
        data.get("username")
    )

    avatar = str(
        data.get("avatar") or ""
    )[:500]

    if not username:
        username = "Anonymous"

    from flask import request as flask_request

    sid = flask_request.sid

    old = connected.get(sid)

    if old:
        user_sids.pop(old, None)

    connected[sid] = username
    user_sids[username] = sid

    c = db()

    c.execute("""
        INSERT INTO users
        (username, password_hash, avatar, bio, status, created_at)
        VALUES (?, ?, ?, '', 'online', ?)
        ON CONFLICT(username)
        DO UPDATE SET
            avatar=excluded.avatar,
            status='online'
    """, (
        username,
        generate_password_hash(
            secrets.token_urlsafe(16)
        ),
        avatar,
        time.time()
    ))

    c.commit()
    c.close()

    emit(
        "presence",
        {"users": online_users()},
        broadcast=True
    )


@socketio.on("load_channel")
def load_channel(data):
    data = data or {}

    channel = clean_text(
        data.get("channel"),
        100
    ).lower()

    if not channel:
        channel = "general"

    join_room(channel)

    emit(
        "channel_history",
        {
            "channel": channel,
            "messages": get_messages(channel)
        }
    )


@socketio.on("send_message")
def send_message(data):
    data = data or {}

    channel = clean_text(
        data.get("channel"),
        100
    ).lower()

    username = clean_username(
        data.get("username")
    )

    avatar = str(
        data.get("avatar") or ""
    )[:500]

    content = clean_text(
        data.get("content"),
        2000
    )

    if not channel or not content:
        return

    now = time.time()

    c = db()

    cur = c.execute("""
        INSERT INTO messages
        (channel, username, avatar, content, created_at)
        VALUES (?, ?, ?, ?, ?)
    """, (
        channel,
        username,
        avatar,
        content,
        now
    ))

    mid = cur.lastrowid

    c.execute("""
        INSERT INTO users
        (username, password_hash, avatar, created_at)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(username)
        DO UPDATE SET avatar=excluded.avatar
    """, (
        username,
        generate_password_hash(
            secrets.token_urlsafe(12)
        ),
        avatar,
        now
    ))

    c.commit()
    c.close()

    message = {
        "id": mid,
        "channel": channel,
        "username": username,
        "avatar": avatar,
        "content": content,
        "created_at": now
    }

    emit(
        "message",
        message,
        to=channel
    )


@socketio.on("typing")
def typing(data):
    data = data or {}

    channel = clean_text(
        data.get("channel"),
        100
    )

    username = clean_username(
        data.get("username")
    )

    emit(
        "typing",
        {
            "username": username,
            "typing": bool(
                data.get("typing")
            )
        },
        to=channel,
        include_self=False
    )


@socketio.on("reaction")
def reaction(data):
    data = data or {}

    try:
        message_id = int(
            data.get("message_id")
        )
    except (TypeError, ValueError):
        return

    emoji = str(
        data.get("emoji") or ""
    )[:8]

    username = clean_username(
        data.get("username")
    )

    if not emoji or not username:
        return

    c = db()

    try:
        c.execute("""
            INSERT INTO reactions
            (message_id, username, emoji)
            VALUES (?, ?, ?)
        """, (
            message_id,
            username,
            emoji
        ))

    except sqlite3.IntegrityError:
        c.execute("""
            DELETE FROM reactions
            WHERE message_id=?
            AND username=?
            AND emoji=?
        """, (
            message_id,
            username,
            emoji
        ))

    rows = c.execute("""
        SELECT emoji, COUNT(*) AS n
        FROM reactions
        WHERE message_id=?
        GROUP BY emoji
    """, (
        message_id,
    )).fetchall()

    c.commit()
    c.close()

    socketio.emit(
        "reaction_update",
        {
            "message_id": message_id,
            "reactions": [
                dict(r)
                for r in rows
            ]
        }
    )


# ============================================================
# WEBRTC VOICE CALL SIGNALING
# ============================================================

@socketio.on("call_user")
def call_user(data):
    data = data or {}

    target_name = clean_username(
        data.get("target")
    )

    target = user_sids.get(target_name)

    if target:
        emit(
            "incoming_call",
            data,
            to=target
        )
    else:
        emit(
            "call_error",
            {
                "error": "That user is offline."
            }
        )


@socketio.on("call_accept")
def call_accept(data):
    data = data or {}

    target_name = clean_username(
        data.get("target")
    )

    target = user_sids.get(target_name)

    if target:
        emit(
            "call_accepted",
            data,
            to=target
        )


@socketio.on("call_signal")
def call_signal(data):
    data = data or {}

    target_name = clean_username(
        data.get("target")
    )

    target = user_sids.get(target_name)

    if target:
        emit(
            "call_signal",
            data,
            to=target
        )


@socketio.on("call_end")
def call_end(data):
    data = data or {}

    target_name = clean_username(
        data.get("target")
    )

    target = user_sids.get(target_name)

    if target:
        emit(
            "call_ended",
            data,
            to=target
        )


# ============================================================
# DISCONNECT
# ============================================================

@socketio.on("disconnect")
def disconnected_event():
    from flask import request as flask_request

    sid = flask_request.sid

    name = connected.pop(
        sid,
        None
    )

    if name and user_sids.get(name) == sid:
        user_sids.pop(
            name,
            None
        )

    # Mark offline only if this was their last connection.
    if name and name not in connected.values():
        c = db()

        c.execute("""
            UPDATE users
            SET status='offline'
            WHERE username=? COLLATE NOCASE
        """, (
            name,
        ))

        c.commit()
        c.close()

    emit(
        "presence",
        {
            "users": online_users()
        },
        broadcast=True
    )


# ============================================================
# START
# ============================================================

if __name__ == "__main__":
    print("")
    print("======================================")
    print("       DISCORD CLONE BACKEND")
    print("======================================")
    print("")
    print("Database:", DB)
    print("Server:   http://127.0.0.1:5000")
    print("")
    print("Features:")
    print(" - Accounts")
    print(" - Login / Logout")
    print(" - Profiles")
    print(" - Servers")
    print(" - Channels")
    print(" - Friends")
    print(" - DMs")
    print(" - Persistent messages")
    print(" - Reactions")
    print(" - Presence")
    print(" - Voice call signaling")
    print("")
    print("======================================")
    print("")

    socketio.run(
        app,
        host="0.0.0.0",
        port=5000,
        allow_unsafe_werkzeug=True
    )
