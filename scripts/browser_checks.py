"""Run Edge checks with a temporary database and no live AI calls."""

import json
import os
import tempfile
from pathlib import Path
from threading import Thread

from common import ROOT
from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server

# Set before importing app, so .env cannot override either test setting.
os.environ.update(AI_API_KEY="", COOKIE_SECURE="0", DEMO_MODE="1")
from app import LocalRequestHandler, create_app
from fittrack import assistant, storage


def register(page, url):
    page.goto(url + "/register")
    expect(page.locator(".auth-switch").get_by_role("link", name="Sign in")).to_be_visible()
    username = "test_" + str(id(page))
    page.locator("#username").fill(username)
    expect(page.locator("#password")).to_have_attribute("maxlength", "8")
    expect(page.locator("#passwordHint")).to_be_hidden()
    register_button = page.get_by_role("button", name="Sign up", exact=True)
    register_button.click()
    expect(page.locator("#passwordHint")).to_be_visible()
    page.locator("#password").fill("Fit12345")
    assert not page.locator("#password").evaluate("(input) => input.checkValidity()")
    expect(page.locator("#passwordHint")).to_be_visible()
    page.locator("#password").fill("Fit@123")
    expect(page.locator("#passwordHint")).to_be_hidden()
    page.get_by_role("button", name="Show password", exact=True).click()
    expect(page.locator("#password")).to_have_attribute("type", "text")
    expect(page.locator("#confirm_password")).to_have_attribute("type", "text")
    expect(page.locator("[data-eye-closed]")).to_be_visible()
    page.get_by_role("button", name="Hide password", exact=True).click()
    expect(page.locator("#password")).to_have_attribute("type", "password")
    expect(page.locator("[data-eye-open]")).to_be_visible()
    page.locator("#confirm_password").fill("Fit@124")
    assert page.locator("#confirm_password").evaluate("input => input.validity.customError")
    page.locator("#confirm_password").fill("Fit@123")
    register_button.click()
    expect(page.locator("#analysis")).to_be_visible()
    return username


def check(browser, url):
    page = browser.new_page(viewport={"width": 1440, "height": 1000})
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    username = register(page, url)
    expect(page.locator(".privacy-card, .footer-meta, .mode-line")).to_have_count(0)
    expect(page.locator("#coachImageAvailability")).to_contain_text("Configure AI Coach")
    expect(page.locator(".brand img")).to_have_attribute("src", "/static/fittrack-mark.svg")
    page.get_by_role("button", name="Open account profile").click()
    expect(page.locator("#account")).to_be_visible()
    page.locator("[data-page=chat]").click()
    expect(page.locator("#chat .ai-settings-card")).to_be_visible()
    page.route(
        "**/api/settings/ai",
        lambda route: route.fulfill(json={
            "ai_ready": route.request.method == "POST",
            "ai_key_source": "session" if route.request.method == "POST" else "none",
        }),
    )
    expect(page.locator("#geminiKey")).to_have_attribute("type", "password")
    page.locator("#geminiKey").fill("example-gemini-key-for-test")
    page.get_by_role("button", name="Test and use key").click()
    expect(page.locator("#aiKeyStatus")).to_contain_text("is active")
    expect(page.locator("#geminiKey")).to_be_empty()
    page.get_by_role("button", name="Remove test key").click()
    expect(page.locator("#aiKeyStatus")).to_have_text("No AI key is configured.")
    page.unroute("**/api/settings/ai")
    page.get_by_role("button", name="Open account profile").click()
    page.locator("#accountName").fill("Tên 123")
    page.locator("#accountForm button").click()
    expect(page.locator("#accountError")).to_contain_text("Full names")
    page.locator("#accountName").fill("Nguyễn Ánh")
    page.locator("#accountPhoto").set_input_files(str(ROOT / "tmp" / "pose_sample.jpg"))
    page.locator("#accountForm button").click()
    expect(page.locator("#notice")).to_contain_text("Account profile saved")
    expect(page.locator("#account [data-account-avatar] img")).to_be_visible()
    page.locator("[data-page=chat]").click()
    expect(page.locator(".chat-title")).to_contain_text("Hello, Nguyễn Ánh!")
    page.locator("[data-page=analysis]").click()
    page.locator("#upload").set_input_files(str(ROOT / "tmp" / "pose_sample.jpg"))
    expect(page.locator("#canvas")).to_be_visible()
    page.locator("#waist").fill("80")
    page.locator("#height").fill("170")
    page.locator("#analyze").click()
    expect(page.locator("#result")).to_contain_text("Manually entered height", timeout=30000)
    expect(page.locator("#result")).to_contain_text("BMI")
    page.locator("#height").fill("99")
    page.locator("#analyze").click()
    expect(page.locator("#analysisStatus")).to_contain_text("120–230 cm")
    expect(page.locator("#result")).to_contain_text("BMI")
    expect(page.locator("#height")).to_have_value("99")
    page.locator("#height").fill("170")
    page.locator("#result .primary").click()
    expect(page.locator("#result .primary")).to_be_disabled()
    expect(page.locator("#notice")).to_contain_text("Saved:")
    page.locator("[data-page=history]").click()
    expect(page.locator("#records .card")).to_have_count(1)
    page.locator("#records button").click()
    page.locator("#deleteDialog").get_by_role("button", name="Cancel").click()
    expect(page.locator("#records .card")).to_have_count(1)
    page.locator("#records button").click()
    page.locator("#deleteDialog").get_by_role("button", name="Delete", exact=True).click()
    expect(page.locator("#records .empty-state")).to_be_visible()

    page.locator("[data-page=analysis]").click()
    page.locator("#waistUnknown").check()
    expect(page.locator("#waist")).to_be_disabled()
    page.locator("#analyze").click()
    expect(page.locator("#result")).to_contain_text("No waist measurement", timeout=30000)
    expect(page.locator("#result")).to_contain_text("linear-no-waist-v1")
    expect(page.locator("#result")).to_contain_text("Demo weight range")
    page.locator("#result .primary").click()
    expect(page.locator("#notice")).to_contain_text("Saved:")
    page.locator("[data-page=history]").click()
    expect(page.locator("#records")).to_contain_text("No waist measurement")
    expect(page.locator("#records")).to_contain_text("Demo weight range")

    page.locator("[data-page=chat]").click()
    page.locator("[name=goal]").fill("Kiểm tra hồ sơ")
    page.locator("#profileForm button").click()
    expect(page.locator("#notice")).to_contain_text("Training profile saved")
    page.locator("#question").fill("Gợi ý bắt đầu tập")
    page.locator("#chatForm button[type=submit]").click()
    expect(page.locator("#notice")).to_contain_text("AI Coach is unavailable")
    expect(page.locator("#question")).to_have_value("Gợi ý bắt đầu tập")
    expect(page.locator("#messages > *")).to_have_count(0)
    page.locator("#progressButton").click()
    expect(page.locator("#messages")).to_contain_text("On-device summary")
    expect(page.locator("#messages")).to_contain_text("not been validated on real people")

    for kind in ("workout", "meal"):
        page.locator(f"[data-page={kind}]").click()
        page.locator(f"[data-sample={kind}]").click()
        expect(page.locator(f"#{kind}Draft")).to_contain_text("Sample plan")
    for kind in ("workout", "meal"):
        page.locator(f"[data-page={kind}]").click()
        list_route = "**/api/plans?**"
        if kind == "workout":
            page.route(list_route, lambda route: route.fulfill(
                status=503, json={"error": "Saved plans are temporarily unavailable."}
            ))
        page.locator(f"#{kind}Draft button.primary").click()
        if kind == "workout":
            expect(page.locator("#notice")).to_contain_text("Plan saved.")
            expect(page.locator("#workoutListStatus")).to_contain_text("temporarily unavailable")
            page.unroute(list_route)
            page.locator("[data-page=workout]").click()
        saved = page.locator(f"#{kind}Saved details")
        expect(saved).to_have_count(1)
        saved.locator("summary").click()
        saved.get_by_role("button", name="Edit").click()
        page.locator(f"#{kind}Draft textarea").first.fill("Nội dung mẫu đã chỉnh.")
        page.locator(f"#{kind}Draft button.primary").click()
        expect(page.locator("#notice")).to_contain_text("Plan updated")
        saved.locator("summary").click()
        expect(saved).to_contain_text("Nội dung mẫu đã chỉnh.")
        saved.get_by_label("Feedback rating").select_option("hard")
        saved.get_by_label("Feedback notes").fill("Mẫu hơi khó theo.")
        saved.get_by_role("button", name="Save feedback").click()
        expect(page.locator("#notice")).to_contain_text("Feedback saved")
        saved.get_by_role("button", name="Delete plan").click()
        page.locator("#deleteDialog").get_by_role("button", name="Delete", exact=True).click()
        expect(saved).to_have_count(0)

    for width in (390, 320):
        page.set_viewport_size({"width": width, "height": 844})
        for screen in ("analysis", "history", "workout", "meal", "chat", "account"):
            if screen == "account":
                page.get_by_role("button", name="Open account profile").click()
            else:
                page.locator(f"[data-page={screen}]").click()
            expect(page.locator(f"#{screen}")).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (
                screen,
                width,
            )
    page.reload()
    page.get_by_role("button", name="Open account profile").click()
    expect(page.locator("#accountName")).to_have_value("Nguyễn Ánh")
    page.locator("#removeAvatar").check()
    page.locator("#accountForm button").click()
    expect(page.locator("#removeAvatarRow")).to_be_hidden()
    page.locator("[data-page=chat]").click()
    expect(page.locator("[name=goal]")).to_have_value("Kiểm tra hồ sơ")
    page.get_by_role("button", name="Sign out").click()
    expect(page.locator("#username")).to_be_visible()
    page.locator("#username").fill(username)
    page.locator("#password").fill("Fit@123")
    page.get_by_role("button", name="Sign in", exact=True).click()
    page.locator("[data-page=chat]").click()
    expect(page.locator("[name=goal]")).to_have_value("Kiểm tra hồ sơ")
    page.locator("[data-page=history]").click()
    page.go_back()
    expect(page.locator("#chat")).to_be_visible()
    assert not errors, errors


def check_gesture_capture(browser, url):
    page = browser.new_page(permissions=["camera"])
    detections = []

    def gesture_response(route):
        detections.append(route.request.method)
        route.fulfill(json={"detected": True})

    page.route("**/api/camera/gesture", gesture_response)
    try:
        register(page, url)
        page.locator("#camera").click()
        expect(page.locator("#canvas")).to_be_visible(timeout=12000)
        expect(page.locator("#video")).to_be_hidden()
        expect(page.locator("#captureState")).to_have_text("Photo selected")
        assert detections == ["POST", "POST"], detections
    finally:
        page.close()


def check_coach_image_review(browser, url):
    page = browser.new_page()
    uploads = []

    def coach_review(route):
        uploads.append(route.request.post_data_buffer)
        route.fulfill(json={
            "source": "ai",
            "notes": ["Your whole body is in frame."],
            "compliment": "You look relaxed and confident in this pose.",
        })

    page.route(
        "**/api/status",
        lambda route: route.fulfill(json={"model_ready": True, "demo": True, "ai_ready": True}),
    )
    page.route("**/api/analyze/coach", coach_review)
    try:
        register(page, url)
        page.locator("#upload").set_input_files(str(ROOT / "tmp" / "pose_sample.jpg"))
        expect(page.locator("#canvas")).to_be_visible()
        page.locator("#waist").fill("80")
        page.locator("#height").fill("170")
        page.locator("#analyze").click()
        expect(page.locator("#result")).to_be_visible(timeout=30000)
        expect(page.locator("#coachImageReview")).to_contain_text("Your whole body is in frame.")
        expect(page.locator(".coach-compliment")).to_contain_text("relaxed and confident")
        assert len(uploads) == 1 and b'name="consent"' in uploads[0]
    finally:
        page.close()


def check_pagination(browser, url, database):
    page = browser.new_page(viewport={"width": 360, "height": 800})
    try:
        username = register(page, url)
        with storage.connect(database) as conn:
            user_id = conn.execute("SELECT id FROM users WHERE username=?", (username,)).fetchone()[0]
            for index in range(11):
                stamp = "2026-12-06T10:00:00+00:00"
                record_id = f"10000000-0000-4000-8000-{index:012d}"
                record = {
                    "id": record_id, "created_at": stamp, "height_cm": 170, "waist_cm": 80,
                    "weight_kg": 60, "bmi": 20.76, "model_version": "test", "demo": True,
                }
                conn.execute(
                    "INSERT INTO analyses(id, created_at, payload, user_id) VALUES (?,?,?,?)",
                    (record_id, stamp, json.dumps(record), user_id),
                )
                for kind in ("workout", "meal"):
                    payload = json.dumps(assistant.sample(kind, assistant.DEFAULT_PROFILE))
                    conn.execute(
                        "INSERT INTO plans(created_at, kind, payload, user_id) VALUES (?,?,?,?)",
                        (stamp, kind, payload, user_id),
                    )
        page.reload()
        expect(page.locator("#overviewCount")).to_have_text("11")
        page.locator("[data-page=history]").click()
        expect(page.locator("#records > article")).to_have_count(10)
        history_nav = page.locator("#historyPagination")
        history_nav.get_by_role("button", name="Next page").click()
        expect(history_nav).to_contain_text("Page 2 of 2")
        expect(page.locator("#records > article")).to_have_count(1)
        page.locator("#records button").click()
        page.locator("#deleteDialog").get_by_role("button", name="Delete", exact=True).click()
        expect(history_nav).to_be_hidden()
        expect(page.locator("#records > article")).to_have_count(10)

        page.locator("[data-page=workout]").click()
        workout_nav = page.locator("#workoutPagination")
        workout_nav.get_by_role("button", name="Next page").click()
        expect(workout_nav).to_contain_text("Page 2 of 2")
        page.locator("[data-page=meal]").click()
        meal_nav = page.locator("#mealPagination")
        expect(meal_nav).to_contain_text("Page 1 of 2")
        meal_nav.get_by_role("button", name="Next page").click()
        expect(page.locator("#mealSaved > details")).to_have_count(1)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    finally:
        page.close()


if __name__ == "__main__":
    edge = Path(
        os.environ.get(
            "FITTRACK_EDGE", r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
        )
    )
    with tempfile.TemporaryDirectory() as temp:
        database = Path(temp) / "browser.db"
        server = make_server(
            "127.0.0.1",
            0,
            create_app(database),
            threaded=True,
            request_handler=LocalRequestHandler,
        )
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(
                    executable_path=str(edge),
                    headless=True,
                    args=["--use-fake-device-for-media-stream"],
                )
                check(browser, f"http://127.0.0.1:{server.server_port}")
                check_gesture_capture(browser, f"http://127.0.0.1:{server.server_port}")
                check_coach_image_review(browser, f"http://127.0.0.1:{server.server_port}")
                check_pagination(browser, f"http://127.0.0.1:{server.server_port}", database)
                browser.close()
        finally:
            server.shutdown()
            worker.join()
            server.server_close()
    print(
        "PASS: analysis, history, profile, workout, meal, missing AI key, desktop and mobile (390/320 px)."
    )
    print("PASS: automatic capture after two V-sign responses, using a simulated camera.")
    print("PASS: analyze and save a result without a waist measurement.")
    print("PASS: change/remove account avatar and display AI photo feedback after analysis.")
    print("PASS: history and plan pagination, totals, and recovery after removing the final item.")
