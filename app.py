import io
import json
import os
import re
import secrets
import sqlite3
import time
import unicodedata
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from threading import Lock
from flask import Flask, g, jsonify, redirect, render_template, request, session, url_for
from dotenv import load_dotenv
from werkzeug.exceptions import HTTPException
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.serving import WSGIRequestHandler
from fittrack import vision, model, storage, assistant

ROOT = Path(__file__).resolve().parent
load_dotenv(os.environ.get("FITTRACK_ENV_FILE") or ROOT / ".env")
AVATAR_LIMIT = 2 * 1024 * 1024
TEST_KEY_LIFETIME_SECONDS = 4 * 60 * 60


def page_number(value, label, maximum=None):
    if not re.fullmatch(r"[0-9]{1,9}", value):
        raise ValueError(f"{label} must be a positive integer.")
    number = int(value)
    if number < 1 or (maximum is not None and number > maximum):
        bounds = f"be between 1 and {maximum}" if maximum is not None else "be greater than 0"
        raise ValueError(f"{label} must {bounds}.")
    return number


def normalize_full_name(value):
    name = " ".join(unicodedata.normalize("NFC", value).split())
    if not name:
        return ""
    if (
        len(name) > 80
        or not any(char.isalpha() for char in name)
        or any(
            unicodedata.category(char)[0] not in ("L", "M") and char not in " -'’·."
            for char in name
        )
    ):
        raise ValueError("Full names must be 80 characters or fewer. Use letters, spaces, or name punctuation.")
    return name


class LocalRequestHandler(WSGIRequestHandler):
    def log_request(self, code="-", size="-"):
        # Query strings and record identifiers should not enter access logs.
        self.log("info", "%s %s", self.command, code)


def create_app(database=None):
    app = Flask(__name__)
    test_keys = {}
    test_key_lock = Lock()

    def active_test_key():
        now = time.monotonic()
        with test_key_lock:
            for state_id, (_, deadline) in list(test_keys.items()):
                if deadline <= now:
                    del test_keys[state_id]
            entry = test_keys.get(session.get("state_id"))
        return entry[0] if entry else None

    def ai_settings():
        source = "session" if active_test_key() else "environment" if os.getenv("AI_API_KEY", "").strip() else "none"
        return {"ai_ready": source != "none", "ai_key_source": source}
    if database is None:
        (ROOT / "instance").mkdir(exist_ok=True)
        secret_file = ROOT / "instance" / "session.key"
        try:
            with secret_file.open("x") as key:
                key.write(secrets.token_hex(32))
        except FileExistsError:
            pass
        secret = secret_file.read_text().strip()
    else:
        secret = secrets.token_hex(32)
    app.config.update(
        SECRET_KEY=secret,
        MAX_CONTENT_LENGTH=9 * 1024 * 1024,
        DATABASE=str(database or ROOT / "instance" / "fittrack_accounts.db"),
        SESSION_COOKIE_SAMESITE="Strict",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SECURE=os.getenv("COOKIE_SECURE", "0") == "1",
        PERMANENT_SESSION_LIFETIME=timedelta(days=30),
    )
    storage.initialize(app.config["DATABASE"])
    with storage.connect(app.config["DATABASE"]) as conn:
        cutoff = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
        conn.execute("DELETE FROM session_state WHERE updated_at < ?", (cutoff,))

    def db():
        return storage.connect(app.config["DATABASE"])

    def get_state(conn):
        row = conn.execute(
            "SELECT pending,draft FROM session_state WHERE session_id=? AND user_id=?",
            (session["state_id"], g.user["id"]),
        ).fetchone()
        if not row:
            return {"pending": None, "draft": None}
        return {key: json.loads(row[key]) if row[key] else None for key in ("pending", "draft")}

    def write_state(conn, **values):
        if not set(values).issubset({"pending", "draft"}):
            raise ValueError("Invalid session state.")
        for key, value in values.items():
            conn.execute(
                f"UPDATE session_state SET {key}=?,updated_at=? WHERE session_id=? AND user_id=?",
                (
                    json.dumps(value, ensure_ascii=False) if value is not None else None,
                    storage.now(),
                    session["state_id"],
                    g.user["id"],
                ),
            )

    def remember_draft(plan):
        kind = plan["kind"]
        metadata = {key: plan[key] for key in ("kind", "profile", "source", "coach")}
        metadata["draft_id"] = secrets.token_urlsafe(18)
        with db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            drafts = get_state(conn)["draft"] or {}
            drafts[kind] = metadata
            write_state(conn, draft=drafts)
        return plan | {"draft_id": metadata["draft_id"]}

    def json_object():
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            raise ValueError("Send a valid JSON object.")
        return data

    def pagination(total):
        page = page_number(request.args.get("page", "1"), "Page number")
        size = page_number(request.args.get("page_size", "10"), "Page size", 50)
        pages = (total + size - 1) // size
        return {"page": min(page, max(1, pages)), "page_size": size, "pages": pages, "total": total}

    def demo_allowed():
        return os.getenv("DEMO_MODE", "1") == "1"

    def profile():
        with db() as conn:
            row = conn.execute(
                "SELECT payload FROM account_profiles WHERE user_id=?", (g.user["id"],)
            ).fetchone()
        return json.loads(row[0]) if row else assistant.DEFAULT_PROFILE.copy()

    def account_identity():
        with db() as conn:
            row = conn.execute(
                "SELECT full_name, avatar IS NOT NULL AS has_avatar "
                "FROM account_identity WHERE user_id=?",
                (g.user["id"],),
            ).fetchone()
        return {
            "full_name": row["full_name"] if row else "",
            "username": g.user["username"],
            "avatar_url": url_for("account_avatar") if row and row["has_avatar"] else None,
        }

    @app.before_request
    def csrf():
        hostname = (
            request.host.partition("]")[0]
            if request.host.startswith("[")
            else request.host.split(":", 1)[0]
        )
        if hostname.lower() not in ("localhost", "127.0.0.1", "[::1"):
            return jsonify(error="Open FitTrack using a local address."), 400
        g.user = None
        if "state_id" in session:
            with db() as conn:
                g.user = conn.execute(
                    "SELECT users.id, users.username FROM session_state "
                    "JOIN users ON users.id=session_state.user_id WHERE session_id=?",
                    (session["state_id"],),
                ).fetchone()
            if g.user is None:
                session.clear()
        if "csrf" not in session:
            session["csrf"] = secrets.token_hex(24)
        if g.user is None and request.path.startswith("/api/"):
            return jsonify(error="Sign in to continue."), 401
        supplied = request.headers.get("X-CSRF-Token", "")
        if request.method == "POST" and request.endpoint in ("login", "register", "logout"):
            request.max_content_length = 8 * 1024
            supplied = request.form.get("csrf", "")
        if request.method not in ("GET", "HEAD", "OPTIONS") and not secrets.compare_digest(
            supplied.encode(), session["csrf"].encode()
        ):
            return jsonify(error="This session is invalid. Reload the page."), 403

    @app.after_request
    def privacy_headers(response):
        if request.endpoint != "static":
            response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; "
            "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
        )
        response.headers["Permissions-Policy"] = "camera=(self), microphone=()"
        return response

    @app.errorhandler(ValueError)
    def invalid(error):
        return jsonify(error=str(error)), 400

    @app.errorhandler(413)
    def too_big(error):
        if request.endpoint == "edit_identity":
            return jsonify(error="Profile photos must be 2 MB or smaller."), 413
        return jsonify(error="The request is too large. Photos can be up to 8 MB."), 413

    @app.errorhandler(HTTPException)
    def http_error(error):
        if request.path.startswith("/api/"):
            return jsonify(error="The request is invalid or the feature is unavailable."), error.code
        return error

    @app.errorhandler(vision.DetectorUnavailable)
    def detector_error(error):
        return jsonify(error=str(error)), 503

    @app.errorhandler(sqlite3.Error)
    def storage_error(error):
        app.logger.exception("Storage failure")
        return (
            jsonify(
                error="Could not read or save data. Check write permissions and available disk space."
            ),
            503,
        )

    def sign_in(user_id):
        state_id = secrets.token_urlsafe(32)
        with db() as conn:
            conn.execute(
                "INSERT INTO session_state(session_id, updated_at, user_id) VALUES (?,?,?)",
                (state_id, storage.now(), user_id),
            )
        session.clear()
        session["state_id"] = state_id
        session["csrf"] = secrets.token_hex(24)
        session.permanent = True
        return redirect(url_for("index"), code=303)

    @app.route("/login", methods=["GET", "POST"], endpoint="login")
    @app.route("/register", methods=["GET", "POST"], endpoint="register")
    def account():
        if g.user is not None:
            return redirect(url_for("index"))
        registering = request.path == "/register"
        username = ""
        error = None
        error_field = None
        if request.method == "POST":
            username = request.form.get("username", "").strip().lower()
            password = request.form.get("password", "")
            if not re.fullmatch(r"[a-z0-9_]{3,32}", username):
                error = (
                    "Use 3–32 letters (A–Z), numbers, or underscores for your username."
                    if registering
                    else "Incorrect username or password."
                )
                if registering:
                    error_field = "username"
            elif registering and (
                not 6 <= len(password) <= 8
                or not any(unicodedata.category(char)[0] in ("P", "S") for char in password)
            ):
                error = "Use 6–8 characters for your password, including a symbol such as !, @, or #."
                error_field = "password"
            elif not registering and not 1 <= len(password) <= 128:
                error = "Incorrect username or password."
            elif registering and password != request.form.get("confirm_password", ""):
                error = "The passwords do not match."
                error_field = "confirm_password"
            elif registering:
                try:
                    with db() as conn:
                        cursor = conn.execute(
                            "INSERT INTO users(username, password_hash) VALUES (?,?)",
                            (username, generate_password_hash(password)),
                        )
                        user_id = cursor.lastrowid
                except sqlite3.IntegrityError:
                    error = "This username is already taken."
                    error_field = "username"
                else:
                    return sign_in(user_id)
            else:
                with db() as conn:
                    user = conn.execute(
                        "SELECT id, password_hash FROM users WHERE username=?", (username,)
                    ).fetchone()
                if user and check_password_hash(user["password_hash"], password):
                    return sign_in(user["id"])
                error = "Incorrect username or password."
        return render_template(
            "auth.html",
            registering=registering,
            username=username[:32],
            error=error,
            error_field=error_field,
            csrf=session["csrf"],
        ), (400 if error else 200)

    @app.post("/logout")
    def logout():
        if g.user is not None:
            with test_key_lock:
                test_keys.pop(session["state_id"], None)
            with db() as conn:
                conn.execute(
                    "DELETE FROM session_state WHERE session_id=?", (session["state_id"],)
                )
        session.clear()
        return redirect(url_for("login"), code=303)

    @app.get("/")
    def index():
        if g.user is None:
            return redirect(url_for("login"))
        return render_template(
            "index.html", csrf=session["csrf"], profile=profile(), identity=account_identity()
        )

    @app.post("/api/account")
    def edit_identity():
        request.max_content_length = AVATAR_LIMIT + 16 * 1024
        if (
            request.mimetype != "multipart/form-data"
            or len(request.form.getlist("full_name")) != 1
        ):
            raise ValueError("Invalid account profile form.")
        name = normalize_full_name(request.form["full_name"])
        actions = request.form.getlist("avatar_action")
        action = actions[0] if len(actions) == 1 else "keep" if not actions else None
        avatars = request.files.getlist("avatar")
        if action not in ("keep", "remove", "replace") or len(avatars) != (action == "replace"):
            raise ValueError("Choose one profile photo or remove the current photo.")
        avatar = None
        if action == "replace":
            raw = avatars[0].read(AVATAR_LIMIT + 1)
            if len(raw) > AVATAR_LIMIT:
                return jsonify(error="Profile photos must be 2 MB or smaller."), 413
            try:
                image = vision.read_image(raw)
            except ValueError as error:
                raise ValueError(f"Profile photo: {error}") from None
            image.thumbnail((256, 256))
            # Rebuild pixels to drop the original file name and all metadata.
            clean = image.copy()
            clean.info.clear()
            with io.BytesIO() as buffer:
                clean.save(buffer, format="JPEG", quality=85)
                avatar = buffer.getvalue()
        with db() as conn:
            conn.execute(
                "INSERT INTO account_identity(user_id, full_name, avatar) VALUES (?, ?, ?) "
                "ON CONFLICT(user_id) DO UPDATE SET full_name=excluded.full_name, "
                "avatar=CASE WHEN ? THEN account_identity.avatar ELSE excluded.avatar END",
                (g.user["id"], name, avatar, action == "keep"),
            )
        return jsonify(identity=account_identity())

    @app.get("/api/account/avatar")
    def account_avatar():
        with db() as conn:
            row = conn.execute(
                "SELECT avatar FROM account_identity WHERE user_id=?", (g.user["id"],)
            ).fetchone()
        if not row or row["avatar"] is None:
            return jsonify(error="No profile photo found."), 404
        return app.response_class(row["avatar"], mimetype="image/jpeg")

    @app.get("/api/status")
    def status():
        state = {
            "model_ready": False,
            "demo": False,
            **ai_settings(),
        }
        state["analysis_models"] = models = {}
        for mode in ("measured", "unknown"):
            try:
                _, _, metadata = model.load(
                    demo_allowed=demo_allowed(), without_waist=mode == "unknown"
                )
                models[mode] = {"ready": True, "demo": metadata["demo"]}
            except ValueError as error:
                models[mode] = {"ready": False, "error": str(error)}
        measured = models["measured"]
        state["model_ready"] = measured["ready"]
        if measured["ready"]:
            state["demo"] = measured["demo"]
        else:
            state["model_error"] = measured["error"]
        return jsonify(state)

    @app.route("/api/settings/ai", methods=["POST", "DELETE"])
    def edit_ai_settings():
        state_id = session["state_id"]
        if request.method == "DELETE":
            with test_key_lock:
                test_keys.pop(state_id, None)
            return jsonify(ai_settings())
        request.max_content_length = 2048
        key = json_object().get("api_key")
        if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{20,256}", key.strip()):
            raise ValueError("Enter a valid Gemini API key.")
        key = key.strip()
        assistant.test_gemini_key(key)
        with test_key_lock:
            test_keys[state_id] = (key, time.monotonic() + TEST_KEY_LIFETIME_SECONDS)
        return jsonify(ai_settings())

    @app.post("/api/camera/gesture")
    def camera_gesture():
        request.max_content_length = 512 * 1024
        frame = request.files.get("frame")
        if not frame:
            raise ValueError("No camera frame was received.")
        image = vision.read_image(frame.read())
        return jsonify(detected=vision.detect_v_sign(image))

    @app.post("/api/analyze")
    def analyze():
        started = time.perf_counter()
        images = request.files.getlist("image")
        if len(images) != 1 or not images[0]:
            raise ValueError("Take or upload one photo first.")
        waist_mode = request.form.get("waist_mode", "measured")
        if waist_mode not in ("measured", "unknown"):
            raise ValueError("Invalid waist measurement mode.")
        waist = None
        if waist_mode == "measured":
            waist = vision.number(request.form.get("waist_cm"), 40, 180, "Waist circumference (cm)")
        mode = request.form.get("height_mode", "manual")
        if mode not in ("manual", "reference"):
            raise ValueError("Invalid height source.")
        loaded = model.load(demo_allowed=demo_allowed(), without_waist=waist is None)
        if mode == "manual":
            height = vision.number(request.form.get("height_cm"), 120, 230, "Height (cm)")
            source = "Manually entered height"
        image = vision.read_image(images[0].read(8 * 1024 * 1024 + 1))
        if mode == "reference":
            height = vision.height_from_reference(
                request.form.get("points", "[]"), request.form.get("point_space"),
                request.form.get("reference_cm"), image.size,
            )
            source = "Estimated from a reference object in the photo"
        features = vision.extract(image, allow_fallback=True)
        weight, metadata = model.predict_loaded(height, waist, features["shoulder_ratio"], loaded)
        result = {
            "id": str(uuid.uuid4()),
            "created_at": storage.now(),
            "height_cm": round(height, 2),
            "height_source": source,
            "waist_cm": waist,
            "waist_source": waist_mode,
            "shoulder_ratio": features["shoulder_ratio"],
            "landmark_source": features.get("landmark_source", "feet"),
            "weight_kg": round(weight, 2),
            "bmi": round(model.bmi(weight, height), 2),
            "elapsed_ms": round((time.perf_counter() - started) * 1000),
            "demo": bool(metadata["demo"]),
            "model_version": metadata["version"],
        }
        estimate_range = model.synthetic_range(weight, metadata)
        if estimate_range is not None:
            low, high = estimate_range
            result["weight_range_kg"] = [round(low, 2), round(high, 2)]
            result["bmi_range"] = [round(model.bmi(value, height), 2) for value in (low, high)]
        with db() as conn:
            write_state(conn, pending=result)
        return jsonify(result=result, vision=features)

    @app.post("/api/analyze/coach")
    def coach_review():
        if request.form.getlist("consent") != ["1"]:
            return jsonify(error="Authorize sharing this photo before requesting AI feedback."), 403
        uploads = request.files.getlist("image")
        if len(uploads) != 1:
            raise ValueError("Select one photo for AI Coach to review.")
        image = vision.read_image(uploads[0].read(8 * 1024 * 1024 + 1))
        return jsonify(assistant.review_image(image, api_key=active_test_key()))

    @app.post("/api/save")
    def save():
        expected = json_object().get("id")
        with db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            result = get_state(conn)["pending"]
            if not result or (expected is not None and expected != result["id"]):
                raise ValueError(
                    "This result was saved or replaced. Run the analysis again if needed."
                )
            conn.execute(
                "INSERT OR IGNORE INTO analyses(id, created_at, payload, user_id) VALUES (?,?,?,?)",
                (result["id"], result["created_at"], json.dumps(result), g.user["id"]),
            )
            write_state(conn, pending=None)
        return jsonify(id=result["id"])

    @app.get("/api/history")
    def history():
        query = request.args.get("q", "").strip()[:80]
        start, end = request.args.get("start", ""), request.args.get("end", "")
        try:
            start = date.fromisoformat(start).isoformat() if start else ""
            end = date.fromisoformat(end).isoformat() if end else ""
        except ValueError:
            raise ValueError("Invalid filter date.")
        if start and end and start > end:
            raise ValueError("The start date must be on or before the end date.")
        where = "WHERE user_id=? AND instr(id, ?) > 0 AND created_at >= ? AND created_at <= ?"
        params = (
            g.user["id"],
            query.lower(),
            start,
            end + "T23:59:59.999999+00:00" if end else "9999",
        )
        with db() as conn:
            conn.execute("BEGIN")
            total = conn.execute(f"SELECT count(*) FROM analyses {where}", params).fetchone()[0]
            paging = pagination(total)
            size = paging["page_size"]
            rows = conn.execute(
                f"SELECT * FROM analyses {where} "
                "ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?",
                (*params, size, (paging["page"] - 1) * size),
            ).fetchall()
        return jsonify(records=storage.unpack(rows), pagination=paging)

    @app.delete("/api/history/<uuid:analysis_id>")
    def delete_analysis(analysis_id):
        with db() as conn:
            deleted = conn.execute(
                "DELETE FROM analyses WHERE id=? AND user_id=?", (str(analysis_id), g.user["id"])
            ).rowcount
        return (
            jsonify(deleted=True)
            if deleted
            else (jsonify(error="This result was removed or could not be found."), 404)
        )

    @app.route("/api/profile", methods=["GET", "POST"])
    def profile_route():
        if request.method == "GET":
            return jsonify(profile=profile())
        p = assistant.validate_profile(json_object())
        with db() as conn:
            conn.execute(
                "INSERT INTO account_profiles(user_id,payload) VALUES (?,?) "
                "ON CONFLICT(user_id) DO UPDATE SET payload=excluded.payload",
                (g.user["id"], json.dumps(p)),
            )
        return jsonify(profile=p)

    @app.post("/api/assistant")
    def chat():
        data = json_object()
        message = data.get("message", "")
        if not isinstance(message, str) or not 1 <= len(message.strip()) <= 3000:
            raise ValueError("Enter a question between 1 and 3,000 characters.")
        kind = data.get("kind")
        if kind not in (None, "workout", "meal"):
            raise ValueError("Invalid suggestion type.")
        if assistant.needs_safety_response(message):
            if kind:
                raise ValueError(assistant.SAFETY_REPLY)
            return jsonify(reply=assistant.SAFETY_REPLY, source="safety")
        use_body_result = not kind and data.get("include_body_result") is True
        progress = data.get("intent") == "progress" or (
            not use_body_result and assistant.is_progress_question(message)
        )
        if not kind and progress:
            if data.get("include_progress") is not True:
                return jsonify(
                    reply="Allow access to saved results and plans to view your progress.",
                    source="progress",
                )
            with db() as conn:
                rows = conn.execute(
                    "SELECT payload FROM analyses WHERE user_id=? "
                    "ORDER BY created_at DESC, id DESC LIMIT 20",
                    (g.user["id"],),
                ).fetchall()
                counts = dict(
                    conn.execute(
                        "SELECT kind, count(*) FROM plans WHERE user_id=? GROUP BY kind",
                        (g.user["id"],),
                    ).fetchall()
                )
                feedback_count = conn.execute(
                    "SELECT count(*) FROM plan_feedback AS f JOIN plans AS p ON p.id=f.plan_id "
                    "WHERE p.user_id=?",
                    (g.user["id"],),
                ).fetchone()[0]
            reply = assistant.describe_progress(
                [json.loads(row["payload"]) for row in rows], counts, feedback_count
            )
            return jsonify(reply=reply, source="progress")

        include_profile = data.get("include_profile") is True
        profile_context = profile() if include_profile else assistant.DEFAULT_PROFILE.copy()
        feedback = None
        if kind and data.get("include_feedback") is True:
            with db() as conn:
                recent = conn.execute(
                    "SELECT f.day, f.rating, f.note FROM plan_feedback AS f "
                    "JOIN plans AS p ON p.id=f.plan_id WHERE p.user_id=? AND p.kind=? "
                    "ORDER BY f.updated_at DESC, f.plan_id DESC, f.day DESC LIMIT 1",
                    (g.user["id"], kind),
                ).fetchone()
            if recent:
                if assistant.needs_safety_response(recent["note"]):
                    raise ValueError(assistant.SAFETY_REPLY)
                feedback = {"day": recent["day"], "rating": recent["rating"]}
        options = {}
        if test_key := active_test_key():
            options["api_key"] = test_key
        if use_body_result:
            with db() as conn:
                conn.execute("BEGIN")
                latest = get_state(conn)["pending"]
                row = conn.execute(
                    "SELECT created_at, payload FROM analyses WHERE user_id=? "
                    "ORDER BY created_at DESC, id DESC LIMIT 1",
                    (g.user["id"],),
                ).fetchone()
                if row and (not latest or row["created_at"] > latest.get("created_at", "")):
                    latest = json.loads(row["payload"])
            options["body_result"] = assistant.body_context(latest)
        if not kind and "conversation" in data:
            options["conversation"] = assistant.validate_conversation(data["conversation"])
        result = assistant.ask(message, profile_context, kind=kind, feedback=feedback, **options)
        if kind:
            result = remember_draft(result)
        return jsonify(result)

    @app.post("/api/sample")
    def sample():
        kind = json_object().get("kind")
        if kind not in ("workout", "meal"):
            raise ValueError("Invalid plan type.")
        plan = assistant.sample(kind, profile())
        return jsonify(remember_draft(plan))

    @app.route("/api/plans", methods=["GET", "POST"])
    def plans():
        if request.method == "GET":
            kind = request.args.get("kind")
            if kind not in (None, "workout", "meal"):
                raise ValueError("Invalid plan type.")
            where = "WHERE user_id=?" + (" AND kind=?" if kind else "")
            params = (g.user["id"], kind) if kind else (g.user["id"],)
            with db() as conn:
                conn.execute("BEGIN")
                total = conn.execute(f"SELECT count(*) FROM plans {where}", params).fetchone()[0]
                paging = pagination(total)
                size = paging["page_size"]
                rows = conn.execute(
                    f"SELECT * FROM plans {where} ORDER BY id DESC LIMIT ? OFFSET ?",
                    (*params, size, (paging["page"] - 1) * size),
                ).fetchall()
                plan_ids = [row["id"] for row in rows]
                feedback = []
                if plan_ids:
                    placeholders = ",".join("?" for _ in plan_ids)
                    feedback = conn.execute(
                        "SELECT plan_id, day, rating, note FROM plan_feedback "
                        f"WHERE plan_id IN ({placeholders}) ORDER BY day",
                        plan_ids,
                    ).fetchall()
            by_plan = {}
            for item in feedback:
                by_plan.setdefault(item["plan_id"], []).append(
                    {key: item[key] for key in ("day", "rating", "note")}
                )
            saved = storage.unpack(rows)
            for plan in saved:
                plan["feedback"] = by_plan.get(plan["id"], [])
            return jsonify(plans=saved, pagination=paging)
        data = json_object()
        kind = data.get("kind")
        plan = assistant.validate_plan(data, kind)
        with db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            drafts = get_state(conn)["draft"] or {}
            draft = drafts.get(kind)
            if not draft or data.get("draft_id") != draft["draft_id"]:
                raise ValueError("This draft was saved or replaced. Generate a new plan.")
            plan.update(source=draft["source"], profile=draft["profile"], coach=draft.get("coach"))
            cursor = conn.execute(
                "INSERT INTO plans(created_at,kind,payload,user_id) VALUES (?,?,?,?)",
                (storage.now(), kind, json.dumps(plan), g.user["id"]),
            )
            del drafts[kind]
            write_state(conn, draft=drafts)
        return jsonify(id=cursor.lastrowid)

    @app.route("/api/plans/<int:plan_id>", methods=["PATCH", "DELETE"])
    def change_plan(plan_id):
        with db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            stored = conn.execute(
                "SELECT kind,payload FROM plans WHERE id=? AND user_id=?", (plan_id, g.user["id"])
            ).fetchone()
            if not stored:
                return jsonify(error="This plan was removed or could not be found."), 404
            if request.method == "DELETE":
                conn.execute("DELETE FROM plans WHERE id=? AND user_id=?", (plan_id, g.user["id"]))
                return jsonify(deleted=True)
            previous = json.loads(stored["payload"])
            plan = assistant.validate_plan(json_object(), stored["kind"])
            plan.update(
                source=previous["source"], profile=previous["profile"], coach=previous.get("coach")
            )
            conn.execute(
                "UPDATE plans SET payload=? WHERE id=? AND user_id=?",
                (json.dumps(plan), plan_id, g.user["id"]),
            )
        return jsonify(id=plan_id)

    @app.post("/api/plans/<int:plan_id>/feedback")
    def plan_feedback(plan_id):
        day, rating, note = assistant.validate_feedback(json_object())
        with db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            saved = conn.execute(
                "SELECT id FROM plans WHERE id=? AND user_id=?", (plan_id, g.user["id"])
            ).fetchone()
            if saved is None:
                return jsonify(error="This plan was removed or could not be found."), 404
            conn.execute(
                "INSERT INTO plan_feedback(plan_id,day,rating,note,updated_at) VALUES (?,?,?,?,?) "
                "ON CONFLICT(plan_id,day) DO UPDATE SET rating=excluded.rating, "
                "note=excluded.note, updated_at=excluded.updated_at",
                (plan_id, day, rating, note, storage.now()),
            )
        return jsonify(day=day, rating=rating, note=note)

    return app


if __name__ == "__main__":
    create_app().run(host="127.0.0.1", port=5000, debug=False, request_handler=LocalRequestHandler)
