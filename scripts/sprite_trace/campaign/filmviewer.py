"""Capture two frame-stepped comparisons from the local offline viewer."""

from pathlib import Path

from playwright.sync_api import sync_playwright

Path("film").mkdir(exist_ok=True)
with sync_playwright() as pw:
    b = pw.chromium.launch(
        executable_path="/usr/bin/chromium",
        args=["--enable-unsafe-swiftshader", "--use-angle=swiftshader"],
    )
    p = b.new_page(viewport={"width": 1920, "height": 1080})
    p.goto(Path("CastViewer/index.html").absolute().as_uri())
    for n, action in [
        ("RobinTown", "WalkingUpright"),
        ("LadyMarian", "RunningUpright"),
    ]:
        p.select_option("#who", value=n)
        p.wait_for_function('!document.querySelector("#clip").disabled', timeout=120000)
        p.select_option("#clip", label=action)
        p.click("#match")
        p.wait_for_timeout(600)
        p.mouse.move(900, 480)
        p.mouse.down()
        for i in range(75):
            p.mouse.move(900 + i * 2, 480 - i * 0.5)
            p.evaluate(
                'i=>{let s=document.querySelector("#pos");s.value=i%(Number(s.max)+1);s.dispatchEvent(new Event("input"))}',
                i,
            )
            p.evaluate(
                "()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(()=>r(1))))"
            )
            p.screenshot(path=f"film/{n}-{i:03}.jpg", quality=92)
            if i % 15 == 0:
                print(n, i, flush=True)
        p.mouse.up()
    b.close()
