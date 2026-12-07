from common import ROOT
from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    browser = p.chromium.launch(
        executable_path="C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
        headless=True,
    )
    page = browser.new_page(viewport={"width": 1280, "height": 720})
    page.goto((ROOT / "docs/slides.html").as_uri())
    (ROOT / "tmp/slide_render").mkdir(parents=True, exist_ok=True)
    for i in range(10):
        page.evaluate(f"n={i};go(0)")
        page.screenshot(path=str(ROOT / f"tmp/slide_render/{i+1:02}.png"))
        assert page.locator(".slide.active h1").evaluate(
            "(e)=>e.getBoundingClientRect().bottom < innerHeight-100"
        )
        assert page.locator(".slide.active ul").evaluate(
            "(e)=>e.getBoundingClientRect().bottom < innerHeight-45"
        )
    page.pdf(
        path=str(ROOT / "docs/FitTrack_Slides.pdf"),
        prefer_css_page_size=True,
        print_background=True,
    )
    browser.close()
