"""beta.4 V3 in real browsers, on the production build (tests/local-server.mjs, sample answers).

Replaces r3.browser.mjs, r3.parity.mjs, v12.browser.mjs and d2-layout.browser.mjs, which drove
screens and layouts that V3 removed. No model is called.

    npm run build && node tests/local-server.mjs &
    python tests/v3_browser.py [base url]       needs Python Playwright with chromium, firefox, webkit
"""
import re
import sys
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor
from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:4401"
SHORT = "Câu hỏi được gửi tới OpenAI hoặc Google Gemini. Đừng nhập thông tin nhạy cảm. Chi tiết"
RUNS = [("chromium", 1440, 900, 21), ("chromium", 390, 844, 22), ("firefox", 1280, 800, 23), ("webkit", 390, 844, 24), ("webkit", 1280, 800, 25), ("chromium", 360, 740, 26)]
TESTS = []
REVOKING = threading.Lock()  # a withdrawn source counts for every page on this server


def test(fn):
    TESTS.append(fn)
    return fn


class Page:
    def __init__(self, browser, w, h, client):
        self.browser, self.w, self.h, self.client, self.wide = browser, w, h, client, w >= 900
        self.contexts = []

    def open(self, who="guest", hash="", ctx=None):
        if ctx is None:
            ctx = self.browser.new_context(viewport={"width": self.w, "height": self.h}, locale="vi-VN", has_touch=not self.wide,
                                           extra_http_headers={"x-client": str(self.client), "x-survey": who if who == "guest" else f"account{self.client}"})
            self.contexts.append(ctx)
        self.p = ctx.new_page()
        self.p.set_default_timeout(8000)
        self.errors = []
        self.p.on("pageerror", lambda e: self.errors.append(str(e)))
        self.go(hash)
        return self.p

    def go(self, hash=""):
        self.p.goto("about:blank")
        self.p.goto(BASE + "/" + hash)
        self.p.wait_for_selector('html[data-mounted="1"]')

    def ask(self, q, n):
        self.p.fill("#chat-input", q)
        self.p.press("#chat-input", "Enter")
        self.p.locator(".turn .a").nth(n).wait_for(state="attached")
        self.p.wait_for_timeout(200)

    def note(self):
        return re.sub(r"\s+", " ", self.p.inner_text("#composer-help")).strip()

    def menu(self):
        if not self.wide:
            self.p.click(".menu-btn")

    def box(self, sel, n=0):
        return self.p.locator(sel).nth(n).evaluate("e=>{const r=e.getBoundingClientRect();return {top:r.top,bottom:r.bottom,height:r.height}}")

    def last_question_in_view(self):
        return self.p.evaluate("""()=>{const c=document.querySelector('.conversation').getBoundingClientRect(),q=[...document.querySelectorAll('.turn .q')].pop().getBoundingClientRect();
          return q.top>=c.top-1&&q.bottom<=c.bottom+1}""")

    def no_page_scroll(self):
        assert self.p.evaluate("document.documentElement.scrollWidth-innerWidth") <= 0, "sideways overflow"
        assert self.p.evaluate("document.documentElement.scrollHeight-innerHeight") <= 0, "the page itself scrolls during a chat"


@test
def notice_guest(x):
    p = x.open()
    assert "máy chủ ScholarLens" in x.note() and "Google có thể dùng" in x.note(), "full notice before the first send"
    sent = []
    p.on("request", lambda r: sent.append(r.headers.get("x-scholarlens-notice")) if r.url.endswith("/api/chat") else None)
    x.ask("Câu hỏi một?", 0)
    assert x.note() == SHORT, x.note()
    assert sent == ["adaptive-rag/openai"], sent
    p.click("#composer-help button")
    p.wait_for_selector("#hp-privacy")
    assert "OpenAI" in p.inner_text(".privacy-list")
    p.keyboard.press("Escape")
    x.go()
    assert "máy chủ ScholarLens" in x.note(), "a new session shows the full notice again"


@test
def notice_and_history_account(x):
    p = x.open("account")
    q = "Câu hỏi lịch sử?"
    x.ask(q, 0)
    assert x.note() == SHORT
    with REVOKING:
        x.go()
        x.menu()
        item = p.locator('[data-a="hist-thread"]:visible', has_text=q).first
        item.click()
        p.wait_for_selector(".turn .a")
        assert "máy chủ ScholarLens" in x.note(), "a reopened conversation shows the full notice until this page sends"
        names = p.locator(".sources .src-title").all_inner_texts()
        assert len(names) == 3 and not any(re.search(r"\b(H26|HUST|DOC)-", n) for n in names), names
        # A withdrawn source: the stored answer is withheld.
        p.request.get(BASE + "/__local/revoke/HUST-002")
        try:
            x.go()
            x.menu()
            p.locator('[data-a="hist-thread"]:visible', has_text=q).first.click()
            p.wait_for_selector(".turn")
            p.wait_for_timeout(300)
            assert "Đoạn 1 của câu trả lời mẫu" not in p.inner_text(".conversation"), "withheld after revocation"
        finally:
            p.request.get(BASE + "/__local/admit/HUST-002")
    # Delete in two taps.
    x.go()
    x.menu()
    p.locator('[data-a="hist-delete"]:visible').first.wait_for()
    left = p.locator('[data-a="hist-delete"]:visible').count()
    p.locator('[data-a="hist-delete"]:visible').first.click()
    with p.expect_response(lambda r: "/api/threads/" in r.url and r.request.method == "DELETE") as gone:
        p.locator('[data-a="hist-delete-yes"]:visible').click()
    assert gone.value.ok
    p.wait_for_timeout(400)
    assert p.locator('[data-a="hist-thread"]:visible').count() == left - 1


@test
def follow_up_is_shown_and_reading_is_not_moved(x):
    p = x.open()
    x.ask("Câu hỏi một?", 0)
    x.ask("Câu hỏi hai?", 1)
    assert x.last_question_in_view(), "answer after a follow-up"
    x.no_page_scroll()
    p.fill("#chat-input", "[[slow]] Câu hỏi ba?")
    p.press("#chat-input", "Enter")
    p.wait_for_selector(".pending-turn")
    p.wait_for_timeout(150)
    assert x.last_question_in_view(), "pending question"
    p.evaluate("document.querySelector('.conversation').scrollTop=40")
    p.wait_for_timeout(100)
    p.locator(".turn .a").nth(2).wait_for(state="attached")
    p.wait_for_timeout(300)
    top = p.evaluate("document.querySelector('.conversation').scrollTop")
    assert abs(top - 40) <= 2, f"the reader's place moved to {top}"
    p.click(".new-reply")
    p.wait_for_timeout(300)
    assert x.last_question_in_view(), "the button leads to the new answer"
    x.no_page_scroll()


@test
def composer(x):
    p = x.open()
    x.ask("Câu hỏi một?", 0)
    one = x.box("#chat-input")["height"]
    assert one <= 48, one
    p.fill("#chat-input", "Dòng một")
    p.press("#chat-input", "Shift+Enter")
    p.keyboard.type("Dòng hai")
    assert p.input_value("#chat-input") == "Dòng một\nDòng hai" and x.box("#chat-input")["height"] > one + 10
    p.fill("#chat-input", "tiếng Việt có dấu " * 50)
    tall = x.box("#chat-input")["height"]
    assert 120 <= tall <= 150, tall
    assert x.box(".conversation")["bottom"] <= x.box(".composer")["top"] + 1, "the composer covers the answer"
    # The conversation and the composer share one axis and one width.
    left = p.evaluate("['.turn','.composer-box'].map(q=>{const r=document.querySelector(q).getBoundingClientRect();return [r.left,r.width]})")
    assert abs(left[0][0] - left[1][0]) <= 1 and abs(left[0][1] - left[1][1]) <= 1, left
    x.no_page_scroll()
    # Enter that ends an IME composition does not send.
    p.fill("#chat-input", "đang gõ")
    p.evaluate("document.querySelector('#chat-input').dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true,cancelable:true,isComposing:true}))")
    p.wait_for_timeout(150)
    assert p.input_value("#chat-input") == "đang gõ" and p.locator(".turn").count() == 1
    p.fill("#chat-input", "")
    assert abs(x.box("#chat-input")["height"] - one) <= 1, "back to one row"


@test
def citations(x):
    p = x.open()
    x.ask("Câu hỏi một?", 0)
    marks = p.locator(".answer .cite").all_inner_texts()
    assert marks[:5] == ["1", "2", "2", "3", "4"], marks  # reading order E3, E1, E1, E2, E4; the doubled marker once
    rows = [re.sub(r"\s+", " ", t).strip() for t in p.locator(".src-item").all_inner_texts()]
    assert len(rows) == 3 and rows[1].startswith("2, 4 ") and "14/05/2026" in rows[1], rows
    assert not re.search(r"\b(H26|HUST|DOC)-|\[E\d", p.inner_text(".conversation")), "an internal code is visible"
    p.locator(".answer .cite").nth(0).click()
    p.wait_for_selector("#dr-title")
    panel = lambda: p.inner_text(".drawer.evidence")
    assert p.inner_text("#dr-title") == "Nguồn 1 trên 4" and "mẫu thứ ba" in panel() and "NO-SUCH" not in panel()
    p.click('[aria-label="Nguồn sau"]')
    assert p.inner_text("#dr-title") == "Nguồn 2 trên 4" and "mẫu thứ nhất" in panel()
    assert p.get_attribute(".drawer.evidence a.btn", "href") == "https://hust.edu.vn/"
    p.keyboard.press("ArrowRight")
    p.wait_for_timeout(100)
    assert "mẫu thứ hai" in panel() and p.locator(".drawer.evidence a.btn").count() == 0, "no link is invented"
    p.keyboard.press("Escape")
    p.wait_for_timeout(150)
    assert p.locator("#dr-title").count() == 0
    assert p.evaluate("document.activeElement.classList.contains('cite')"), "focus returns to a number in the text"


@test
def removed_routes_and_no_sample_data(x):
    p = x.open()
    for r in ("eligibility", "checklist", "conflict"):
        x.go(f"#/{r}?p=HUST-048")
        p.wait_for_timeout(200)
        assert "NCKU NRSL" in p.inner_text("main h1"), r
        assert p.url.split("#")[1].startswith("/detail"), p.url
        assert not re.search(r"SYNTHETIC|dữ liệu mẫu|SYN-", p.inner_text("body"), re.I), r
        assert "Chọn kỳ tuyển ở trên" not in p.inner_text("main") and "20/11/2026" in p.inner_text(".facts"), "the only cycle is chosen"


@test
def explore_order_and_programme_handoff(x):
    p = x.open(hash="#/explore")
    when = p.locator(".prog .when").all_inner_texts()
    dates = [re.search(r"(\d\d)/(\d\d)/(\d{4})", t) for t in when]
    keys = ["".join(reversed(d.groups())) if d else "" for d in dates]
    assert len(keys) == 30 and keys == sorted(keys, reverse=True), keys  # newest first, undated last
    assert not any("hạn" in t.lower() for t in when)
    p.fill("#ex-q", "dai loan")
    n = p.locator(".prog").count()
    assert 0 < n < 30, n
    assert p.evaluate("document.documentElement.scrollWidth-innerWidth") <= 0
    x.go("#/detail?p=HUST-048")
    sent = []
    p.on("request", lambda r: sent.append(r.post_data) if r.url.endswith("/api/chat") else None)
    p.locator('main [data-a="ask"]').first.click()
    p.wait_for_selector("#chat-input")
    assert "NCKU NRSL" in p.get_attribute("#scope-toggle", "aria-label") and p.input_value("#chat-input") and not sent, "filled in, not sent"
    p.press("#chat-input", "Enter")
    p.wait_for_selector(".turn .a")
    assert '"programmeId":"HUST-048"' in sent[0], sent


@test
def saved_programmes(x):
    p = x.open(hash="#/explore")
    p.locator(".bookmark").first.click()
    p.locator("main, .toast, [role=dialog], [role=status]").locator("visible=true").filter(has_text="Đăng nhập").first.wait_for()
    p = x.open("account", "#/explore")
    b = p.locator(".bookmark").first
    before = b.get_attribute("aria-pressed")
    with p.expect_response(lambda r: "/api/saved" in r.url):
        b.click()
    x.go("#/saved")
    assert p.locator(".prog").count() == (0 if before == "true" else 1)
    x.go("#/explore")
    with p.expect_response(lambda r: "/api/saved" in r.url):
        p.locator(".bookmark").first.click()


@test
def errors_keep_the_question(x):
    p = x.open()
    x.ask("[[quota]] Hạn nộp?", 0)
    assert "Không thể trả lời" in p.inner_text(".err") and "[[quota]] Hạn nộp?" in p.inner_text(".turn .q")
    p.click('[data-a="retry"]')
    p.locator(".err").nth(1).wait_for(state="attached")
    x.no_page_scroll()


def run(spec):
    name, w, h, client = spec
    out = []
    with sync_playwright() as pw:
        browser = getattr(pw, name).launch()
        version = browser.version
        for fn in TESTS:
            x = Page(browser, w, h, client)
            try:
                fn(x)
                assert not x.errors, x.errors
                out.append((fn.__name__, None))
            except Exception as e:  # one failure must not hide the others
                line = traceback.extract_tb(e.__traceback__)[1].lineno if len(traceback.extract_tb(e.__traceback__)) > 1 else 0
                out.append((fn.__name__, f"line {line}: {str(e)[:400]}"))
            for c in x.contexts:
                c.close()
        browser.close()
    return f"{name} {version} {w}x{h}", out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    failed = total = 0
    with ThreadPoolExecutor(3) as pool:
        for label, out in pool.map(run, RUNS):
            bad = [(n, e) for n, e in out if e]
            total, failed = total + len(out), failed + len(bad)
            print(f"{label}: {len(out) - len(bad)}/{len(out)}")
            for n, e in bad:
                print("   FAIL", n, e)
    print(f"browser tests {total}, failed {failed}")
    sys.exit(1 if failed else 0)
