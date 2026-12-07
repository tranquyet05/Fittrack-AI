"""Reproducible integration checks. Real pose model, with separate mocked AI checks."""

import io
import json
import os
import tempfile
import unittest
from unittest.mock import patch, Mock
from types import SimpleNamespace
from common import ROOT
from PIL import Image
import requests
from werkzeug.security import generate_password_hash
from app import create_app
from fittrack import model, vision, assistant, storage


class Flows(unittest.TestCase):
    password = "Fit@123"

    def test_analysis_reports_models_by_mode_and_validates_reference_coordinates(self):
        original_load = model.load

        def load_for_mode(*args, **kwargs):
            if kwargs.get("without_waist"):
                raise ValueError("The no-waist model is unavailable.")
            return original_load(*args, **kwargs)

        with patch("fittrack.model.load", side_effect=load_for_mode) as load:
            status = self.client.get("/api/status").json
            self.assertTrue(status["analysis_models"]["measured"]["ready"])
            self.assertFalse(status["analysis_models"]["unknown"]["ready"])
            load.reset_mock()
            with patch("fittrack.vision.extract", return_value={"shoulder_ratio": 0.25}) as pose:
                self.assertEqual(self.analyze().status_code, 200)
                load.assert_called_once()
                pose.reset_mock()
                rejected = self.analyze(height_mode="reference", point_space="invalid")
                self.assertIn("coordinate space", rejected.json["error"])
                pose.assert_not_called()

    def test_meal_draft_rejects_workout_duration_without_discarding_draft(self):
        plan = self.post("/api/sample", {"kind": "meal"}).json
        plan["days"][0]["minutes"] = 30
        result = self.post("/api/plans", plan)
        self.assertEqual(result.status_code, 400)
        self.assertIn("workout duration", result.json["error"])
        plan["days"][0]["minutes"] = 0
        self.assertEqual(self.post("/api/plans", plan).status_code, 200)

    def test_gemini_test_key_is_verified_and_session_scoped(self):
        key = "example-gemini-key-for-test"
        url = "/api/settings/ai"
        other = self.app.test_client()
        self.authenticate(other, username="independent_ai", register=True)
        provider_reply = Mock(status_code=200)
        provider_reply.json.return_value = {
            "candidates": [{"content": {"parts": [{"text": "OK"}]}}],
        }
        with patch("fittrack.assistant.requests.post", return_value=provider_reply) as provider:
            self.assertEqual(self.client.post(url, json={"api_key": key}).status_code, 403)
            self.assertEqual(self.post(url, {"api_key": "invalid"}).status_code, 400)
            provider.assert_not_called()
            result = self.post(url, {"api_key": key})
            self.assertEqual(result.json, {"ai_ready": True, "ai_key_source": "session"})
            self.assertNotIn(key, result.get_data(as_text=True))
            self.assertNotIn(key, result.headers.get("Set-Cookie", ""))
            self.assertEqual(provider.call_args.kwargs["headers"], {"x-goog-api-key": key})
            self.assertEqual(
                provider.call_args.kwargs["json"],
                {"contents": [{"parts": [{"text": "Reply with OK."}]}]},
            )
            self.assertFalse(other.get("/api/status").json["ai_ready"])
            self.assertEqual(self.post("/api/assistant", {"message": "Help me walk more."}).status_code, 200)
            self.assertEqual(provider.call_args.kwargs["headers"], {"x-goog-api-key": key})
            provider_reply.status_code = 403
            self.assertEqual(self.post(url, {"api_key": key + "-rejected"}).status_code, 400)
            self.assertTrue(self.client.get("/api/status").json["ai_ready"])
            cleared = self.client.delete(url, headers=self.headers)
            self.assertFalse(cleared.json["ai_ready"])
            self.assertEqual(self.post("/api/assistant", {"message": "Help me walk more."}).status_code, 400)

    def test_paginated_history_and_saved_plans(self):
        other = self.app.test_client()
        self.authenticate(other, username="other_paging", register=True)
        with storage.connect(self.path) as conn:
            users = dict(conn.execute("SELECT username, id FROM users"))
            owner = users["fittrack_test"]
            outsider = users["other_paging"]
            for i in range(13):
                stamp = "2026-12-06T10:00:00+00:00" if i < 12 else "2026-12-07T10:00:00+00:00"
                record_id = f"00000000-0000-4000-8000-{i:012d}"
                conn.execute(
                    "INSERT INTO analyses(id, created_at, payload, user_id) VALUES (?,?,?,?)",
                    (record_id, stamp, json.dumps({"id": record_id}), owner),
                )
            conn.execute(
                "INSERT INTO analyses(id, created_at, payload, user_id) VALUES (?,?,?,?)",
                ("other-only", "2026-12-07T10:00:00+00:00", "{}", outsider),
            )

        first = self.client.get("/api/history").json
        second = self.client.get("/api/history?page=2").json
        self.assertEqual(first["pagination"], {"page": 1, "pages": 2, "page_size": 10, "total": 13})
        ids = [row["id"] for batch in (first, second) for row in batch["records"]]
        self.assertEqual([int(record_id[-12:]) for record_id in ids], list(range(12, -1, -1)))
        filtered = self.client.get("/api/history?start=2026-12-07&end=2026-12-07&page=2").json
        self.assertEqual(filtered["pagination"]["page"], 1)
        self.assertEqual(filtered["pagination"]["total"], 1)
        for url in ("/api/history?page=0", "/api/history?page_size=51", "/api/plans?page=-3",
                    "/api/plans?kind=other"):
            self.assertEqual(self.client.get(url).status_code, 400)

        ids = []
        for kind in ["workout"] * 3 + ["meal"]:
            draft = self.post("/api/sample", {"kind": kind}).json
            ids.append(self.post("/api/plans", draft).json["id"])
        self.post(f"/api/plans/{ids[0]}/feedback", {"day": 1, "rating": "right", "note": ""})
        url = "/api/plans?kind=workout&page=2&page_size=2"
        older = self.client.get(url).json
        self.assertEqual(older["pagination"]["total"], 3)
        self.assertEqual([row["id"] for row in older["plans"]], ids[:1])
        self.assertEqual(older["plans"][0]["feedback"][0]["rating"], "right")
        self.assertEqual(other.get(url).json["pagination"]["total"], 0)
        self.client.delete(f"/api/plans/{ids[0]}", headers=self.headers)
        after = self.client.get(url).json
        self.assertEqual(after["pagination"]["page"], 1)
        self.assertEqual([row["id"] for row in after["plans"]], ids[1:3][::-1])

    def test_account_identity_validation_and_isolation(self):
        def photo(size=(320, 320)):
            image = io.BytesIO()
            Image.new("RGB", size).save(image, format="PNG")
            image.seek(0)
            return image, "avatar.png"

        def edit(name, action="keep", file=None, headers=self.headers):
            data = {"full_name": name, "avatar_action": action}
            if file:
                data["avatar"] = file
            return self.client.post(
                "/api/account", data=data, headers=headers, content_type="multipart/form-data"
            )

        self.assertEqual(edit("Test", headers={}).status_code, 403)
        self.assertEqual(edit("<script>").status_code, 400)
        self.assertEqual(edit("A" * 81).status_code, 400)
        self.assertEqual(edit("Test", "replace").status_code, 400)
        self.assertEqual(
            edit("Test", "replace", (io.BytesIO(b"fake"), "fake.png")).status_code, 400
        )
        self.assertEqual(edit("Test", "replace", photo((64, 64))).status_code, 400)
        oversized = io.BytesIO(b"0" * (2 * 1024 * 1024 + 1))
        self.assertEqual(edit("Test", "replace", (oversized, "big.jpg")).status_code, 413)
        saved = edit("  Nguyễn   Ánh  ", "replace", photo())
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(saved.json["identity"]["full_name"], "Nguyễn Ánh")
        self.assertIn("Nguyễn Ánh", self.client.get("/").get_data(as_text=True))

        url = saved.json["identity"]["avatar_url"]
        avatar = self.client.get(url)
        self.assertEqual(avatar.mimetype, "image/jpeg")
        self.assertEqual(avatar.headers["Cache-Control"], "no-store")
        with Image.open(io.BytesIO(avatar.data)) as image:
            self.assertEqual(image.size, (256, 256))
        other = self.app.test_client()
        self.assertEqual(other.get(url).status_code, 401)
        self.authenticate(other, username="another_account", register=True)
        self.assertEqual(other.get(url).status_code, 404)
        self.assertNotIn("Nguyễn Ánh", other.get("/").get_data(as_text=True))
        self.assertEqual(edit("Đổi Tên").status_code, 200)
        self.assertEqual(self.client.get(url).data, avatar.data)
        self.assertIsNone(edit("", "remove").json["identity"]["avatar_url"])
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_coach_image_consent_providers_and_validation(self):
        def upload(consent="1", raw=None):
            if raw is None:
                image = io.BytesIO()
                Image.new("RGB", (1200, 1000)).save(image, format="PNG")
                raw = image.getvalue()
            return self.client.post(
                "/api/analyze/coach",
                headers=self.headers,
                data={"consent": consent, "image": (io.BytesIO(raw), "unshared_name.png")},
            )

        with patch("fittrack.assistant.requests.post") as provider:
            self.assertEqual(upload("0").status_code, 403)
            self.assertEqual(upload(raw=b"bad").status_code, 400)
            with patch.dict(os.environ, {"AI_API_KEY": ""}):
                self.assertEqual(upload().status_code, 400)
            provider.assert_not_called()
            report = json.dumps({
                "framing": "full", "view": "front", "visibility": "clear", "compliment": "pose",
            })
            for name, base, response in [
                (
                    "openai",
                    "https://api.openai.com/v1",
                    {"choices": [{"message": {"content": report}}]},
                ),
                (
                    "gemini",
                    "https://generativelanguage.googleapis.com/v1beta",
                    {"candidates": [{"content": {"parts": [{"text": report}]}}]},
                ),
            ]:
                with self.subTest(provider=name), patch.dict(
                    os.environ,
                    {
                        "AI_API_KEY": "test-key",
                        "AI_BASE_URL": base,
                        "AI_MODEL": "test-vision",
                        "AI_PROVIDER": name,
                    },
                ):
                    provider.return_value.status_code = 200
                    provider.return_value.json.return_value = response
                    result = upload()
                    self.assertEqual(result.status_code, 200)
                    self.assertEqual(result.json["source"], "ai")
                    self.assertEqual(len(result.json["notes"]), 3)
                    self.assertEqual(result.json["compliment"], assistant.IMAGE_COMPLIMENTS["pose"])
                    payload = json.dumps(provider.call_args.kwargs["json"])
                    self.assertIn("image/jpeg", payload)
                    self.assertNotIn("unshared_name", payload)
                    self.assertNotIn("test-key", payload)
                    self.assertFalse(provider.call_args.kwargs["allow_redirects"])
                    provider.return_value.json.return_value = {}
                    self.assertEqual(upload().status_code, 400)
            self.assertEqual(self.client.get("/api/history").json["records"], [])

    def test_registration_password_policy_and_legacy_login(self):
        client = self.app.test_client()
        client.get("/register")
        with client.session_transaction() as session:
            token = session["csrf"]
        for password in ("Fit@1", "Fit@12345", "Fit12345"):
            response = client.post(
                "/register",
                data={
                    "csrf": token,
                    "username": "newfit",
                    "password": password,
                    "confirm_password": password,
                },
            )
            self.assertEqual(response.status_code, 400)
            self.assertIn("including a symbol", response.get_data(as_text=True))
        password = "Fit@1234"
        response = client.post(
            "/register",
            data={
                "csrf": token,
                "username": "newfit",
                "password": password,
                "confirm_password": password,
            },
        )
        self.assertEqual(response.status_code, 303)
        legacy_password = "FitTrack-test-123"
        with storage.connect(self.path) as conn:
            conn.execute(
                "INSERT INTO users(username, password_hash) VALUES (?,?)",
                ("legacy_user", generate_password_hash(legacy_password)),
            )
        legacy = self.app.test_client()
        legacy.get("/login")
        with legacy.session_transaction() as session:
            token = session["csrf"]
        response = legacy.post(
            "/login",
            data={
                "csrf": token,
                "username": "legacy_user",
                "password": legacy_password,
            },
        )
        self.assertEqual(response.status_code, 303)

    def authenticate(self, client, username="fittrack_test", register=False):
        path = "/register" if register else "/login"
        client.get(path)
        with client.session_transaction() as session:
            token = session["csrf"]
        response = client.post(
            path,
            data={
                "csrf": token,
                "username": username,
                "password": self.password,
                "confirm_password": self.password,
            },
        )
        self.assertEqual(response.status_code, 303)
        with client.session_transaction() as session:
            self.assertNotEqual(session["csrf"], token)
            return {"X-CSRF-Token": session["csrf"]}

    def test_camera_v_sign(self):
        coords = [(100, 140)] * 21
        coords[5:21] = [
            (90, 100),
            (85, 81),
            (80, 64),
            (75, 47),
            (100, 100),
            (105, 80),
            (110, 62),
            (115, 43),
            (113, 104),
            (117, 93),
            (120, 100),
            (113, 111),
            (122, 109),
            (129, 101),
            (130, 112),
            (122, 118),
        ]
        size = (200, 200)

        def landmarks():
            return [SimpleNamespace(x=x / 200, y=y / 200) for x, y in coords]

        self.assertTrue(vision.is_v_sign(landmarks(), size))
        coords[13:17] = [(113, 104), (117, 90), (122, 75), (127, 60)]
        self.assertFalse(vision.is_v_sign(landmarks(), size))

        def frame():
            image = io.BytesIO()
            Image.new("RGB", (320, 320)).save(image, format="PNG")
            image.seek(0)
            return {"frame": (image, "gesture.png")}

        self.assertEqual(self.client.post("/api/camera/gesture", data=frame()).status_code, 403)
        response = self.client.post("/api/camera/gesture", data=frame(), headers=self.headers)
        self.assertEqual(response.json, {"detected": False})
        with patch("fittrack.vision.detect_v_sign", return_value=True):
            response = self.client.post("/api/camera/gesture", data=frame(), headers=self.headers)
            self.assertEqual(response.json, {"detected": True})

    def test_foot_landmark_fallback(self):
        points = [SimpleNamespace(x=0.5, y=0.5, visibility=0.9) for _ in range(33)]
        points[0].y = 0.2
        points[11].x, points[12].x = 0.35, 0.65
        for index in (27, 28):
            points[index].y = 0.9
        for index in (29, 30, 31, 32):
            points[index].y = 0.99
        size = (400, 600)
        self.assertEqual(
            vision.pose_features(points, size, allow_fallback=True)["landmark_source"],
            "partial_feet",
        )
        for index in (29, 30, 31, 32):
            points[index].visibility = 0.2
        self.assertEqual(
            vision.pose_features(points, size, allow_fallback=True)["landmark_source"],
            "ankles",
        )
        with self.assertRaises(ValueError):
            vision.pose_features(points, size)
        for index in (27, 28):
            points[index].visibility = 0.2
        with self.assertRaisesRegex(ValueError, "ankles"):
            vision.pose_features(points, size, allow_fallback=True)

    def setUp(self):
        provider = patch.dict(
            os.environ,
            {
                "AI_PROVIDER": "openai",
                "AI_BASE_URL": "https://api.openai.com/v1",
                "AI_MODEL": "gpt-4o-mini",
                "AI_API_KEY": "",
            },
        )
        provider.start()
        self.addCleanup(provider.stop)
        self.tmp = tempfile.TemporaryDirectory()
        self.path = self.tmp.name + "/test.db"
        self.app = create_app(self.path)
        self.client = self.app.test_client()
        self.headers = self.authenticate(self.client, register=True)

    def tearDown(self):
        self.tmp.cleanup()

    def post(self, url, data):
        return self.client.post(url, json=data, headers=self.headers)

    def analyze(self, raw=None, **extra):
        data = {
            "image": (
                io.BytesIO(
                    raw if raw is not None else (ROOT / "tmp/pose_sample.jpg").read_bytes()
                ),
                "test.jpg",
            ),
            "waist_cm": "80",
            "height_cm": "170",
            "height_mode": "manual",
        } | extra
        return self.client.post("/api/analyze", data=data, headers=self.headers)

    def test_01_actual_pose_save_restart(self):
        r = self.analyze()
        self.assertEqual(r.status_code, 200, r.json)
        result = r.json["result"]
        self.assertAlmostEqual(result["bmi"], result["weight_kg"] / 1.7**2, delta=0.02)
        self.assertTrue(result["demo"])
        self.assertEqual(len(r.json["vision"]["landmarks"]), 33)
        self.assertEqual(self.post("/api/save", {}).status_code, 200)
        self.post("/api/save", {})
        restarted = create_app(self.path).test_client()
        self.authenticate(restarted)
        rows = restarted.get("/api/history").json["records"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["id"], result["id"])
        self.assertEqual(restarted.get("/api/history?q=not-a-real-id").json["records"], [])

    def test_02_bad_image(self):
        self.assertEqual(self.analyze(b"broken").status_code, 400)

    def test_03_missing_landmarks(self):
        b = io.BytesIO()
        Image.new("RGB", (400, 600), "white").save(b, format="PNG")
        r = self.analyze(b.getvalue())
        self.assertEqual(r.status_code, 400)
        self.assertIn("landmarks", r.json["error"])

    def test_04_invalid_measurement(self):
        self.assertEqual(self.analyze(waist_cm="nan").status_code, 400)
        self.assertEqual(self.analyze(height_cm="").status_code, 400)

    def test_unknown_waist_uses_separate_demo_model(self):
        with patch("fittrack.vision.extract", return_value={"shoulder_ratio": 0.25}):
            result = self.analyze(waist_mode="unknown", waist_cm="")
            self.assertEqual(self.analyze(waist_cm="").status_code, 400)
            self.assertEqual(self.analyze(waist_mode="invalid").status_code, 400)
        self.assertEqual(result.status_code, 200)
        value = result.json["result"]
        self.assertIsNone(value["waist_cm"])
        self.assertEqual(value["waist_source"], "unknown")
        self.assertEqual(value["model_version"], "linear-no-waist-v1")
        self.assertTrue(value["demo"])
        low, high = value["weight_range_kg"]
        self.assertLess(low, value["weight_kg"])
        self.assertGreater(high, value["weight_kg"])
        self.assertEqual(
            value["bmi_range"], [round(model.bmi(x, value["height_cm"]), 2) for x in (low, high)]
        )
        self.assertEqual(self.post("/api/save", {"id": value["id"]}).status_code, 200)
        history = self.client.get("/api/history").json["records"]
        self.assertIsNone(history[0]["payload"]["waist_cm"])
        self.assertEqual(history[0]["payload"]["weight_range_kg"], [low, high])
        with self.assertRaisesRegex(ValueError, "Demo models are disabled"):
            model.predict(170, None, 0.25, demo_allowed=False)

    def test_05_calibration(self):
        self.assertAlmostEqual(
            vision.calibrated_height([[10, 10], [10, 210], [80, 10], [80, 350]], 100, 400, 600),
            170,
        )
        with self.assertRaises(ValueError):
            vision.calibrated_height([], 100, 400, 600)
        with self.assertRaises(ValueError):
            vision.calibrated_height([[0, 0], [0, 0], [0, 0], [0, 300]], 100, 400, 600)
        image = io.BytesIO()
        Image.new("RGB", (400, 600)).save(image, format="PNG")
        with patch("fittrack.vision.extract", return_value={"shoulder_ratio": 0.25}):
            result = self.analyze(
                image.getvalue(),
                height_mode="reference",
                reference_cm="100",
                point_space="normalized",
                points=json.dumps([[0.1, 0.1], [0.1, 0.4], [0.4, 0.1], [0.4, 0.61]]),
            )
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json["result"]["height_cm"], 170)
        self.assertIn("reference object", result.json["result"]["height_source"])

    def test_06_bmi(self):
        self.assertAlmostEqual(model.bmi(70, 175), 22.857142857)

    def test_07_model_missing_and_incompatible(self):
        with self.assertRaises(ValueError):
            model.predict(170, 80, 0.25, path=ROOT / "missing.json")
        p = __import__("pathlib").Path(self.tmp.name) / "bad.json"
        p.write_text("{}")
        with self.assertRaises(ValueError):
            model.predict(170, 80, 0.25, path=p)
        with self.assertRaises(ValueError):
            model.predict(170, 80, 0.25, demo_allowed=False)

    def test_08_ai_no_key(self):
        with patch.dict(os.environ, {"AI_API_KEY": ""}):
            r = self.post("/api/assistant", {"message": "Xin chào"})
            self.assertEqual(r.status_code, 400)
            self.assertIn("AI Coach is unavailable", r.json["error"])
            self.assertNotIn("AI_API_KEY", r.json["error"])

    def test_09_ai_timeout_and_error_mock(self):
        with patch.dict(os.environ, {"AI_API_KEY": "test-placeholder"}), patch(
            "fittrack.assistant.requests.post", side_effect=requests.Timeout
        ):
            self.assertEqual(self.post("/api/assistant", {"message": "Xin chào"}).status_code, 400)
        response = Mock(status_code=502)
        response.raise_for_status.side_effect = requests.HTTPError()
        with patch.dict(os.environ, {"AI_API_KEY": "test-placeholder"}), patch(
            "fittrack.assistant.requests.post", return_value=response
        ):
            self.assertEqual(self.post("/api/assistant", {"message": "Xin chào"}).status_code, 400)

    def test_10_ai_plan_save_mock(self):
        plan = self.coach_workout(assistant.DEFAULT_PROFILE)
        response = Mock(status_code=200)
        response.json.return_value = {"choices": [{"message": {"content": json.dumps(plan)}}]}
        with patch.dict(os.environ, {"AI_API_KEY": "test-placeholder"}), patch(
            "fittrack.assistant.requests.post", return_value=response
        ):
            r = self.post("/api/assistant", {"message": "Tạo lịch", "kind": "workout"})
            self.assertEqual(r.status_code, 200)
        self.assertEqual(self.post("/api/plans", r.json).status_code, 200)
        self.assertEqual(self.client.get("/api/plans").json["plans"][0]["payload"]["source"], "ai")
        self.assertIn("reason", r.json["coach"])
        invalid = r.json
        invalid["days"] = []
        self.assertEqual(self.post("/api/plans", invalid).status_code, 400)

    @staticmethod
    def coach_workout(profile, minutes=None, intensity="light"):
        plan = assistant.sample("workout", profile)
        plan.update(reason="Lịch xen kẽ ngày nghỉ.", adjustment="Giảm số lần nếu khó.")
        for day in plan["days"]:
            day["intensity"] = intensity if day["minutes"] else "rest"
            if day["minutes"] and minutes is not None:
                day["minutes"] = minutes
        return plan

    def test_coach_profile_feedback_and_validation(self):
        profile = assistant.DEFAULT_PROFILE | {"sessions": 2, "minutes": 40, "goal": "Sức bền"}
        self.post("/api/profile", profile)
        draft = self.post("/api/sample", {"kind": "workout"}).json
        saved = self.post("/api/plans", draft).json["id"]
        feedback_path = f"/api/plans/{saved}/feedback"
        self.assertEqual(
            self.post(feedback_path, {"day": True, "rating": "hard"}).status_code, 400
        )
        self.assertEqual(self.post(feedback_path, {"day": 8, "rating": "hard"}).status_code, 400)
        self.assertEqual(self.post(feedback_path, {"day": 1, "rating": "bad"}).status_code, 400)
        private_note = "Ghi chú riêng 12345"
        self.assertEqual(
            self.post(
                feedback_path,
                {
                    "day": 1,
                    "rating": "hard",
                    "note": private_note,
                },
            ).status_code,
            200,
        )
        plans = self.client.get("/api/plans").json["plans"]
        self.assertEqual(plans[0]["feedback"][0]["note"], private_note)
        other = self.app.test_client()
        other_headers = self.authenticate(other, username="other_feedback", register=True)
        self.assertEqual(
            other.post(
                feedback_path, json={"day": 0, "rating": "hard"}, headers=other_headers
            ).status_code,
            404,
        )

        request = {"kind": "workout", "message": "Tạo lịch", "include_profile": True}
        response = Mock(status_code=200)
        full_plan = self.coach_workout(profile, intensity="moderate")
        response.json.return_value = {"choices": [{"message": {"content": json.dumps(full_plan)}}]}
        with patch.dict(os.environ, {"AI_API_KEY": "test-placeholder"}), patch(
            "fittrack.assistant.requests.post", return_value=response
        ) as transport:
            self.assertEqual(self.post("/api/assistant", request).status_code, 200)
            sent = json.loads(transport.call_args.kwargs["json"]["messages"][1]["content"])
            self.assertEqual(sent["profile"], profile)
            self.assertNotIn("feedback", sent)
            self.assertEqual(
                self.post("/api/assistant", request | {"include_feedback": True}).status_code, 400
            )
            light_plan = self.coach_workout(profile, minutes=30)
            response.json.return_value = {
                "choices": [{"message": {"content": json.dumps(light_plan)}}]
            }
            result = self.post("/api/assistant", request | {"include_feedback": True})
            self.assertEqual(result.status_code, 200)
            outbound = transport.call_args.kwargs["json"]["messages"][1]["content"]
            sent = json.loads(outbound)
            self.assertEqual(sent["feedback"], {"day": 1, "rating": "hard"})
            self.assertEqual(
                sent["workout_limits"], {"sessions": 2, "minutes": 30, "light_only": True}
            )
            self.assertNotIn(private_note, outbound)
            self.assertNotIn("test-placeholder", outbound)

    def test_coach_meal_checks_avoid_list_and_malformed_provider_content(self):
        self.post("/api/profile", assistant.DEFAULT_PROFILE | {"avoid": "đậu phộng"})
        days = [
            {"day": i, "minutes": 0, "items": ["Sáng: cháo", "Trưa: cơm", "Tối: súp"]}
            for i in range(1, 8)
        ]
        meal = {
            "kind": "meal",
            "days": days,
            "reason": "Món đơn giản.",
            "adjustment": "Đổi món cùng nhóm.",
        }
        request = {"kind": "meal", "message": "Tạo thực đơn", "include_profile": True}
        response = Mock(status_code=200)
        with patch.dict(os.environ, {"AI_API_KEY": "test-placeholder"}), patch(
            "fittrack.assistant.requests.post", return_value=response
        ):
            for content, expected in [
                ("invalid json", 400),
                (json.dumps(meal | {"adjustment": None}), 400),
                (
                    json.dumps(meal, ensure_ascii=False).replace("Sáng: cháo", "Sáng: đậu phộng"),
                    400,
                ),
                (json.dumps(meal), 200),
            ]:
                response.json.return_value = {"choices": [{"message": {"content": content}}]}
                self.assertEqual(self.post("/api/assistant", request).status_code, expected)

    def test_coach_progress_consent_and_symptoms_stay_local(self):
        with patch("fittrack.vision.extract", return_value={"shoulder_ratio": 0.25}):
            first = self.analyze(waist_cm="80").json["result"]
            self.post("/api/save", {"id": first["id"]})
            second = self.analyze(waist_cm="84").json["result"]
            self.post("/api/save", {"id": second["id"]})
        plan = self.post("/api/sample", {"kind": "meal"}).json
        self.post("/api/plans", plan)
        with patch("fittrack.assistant.requests.post") as transport:
            denied = self.post("/api/assistant", {"message": "Tiến độ của tôi?"})
            self.assertIn("Allow access", denied.json["reply"])
            self.assertNotIn("1 meal plans", denied.json["reply"])
            allowed = self.post(
                "/api/assistant",
                {
                    "message": "Tiến độ của tôi?",
                    "include_progress": True,
                },
            )
            self.assertEqual(allowed.json["source"], "progress")
            self.assertIn("1 meal plans", allowed.json["reply"])
            self.assertIn("increased", allowed.json["reply"])
            self.assertIn(assistant.DEMO_NOTICE, allowed.json["reply"])
            self.assertNotIn(first["id"], allowed.json["reply"])
            urgent = self.post(
                "/api/assistant", {"message": "Tôi đau ngực khi tập, nên tiếp tục?"}
            )
            self.assertEqual(urgent.json["source"], "safety")
            self.assertIn("Stop exercising", urgent.json["reply"])
            transport.assert_not_called()

    def test_coach_gemini_omits_private_profile_without_consent(self):
        self.post("/api/profile", assistant.DEFAULT_PROFILE | {"goal": "Hồ sơ riêng"})
        response = Mock(status_code=200)
        response.json.return_value = {
            "candidates": [{"content": {"parts": [{"text": "Chào bạn."}]}}],
        }
        with patch.dict(
            os.environ,
            {
                "AI_PROVIDER": "gemini",
                "AI_BASE_URL": "https://generativelanguage.googleapis.com/v1beta",
                "AI_MODEL": "gemini-test",
                "AI_API_KEY": "test-placeholder",
            },
        ), patch("fittrack.assistant.requests.post", return_value=response) as transport:
            result = self.post(
                "/api/assistant",
                {
                    "message": "Giúp tôi tập đều. Chuỗi riêng test-placeholder, email test@example.org",
                },
            )
            self.assertEqual(result.json["reply"], "Chào bạn.")
            args = transport.call_args
            self.assertTrue(args.args[0].endswith("/models/gemini-test:generateContent"))
            self.assertEqual(args.kwargs["headers"], {"x-goog-api-key": "test-placeholder"})
            sent = json.loads(args.kwargs["json"]["contents"][0]["parts"][0]["text"])
            self.assertEqual(sent["profile"], assistant.DEFAULT_PROFILE)
            self.assertNotIn("test-placeholder", sent["question"])
            self.assertNotIn("test@example.org", sent["question"])
            self.assertNotIn("measurements", sent)

    def test_coach_conversation_and_body_context_are_scoped(self):
        analysis = self.analyze().json["result"]
        other = self.app.test_client()
        other_headers = self.authenticate(other, username="other_coach", register=True)
        response = Mock(status_code=200)
        response.json.return_value = {"choices": [{"message": {"content": "Bắt đầu từ đi bộ."}}]}
        exchange = {"question": "Tôi thích đi bộ, email test@example.org", "reply": "Đi bộ phù hợp."}
        request = {"message": "Vậy tuần đầu làm sao?", "conversation": [exchange]}

        with patch.dict(os.environ, {"AI_API_KEY": "test-only"}), patch(
            "fittrack.assistant.requests.post", return_value=response
        ) as provider:
            def sent():
                return json.loads(provider.call_args.kwargs["json"]["messages"][1]["content"])

            self.assertEqual(self.post("/api/assistant", request).status_code, 200)
            self.assertNotIn("latest_body_result", sent())
            self.assertEqual(sent()["conversation"][0]["reply"], exchange["reply"])
            self.assertNotIn("test@example.org", sent()["conversation"][0]["question"])
            share = request | {"include_body_result": True}
            local = self.post("/api/assistant", share)
            body = sent()["latest_body_result"]
            self.assertEqual(body["estimated_bmi"], analysis["bmi"])
            self.assertEqual(body["entered_waist_cm"], 80)
            self.assertTrue(body["synthetic_demo"])
            self.assertNotIn(analysis["id"], json.dumps(sent()))
            self.assertIn(assistant.DEMO_NOTICE, local.json["reply"])
            self.assertEqual(self.post("/api/save", {"id": analysis["id"]}).status_code, 200)
            self.assertEqual(self.post("/api/assistant", share).status_code, 200)
            self.assertEqual(sent()["latest_body_result"], body)
            self.assertEqual(
                other.post("/api/assistant", json=share, headers=other_headers).status_code, 200
            )
            self.assertEqual(sent()["latest_body_result"], {"available": False})

            provider.reset_mock()
            invalid = request | {"conversation": [exchange] * 5}
            self.assertEqual(self.post("/api/assistant", invalid).status_code, 400)
            provider.assert_not_called()

    def test_11_sample_and_profile(self):
        p = assistant.DEFAULT_PROFILE | {"sessions": 4, "avoid": "đậu phộng"}
        self.assertEqual(self.post("/api/profile", p).status_code, 200)
        for kind in ["workout", "meal"]:
            plan = self.post("/api/sample", {"kind": kind}).json
            self.assertEqual(plan["profile"]["avoid"], "đậu phộng")
            self.assertEqual(self.post("/api/plans", plan).status_code, 200)
        restarted = create_app(self.path).test_client()
        self.authenticate(restarted)
        self.assertEqual(len(restarted.get("/api/plans").json["plans"]), 2)

    def test_12_csrf(self):
        self.assertEqual(self.client.post("/api/save", json={}).status_code, 403)

    def test_drafts_and_saved_plan_crud(self):
        workout = self.post("/api/sample", {"kind": "workout"}).json
        meal = self.post("/api/sample", {"kind": "meal"}).json
        replacement = self.post("/api/sample", {"kind": "workout"}).json
        self.assertEqual(self.post("/api/plans", workout).status_code, 400)
        self.assertEqual(self.post("/api/plans", meal).status_code, 200)
        saved = self.post("/api/plans", replacement | {"source": "ai", "profile": {}, "extra": 1})
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(self.post("/api/plans", replacement).status_code, 400)
        path = "/api/plans/" + str(saved.json["id"])
        self.assertEqual(self.client.delete(path).status_code, 403)
        replacement["days"][0]["minutes"] = False
        self.assertEqual(
            self.client.patch(path, json=replacement, headers=self.headers).status_code, 400
        )
        replacement["days"][0]["minutes"] = 25
        response = self.client.patch(
            path, json=replacement | {"source": "ai"}, headers=self.headers
        )
        self.assertEqual(response.status_code, 200)
        plan = self.client.get("/api/plans").json["plans"][0]["payload"]
        self.assertEqual(plan["days"][0]["minutes"], 25)
        self.assertEqual(plan["source"], "sample")
        self.assertEqual(plan["profile"], assistant.DEFAULT_PROFILE)
        self.assertEqual(self.client.delete(path, headers=self.headers).status_code, 200)
        self.assertEqual(self.client.delete(path, headers=self.headers).status_code, 404)

    def test_input_errors_and_privacy_headers(self):
        self.assertEqual(self.post("/api/assistant", ["bad"]).status_code, 400)
        self.assertEqual(
            self.post("/api/profile", assistant.DEFAULT_PROFILE | {"minutes": 12.5}).status_code,
            400,
        )
        self.assertEqual(self.client.get("/api/history?start=2026-02-30").status_code, 400)
        self.assertEqual(
            self.client.get("/api/history?start=2026-12-02&end=2026-12-01").status_code, 400
        )
        self.assertEqual(self.client.get("/api/history").headers["Cache-Control"], "no-store")
        self.assertEqual(self.client.get("/", headers={"Host": "other.example"}).status_code, 400)
        with patch("fittrack.model.load", side_effect=ValueError("Mô hình bị lỗi")):
            self.assertFalse(self.client.get("/api/status").json["model_ready"])
            self.assertEqual(self.analyze().json["error"], "Mô hình bị lỗi")
        with patch(
            "fittrack.vision.extract",
            side_effect=vision.DetectorUnavailable("MediaPipe không sẵn sàng."),
        ):
            self.assertEqual(self.analyze().status_code, 503)

    def test_analysis_save_id_and_delete(self):
        with patch("fittrack.vision.extract", return_value={"shoulder_ratio": 0.25}):
            previous = self.analyze().json["result"]
            current = self.analyze().json["result"]
        self.assertEqual(self.post("/api/save", {"id": previous["id"]}).status_code, 400)
        self.assertEqual(self.post("/api/save", {"id": current["id"]}).status_code, 200)
        self.assertEqual(
            self.client.delete("/api/history/" + current["id"], headers=self.headers).status_code,
            200,
        )
        self.assertEqual(self.client.get("/api/history").json["records"], [])

    def test_accounts_isolate_data_and_revoke_session(self):
        other = self.app.test_client()
        self.assertEqual(other.get("/api/history").status_code, 401)
        self.assertEqual(other.post("/register", data={"username": "other"}).status_code, 403)
        other_headers = self.authenticate(other, username="other", register=True)
        settings = assistant.DEFAULT_PROFILE | {"goal": "Tăng sức bền", "avoid": "đậu phộng"}
        self.assertEqual(self.post("/api/profile", settings).status_code, 200)
        self.assertEqual(other.get("/api/profile").json["profile"], assistant.DEFAULT_PROFILE)
        with patch("fittrack.vision.extract", return_value={"shoulder_ratio": 0.25}):
            result = self.analyze().json["result"]
        self.assertEqual(self.post("/api/save", {"id": result["id"]}).status_code, 200)
        workout = self.post("/api/sample", {"kind": "workout"}).json
        plan_id = self.post("/api/plans", workout).json["id"]
        self.assertEqual(other.get("/api/history").json["records"], [])
        self.assertEqual(other.get("/api/plans").json["plans"], [])
        self.assertEqual(
            other.delete(f"/api/history/{result['id']}", headers=other_headers).status_code, 404
        )
        self.assertEqual(
            other.delete(f"/api/plans/{plan_id}", headers=other_headers).status_code, 404
        )
        self.assertEqual(
            other.patch(f"/api/plans/{plan_id}", json=workout, headers=other_headers).status_code,
            404,
        )

        with patch("fittrack.assistant.ask", return_value={"reply": "OK"}) as ask:
            for client, headers in ((self.client, self.headers), (other, other_headers)):
                response = client.post(
                    "/api/assistant",
                    json={
                        "message": "Xin chào",
                        "include_profile": True,
                    },
                    headers=headers,
                )
                self.assertEqual(response.status_code, 200)
            self.assertEqual(ask.call_args_list[0].args[1], settings)
            self.assertEqual(ask.call_args_list[1].args[1], assistant.DEFAULT_PROFILE)
            self.assertEqual(len(ask.call_args_list[0].args), 2)
            report = other.post(
                "/api/assistant",
                json={
                    "message": "Tiến độ của tôi?",
                    "include_progress": True,
                },
                headers=other_headers,
            )
            self.assertIn("0 workout plans", report.json["reply"])
            self.assertIn("There are no saved results", report.json["reply"])
            self.assertEqual(ask.call_count, 2)

        cookie = self.client.get_cookie("session").value
        self.assertEqual(
            self.client.post("/logout", data={"csrf": self.headers["X-CSRF-Token"]}).status_code,
            303,
        )
        self.client.set_cookie("session", cookie)
        self.assertEqual(self.client.get("/api/history").status_code, 401)
        self.authenticate(self.client)
        self.assertEqual(len(self.client.get("/api/history").json["records"]), 1)


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(Flows)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    summary = {
        "run": result.testsRun,
        "failures": len(result.failures),
        "errors": len(result.errors),
        "real_pose_model": True,
        "ai_calls": "mocked, no live AI verification",
        "not_run": [
            "physical camera and permission denial",
            "reference height accuracy on real measured subjects",
            "real weight MAE",
            "live AI provider",
        ],
    }
    print(json.dumps(summary, indent=2))
    raise SystemExit(not result.wasSuccessful())
