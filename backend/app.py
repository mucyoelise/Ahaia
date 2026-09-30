from flask import Flask, request, jsonify
from flask_cors import CORS
import sqlite3
import random
import os
from functools import wraps
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired
from werkzeug.security import generate_password_hash, check_password_hash

MASTERY_DECAY = 0.8
MASTERY_IMPROVING_THRESHOLD = 0.5
MASTERY_THRESHOLD = 0.8
MASTERED_ATTEMPT_COUNT = 5
MASTERY_ATTEMPT_LIMIT = 10

app = Flask(__name__)
CORS(app)
SECRET_KEY = os.environ.get("SECRET_KEY", "dev-secret-key")
DB_PATH = os.environ.get("DB_PATH", os.path.join(os.path.dirname(__file__), "quiz_app.db"))
token_serializer = URLSafeTimedSerializer(SECRET_KEY)


# Database setup
def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    # Create tables if they don't exist
    c.execute(
        """
    CREATE TABLE IF NOT EXISTS topics (
        id INTEGER PRIMARY KEY,
        name TEXT UNIQUE NOT NULL
    )
    """
    )

    c.execute(
        """
    CREATE TABLE IF NOT EXISTS questions (
        id INTEGER PRIMARY KEY,
        text TEXT NOT NULL,
        topic_id INTEGER,
        image_path TEXT,
        lecture_reference TEXT,
        FOREIGN KEY (topic_id) REFERENCES topics (id)
    )
    """
    )

    c.execute(
        """
    CREATE TABLE IF NOT EXISTS options (
        id INTEGER PRIMARY KEY,
        question_id INTEGER NOT NULL,
        text TEXT NOT NULL,
        is_correct BOOLEAN NOT NULL,
        explanation TEXT,
        FOREIGN KEY (question_id) REFERENCES questions (id)
    )
    """
    )

    c.execute(
        """
    CREATE TABLE IF NOT EXISTS user_stats (
        id INTEGER PRIMARY KEY,
        question_id INTEGER NOT NULL,
        correct_attempts INTEGER DEFAULT 0,
        incorrect_attempts INTEGER DEFAULT 0,
        last_attempt_date TEXT,
        FOREIGN KEY (question_id) REFERENCES questions (id)
    )
    """
    )

    c.execute(
        """
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY,
        email TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    )
    """
    )

    c.execute(
        """
    CREATE TABLE IF NOT EXISTS attempts (
        id INTEGER PRIMARY KEY,
        user_id INTEGER NOT NULL,
        question_id INTEGER NOT NULL,
        selected_option_id INTEGER NOT NULL,
        is_correct BOOLEAN NOT NULL,
        time_spent_ms INTEGER NOT NULL,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (user_id) REFERENCES users (id),
        FOREIGN KEY (question_id) REFERENCES questions (id),
        FOREIGN KEY (selected_option_id) REFERENCES options (id)
    )
    """
    )
    c.execute("CREATE INDEX IF NOT EXISTS idx_attempts_user_question ON attempts (user_id, question_id)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_attempts_user_created ON attempts (user_id, created_at)")

    conn.commit()
    conn.close()


init_db()


def get_token_user():
    header = request.headers.get("Authorization", "")
    if not header.startswith("Bearer "):
        return None
    try:
        data = token_serializer.loads(header[7:], max_age=60 * 60 * 24 * 30)
    except (BadSignature, SignatureExpired):
        return None
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    user = conn.execute("SELECT id, email, created_at FROM users WHERE id = ?", (data.get("user_id"),)).fetchone()
    conn.close()
    return dict(user) if user else None


def require_user(function):
    @wraps(function)
    def wrapped(*args, **kwargs):
        user = get_token_user()
        if not user:
            return jsonify({"error": "Authentication required"}), 401
        return function(user, *args, **kwargs)
    return wrapped


def compute_mastery(user_id):
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        """
        SELECT a.id, a.is_correct, a.created_at, q.topic_id, t.name as topic_name
        FROM attempts a
        JOIN questions q ON a.question_id = q.id
        LEFT JOIN topics t ON q.topic_id = t.id
        WHERE a.user_id = ?
        ORDER BY a.created_at DESC, a.id DESC
        """,
        (user_id,),
    ).fetchall()
    topics = {
        row["id"]: {
            "topic_id": row["id"],
            "name": row["name"],
            "attempts": [],
        }
        for row in conn.execute("SELECT id, name FROM topics").fetchall()
    }
    conn.close()

    for row in rows:
        topic = topics.setdefault(
            row["topic_id"],
            {"topic_id": row["topic_id"], "name": "Uncategorized", "attempts": []},
        )
        topic["attempts"].append(row)

    result = []
    for topic in topics.values():
        attempts = topic["attempts"]
        attempt_count = len(attempts)
        correct_count = sum(row["is_correct"] for row in attempts)
        mastery = None
        last_attempt_at = None
        status = "not_started"
        if attempts:
            recent_attempts = attempts[:MASTERY_ATTEMPT_LIMIT]
            weighted_correct = sum(
                (MASTERY_DECAY ** index) * row["is_correct"]
                for index, row in enumerate(recent_attempts)
            )
            weight_total = sum(MASTERY_DECAY ** index for index in range(len(recent_attempts)))
            mastery = weighted_correct / weight_total
            last_attempt_at = attempts[0]["created_at"]
            if mastery >= MASTERY_THRESHOLD and attempt_count >= MASTERED_ATTEMPT_COUNT:
                status = "mastered"
            elif mastery >= MASTERY_IMPROVING_THRESHOLD:
                status = "improving"
            else:
                status = "learning"

        result.append({
            "topic_id": topic["topic_id"],
            "name": topic["name"],
            "mastery": mastery,
            "status": status,
            "attempt_count": attempt_count,
            "correct_count": correct_count,
            "last_attempt_at": last_attempt_at,
        })

    status_order = {"learning": 0, "improving": 1, "mastered": 2, "not_started": 3}
    return sorted(result, key=lambda topic: (
        status_order[topic["status"]],
        topic["mastery"] if topic["mastery"] is not None else 0,
    ))


@app.route("/auth/register", methods=["POST"])
def register():
    data = request.json or {}
    email = data.get("email", "").strip().lower()
    password = data.get("password", "")
    if not email or not password:
        return jsonify({"error": "Email and password are required"}), 400

    conn = sqlite3.connect(DB_PATH)
    try:
        cursor = conn.execute(
            "INSERT INTO users (email, password_hash) VALUES (?, ?)",
            (email, generate_password_hash(password)),
        )
        conn.commit()
        user_id = cursor.lastrowid
        created_at = conn.execute("SELECT created_at FROM users WHERE id = ?", (user_id,)).fetchone()[0]
    except sqlite3.IntegrityError:
        conn.close()
        return jsonify({"error": "Email already registered"}), 400
    conn.close()
    return jsonify({
        "token": token_serializer.dumps({"user_id": user_id}),
        "user": {"id": user_id, "email": email, "created_at": created_at},
    }), 201


@app.route("/auth/login", methods=["POST"])
def login():
    data = request.json or {}
    conn = sqlite3.connect(DB_PATH)
    user = conn.execute("SELECT * FROM users WHERE email = ?", (data.get("email", "").strip().lower(),)).fetchone()
    conn.close()
    if not user or not check_password_hash(user[2], data.get("password", "")):
        return jsonify({"error": "Invalid email or password"}), 401
    return jsonify({
        "token": token_serializer.dumps({"user_id": user[0]}),
        "user": {"id": user[0], "email": user[1], "created_at": user[3]},
    })


@app.route("/auth/me", methods=["GET"])
@require_user
def me(user):
    return jsonify(user)


@app.route("/knowledge-map", methods=["GET"])
@require_user
def knowledge_map(user):
    return jsonify({"topics": compute_mastery(user["id"])})


# Routes for topics
@app.route("/topics", methods=["GET"])
def get_topics():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    c = conn.cursor()
    c.execute("SELECT * FROM topics")
    topics = [dict(row) for row in c.fetchall()]
    conn.close()
    return jsonify(topics)


@app.route("/topics", methods=["POST"])
@require_user
def add_topic(user):
    topic_data = request.json
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    try:
        c.execute("INSERT INTO topics (name) VALUES (?)", (topic_data["name"],))
        conn.commit()
        topic_id = c.lastrowid
        conn.close()
        return jsonify({"id": topic_id, "name": topic_data["name"]}), 201
    except sqlite3.IntegrityError:
        conn.close()
        return jsonify({"error": "Topic already exists"}), 400


# Routes for questions
@app.route("/questions", methods=["GET"])
def get_questions():
    topic_id = request.args.get("topic_id")

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    c = conn.cursor()

    if topic_id:
        c.execute(
            """
        SELECT q.*, t.name as topic_name
        FROM questions q
        LEFT JOIN topics t ON q.topic_id = t.id
        WHERE q.topic_id = ?
        """,
            (topic_id,),
        )
    else:
        c.execute(
            """
        SELECT q.*, t.name as topic_name
        FROM questions q
        LEFT JOIN topics t ON q.topic_id = t.id
        """
        )

    questions = []
    for row in c.fetchall():
        question = dict(row)

        # Get options for this question
        c.execute("SELECT * FROM options WHERE question_id = ?", (question["id"],))
        options = [dict(option) for option in c.fetchall()]
        question["options"] = options

        questions.append(question)

    conn.close()
    return jsonify(questions)


@app.route("/questions", methods=["POST"])
@require_user
def add_question(user):
    question_data = request.json

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    try:
        # Insert question
        c.execute(
            """
        INSERT INTO questions (text, topic_id, image_path, lecture_reference)
        VALUES (?, ?, ?, ?)
        """,
            (
                question_data["text"],
                question_data.get("topic_id"),
                question_data.get("image_path"),
                question_data.get("lecture_reference"),
            ),
        )

        question_id = c.lastrowid

        # Insert options
        for option in question_data["options"]:
            c.execute(
                """
            INSERT INTO options (question_id, text, is_correct, explanation)
            VALUES (?, ?, ?, ?)
            """,
                (
                    question_id,
                    option["text"],
                    option["is_correct"],
                    option.get("explanation"),
                ),
            )

        conn.commit()
        conn.close()

        return (
            jsonify({"id": question_id, "message": "Question added successfully"}),
            201,
        )

    except Exception as e:
        conn.rollback()
        conn.close()
        return jsonify({"error": str(e)}), 400


@app.route("/quiz/random", methods=["GET"])
def get_random_quiz():
    count = request.args.get("count", default=10, type=int)
    topic_id = request.args.get("topic_id")

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    c = conn.cursor()

    if topic_id:
        c.execute(
            """
        SELECT q.*, t.name as topic_name
        FROM questions q
        LEFT JOIN topics t ON q.topic_id = t.id
        WHERE q.topic_id = ?
        """,
            (topic_id,),
        )
    else:
        c.execute(
            """
        SELECT q.*, t.name as topic_name
        FROM questions q
        LEFT JOIN topics t ON q.topic_id = t.id
        """
        )

    all_questions = [dict(row) for row in c.fetchall()]

    # Randomly select questions up to the requested count
    selected_questions = random.sample(all_questions, min(count, len(all_questions)))

    # Get options for each selected question
    for question in selected_questions:
        c.execute("SELECT * FROM options WHERE question_id = ?", (question["id"],))
        options = [dict(option) for option in c.fetchall()]
        question["options"] = options

    conn.close()
    return jsonify(selected_questions)


@app.route("/attempts", methods=["POST"])
@require_user
def add_attempt(user):
    data = request.json or {}
    question_id = data.get("question_id")
    selected_option_id = data.get("selected_option_id")
    time_spent_ms = data.get("time_spent_ms")
    if question_id is None or selected_option_id is None or time_spent_ms is None:
        return jsonify({"error": "question_id, selected_option_id, and time_spent_ms are required"}), 400

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    option = conn.execute(
        "SELECT id, is_correct, explanation FROM options WHERE id = ? AND question_id = ?",
        (selected_option_id, question_id),
    ).fetchone()
    if not option:
        conn.close()
        return jsonify({"error": "Option does not belong to question"}), 400

    correct_option = conn.execute(
        "SELECT explanation FROM options WHERE question_id = ? AND is_correct = 1 LIMIT 1",
        (question_id,),
    ).fetchone()
    is_correct = bool(option["is_correct"])
    conn.execute(
        """INSERT INTO attempts
        (user_id, question_id, selected_option_id, is_correct, time_spent_ms)
        VALUES (?, ?, ?, ?, ?)""",
        (user["id"], question_id, selected_option_id, is_correct, max(0, int(time_spent_ms))),
    )
    conn.commit()
    conn.close()
    return jsonify({"is_correct": is_correct, "explanation": correct_option["explanation"] if correct_option else None}), 201


@app.route("/stats", methods=["GET"])
def get_stats():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    c = conn.cursor()

    c.execute(
        """
    SELECT a.question_id as id, a.question_id, q.text as question_text,
           t.name as topic_name,
           SUM(CASE WHEN a.is_correct = 1 THEN 1 ELSE 0 END) as correct_attempts,
           SUM(CASE WHEN a.is_correct = 0 THEN 1 ELSE 0 END) as incorrect_attempts,
           MAX(a.created_at) as last_attempt_date
    FROM attempts a
    JOIN questions q ON a.question_id = q.id
    LEFT JOIN topics t ON q.topic_id = t.id
    GROUP BY a.question_id, q.text, t.name
    """
    )

    stats = [dict(row) for row in c.fetchall()]

    # Calculate success rate for each question
    for stat in stats:
        total_attempts = stat["correct_attempts"] + stat["incorrect_attempts"]
        if total_attempts > 0:
            stat["success_rate"] = (stat["correct_attempts"] / total_attempts) * 100
        else:
            stat["success_rate"] = 0

    conn.close()
    return jsonify(stats)


@app.route("/attempts/me", methods=["GET"])
@require_user
def get_my_attempts(user):
    topic_id = request.args.get("topic_id")
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    sql = """
    SELECT a.*, q.text as question_text, t.name as topic_name,
           o.text as selected_option_text
    FROM attempts a
    JOIN questions q ON a.question_id = q.id
    LEFT JOIN topics t ON q.topic_id = t.id
    LEFT JOIN options o ON a.selected_option_id = o.id
    WHERE a.user_id = ?
    """
    params = [user["id"]]
    if topic_id:
        sql += " AND q.topic_id = ?"
        params.append(topic_id)
    sql += " ORDER BY a.created_at DESC, a.id DESC"
    attempts = [dict(row) for row in conn.execute(sql, params).fetchall()]
    conn.close()
    return jsonify(attempts)


@app.route("/search", methods=["GET"])
def search_questions():
    query = request.args.get("q", "")
    topic_id = request.args.get("topic_id")

    if not query:
        return jsonify({"error": "Search query is required"}), 400

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    c = conn.cursor()

    # Prepare the SQL query with search parameters
    sql_query = """
    SELECT q.*, t.name as topic_name
    FROM questions q
    LEFT JOIN topics t ON q.topic_id = t.id
    WHERE q.text LIKE ?
    """
    params = [f"%{query}%"]

    # Add topic filter if provided
    if topic_id:
        sql_query += " AND q.topic_id = ?"
        params.append(topic_id)

    c.execute(sql_query, params)

    # Process results
    questions = []
    for row in c.fetchall():
        question = dict(row)

        # Get options for this question
        c.execute("SELECT * FROM options WHERE question_id = ?", (question["id"],))
        options = [dict(option) for option in c.fetchall()]
        question["options"] = options

        questions.append(question)

    conn.close()
    return jsonify({"count": len(questions), "results": questions})


# Create folder for image uploads if it doesn't exist
if not os.path.exists("uploads"):
    os.makedirs("uploads")

if __name__ == "__main__":
    app.run(debug=True)
