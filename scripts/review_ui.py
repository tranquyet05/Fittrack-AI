import json
from pathlib import Path
from playwright.sync_api import sync_playwright

root = Path.cwd()
with sync_playwright() as p:
    b = p.chromium.launch(
        executable_path="C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
        headless=True,
    )
    page = b.new_page(viewport={"width": 1440, "height": 1000})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto("http://127.0.0.1:5000")
    page.wait_for_function("document.getElementById('mode').textContent.includes('MINH HỌA')")
    for width in [320, 390, 768, 1440]:
        page.set_viewport_size({"width": width, "height": 1000})
        for name in ["analysis", "history", "workout", "meal", "chat"]:
            page.locator(f"[data-page={name}]").click()
            page.wait_for_timeout(320)
            assert page.evaluate(
                "document.documentElement.scrollWidth <= innerWidth"
            ), f"Overflow {width} {name}"
    page.locator("[data-page=analysis]").click()
    page.locator("#heightMode").select_option("reference")
    assert page.locator("#calibrationTools").is_visible()
    page.locator("#heightMode").select_option("manual")
    assert not page.locator("#calibrationTools").is_visible()
    page.locator("[data-page=chat]").click()
    page.locator("[data-prompt]").first.click()
    assert page.locator("#question").input_value()
    page.screenshot(
        path=str(root / "evidence/07_assistant.png"), full_page=True, animations="disabled"
    )
    page.locator("[data-page=meal]").click()
    page.locator("[data-sample=meal]").click()
    page.locator("#mealDraft button").wait_for()
    assert page.locator("#mealDraft .plan-day").count() == 7
    page.screenshot(
        path=str(root / "evidence/08_meal_editor.png"), full_page=True, animations="disabled"
    )
    assert not errors, errors
    result = {
        "status": "PASS",
        "viewports": [320, 390, 768, 1440],
        "pages": ["analysis", "history", "workout", "meal", "chat"],
        "extra_checks": [
            "calibration controls visibility",
            "assistant prompt chips",
            "seven-day meal editor",
        ],
        "javascript_errors": errors,
    }
    (root / "evidence/ui_review.json").write_text(json.dumps(result, indent=2))
    print(result)
    b.close()
