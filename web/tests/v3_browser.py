"""beta.4 V3 in real browsers, on the production build (tests/local-server.mjs, sample answers).

Replaces r3.browser.mjs, r3.parity.mjs, v12.browser.mjs and d2-layout.browser.mjs, which drove
screens and layouts that V3 removed. No model is called.

    npm run build && node tests/local-server.mjs &
    python tests/v3_browser.py [base url]       needs Python Playwright with chromium, firefox, webkit
"""

import json
import re
import sys
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:4401"
SHORT = "Câu hỏi được gửi tới OpenAI hoặc Google Gemini. Đừng nhập thông tin nhạy cảm. Chi tiết"
RUNS = [
    ("chromium", 1440, 900, 21),
    ("chromium", 390, 844, 22),
    ("firefox", 1280, 800, 23),
    ("webkit", 390, 844, 24),
    ("webkit", 1280, 800, 25),
    ("chromium", 360, 740, 26),
]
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
            ctx = self.browser.new_context(
                viewport={"width": self.w, "height": self.h},
                locale="vi-VN",
                has_touch=not self.wide,
                extra_http_headers={
                    "x-client": str(self.client),
                    "x-survey": who if who == "guest" else f"account{self.client}",
                },
            )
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
        return (
            self.p.locator(sel)
            .nth(n)
            .evaluate(
                "e=>{const r=e.getBoundingClientRect();return {top:r.top,bottom:r.bottom,height:r.height}}"
            )
        )

    def last_question_in_view(self):
        return self.p.evaluate("""()=>{const c=document.querySelector('.conversation').getBoundingClientRect(),q=[...document.querySelectorAll('.turn .q')].pop().getBoundingClientRect();
          return q.top>=c.top-1&&q.bottom<=c.bottom+1}""")

    def no_page_scroll(self):
        assert self.p.evaluate("document.documentElement.scrollWidth-innerWidth") <= 0, (
            "sideways overflow"
        )
        assert self.p.evaluate("document.documentElement.scrollHeight-innerHeight") <= 0, (
            "the page itself scrolls during a chat"
        )


@test
def notice_guest(x):
    p = x.open()
    assert "máy chủ ScholarLens" in x.note() and "Google có thể dùng" in x.note(), (
        "full notice before the first send"
    )
    sent = []
    p.on(
        "request",
        lambda r: (
            sent.append(r.headers.get("x-scholarlens-notice"))
            if r.url.endswith("/api/chat")
            else None
        ),
    )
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
        assert "máy chủ ScholarLens" in x.note(), (
            "a reopened conversation shows the full notice until this page sends"
        )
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
            assert "Đoạn 1 của câu trả lời mẫu" not in p.inner_text(".conversation"), (
                "withheld after revocation"
            )
        finally:
            p.request.get(BASE + "/__local/admit/HUST-002")
    # Delete in two taps.
    x.go()
    x.menu()
    p.locator('[data-a="hist-delete"]:visible').first.wait_for()
    left = p.locator('[data-a="hist-delete"]:visible').count()
    p.locator('[data-a="hist-delete"]:visible').first.click()
    with p.expect_response(
        lambda r: "/api/threads/" in r.url and r.request.method == "DELETE"
    ) as gone:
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
    assert (
        p.input_value("#chat-input") == "Dòng một\nDòng hai"
        and x.box("#chat-input")["height"] > one + 10
    )
    p.fill("#chat-input", "tiếng Việt có dấu " * 50)
    tall = x.box("#chat-input")["height"]
    assert 120 <= tall <= 150, tall
    assert x.box(".conversation")["bottom"] <= x.box(".composer")["top"] + 1, (
        "the composer covers the answer"
    )
    # The conversation and the composer share one axis and one width.
    left = p.evaluate(
        "['.turn','.composer-box'].map(q=>{const r=document.querySelector(q).getBoundingClientRect();return [r.left,r.width]})"
    )
    assert abs(left[0][0] - left[1][0]) <= 1 and abs(left[0][1] - left[1][1]) <= 1, left
    x.no_page_scroll()
    # Enter that ends an IME composition does not send.
    p.fill("#chat-input", "đang gõ")
    p.evaluate(
        "document.querySelector('#chat-input').dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true,cancelable:true,isComposing:true}))"
    )
    p.wait_for_timeout(150)
    assert p.input_value("#chat-input") == "đang gõ" and p.locator(".turn").count() == 1
    p.fill("#chat-input", "")
    assert abs(x.box("#chat-input")["height"] - one) <= 1, "back to one row"


@test
def citations(x):
    p = x.open()
    x.ask("Câu hỏi một?", 0)
    marks = p.locator(".answer .cite").all_inner_texts()
    assert marks[:5] == ["1", "2", "2", "3", "4"], (
        marks
    )  # reading order E3, E1, E1, E2, E4; the doubled marker once
    rows = [re.sub(r"\s+", " ", t).strip() for t in p.locator(".src-item").all_inner_texts()]
    assert len(rows) == 3 and rows[1].startswith("2, 4 ") and "14/05/2026" in rows[1], rows
    assert not re.search(r"\b(H26|HUST|DOC)-|\[E\d", p.inner_text(".conversation")), (
        "an internal code is visible"
    )
    p.locator(".answer .cite").nth(0).click()
    p.wait_for_selector("#dr-title")
    panel = lambda: p.inner_text(".drawer.evidence")
    assert (
        p.inner_text("#dr-title") == "Nguồn 1 trên 4"
        and "mẫu thứ ba" in panel()
        and "NO-SUCH" not in panel()
    )
    p.click('[aria-label="Nguồn sau"]')
    assert p.inner_text("#dr-title") == "Nguồn 2 trên 4" and "mẫu thứ nhất" in panel()
    assert p.get_attribute(".drawer.evidence a.btn", "href") == "https://hust.edu.vn/"
    p.keyboard.press("ArrowRight")
    p.wait_for_timeout(100)
    assert "mẫu thứ hai" in panel() and p.locator(".drawer.evidence a.btn").count() == 0, (
        "no link is invented"
    )
    p.keyboard.press("Escape")
    p.wait_for_timeout(150)
    assert p.locator("#dr-title").count() == 0
    assert p.evaluate("document.activeElement.classList.contains('cite')"), (
        "focus returns to a number in the text"
    )


@test
def removed_routes_and_no_sample_data(x):
    p = x.open()
    for r in ("eligibility", "checklist", "conflict"):
        x.go(f"#/{r}?p=HUST-048")
        p.wait_for_timeout(200)
        assert "NCKU NRSL" in p.inner_text("main h1"), r
        assert p.url.split("#")[1].startswith("/detail"), p.url
        assert not re.search(r"SYNTHETIC|dữ liệu mẫu|SYN-", p.inner_text("body"), re.I), r
        assert "Chọn kỳ tuyển ở trên" not in p.inner_text("main") and "20/11/2026" in p.inner_text(
            ".facts"
        ), "the only cycle is chosen"


@test
def explore_order_and_programme_handoff(x):
    p = x.open(hash="#/explore")
    when = p.locator(".prog .when").all_inner_texts()
    dates = [re.search(r"(\d\d)/(\d\d)/(\d{4})", t) for t in when]
    keys = ["".join(reversed(d.groups())) if d else "" for d in dates]
    assert len(keys) == 30 and keys == sorted(keys, reverse=True), (
        keys
    )  # newest first, undated last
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
    assert (
        "NCKU NRSL" in p.get_attribute("#scope-toggle", "aria-label")
        and p.input_value("#chat-input")
        and not sent
    ), "filled in, not sent"
    p.press("#chat-input", "Enter")
    p.wait_for_selector(".turn .a")
    assert '"programmeId":"HUST-048"' in sent[0], sent


@test
def saved_programmes(x):
    p = x.open(hash="#/explore")
    p.locator(".bookmark").first.click()
    p.locator("main, .toast, [role=dialog], [role=status]").locator("visible=true").filter(
        has_text="Đăng nhập"
    ).first.wait_for()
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
    assert "Không thể trả lời" in p.inner_text(".err") and "[[quota]] Hạn nộp?" in p.inner_text(
        ".turn .q"
    )
    p.click('[data-a="retry"]')
    p.locator(".err").nth(1).wait_for(state="attached")
    x.no_page_scroll()


def focus(p):
    return p.evaluate("(e=>e.id||e.dataset.a||e.className||e.tagName)(document.activeElement)")


@test
def retry_keeps_the_question_and_programme(x):
    p = x.open(hash="#/chat?p=HUST-007")
    sent = []
    p.on(
        "request", lambda r: sent.append(r.post_data_json) if r.url.endswith("/api/chat") else None
    )
    x.ask("[[quota]] Hồ sơ cần nộp?", 0)
    stamp = p.locator(".turn .turn-scope").first.inner_text()
    # The programme changes and a draft is started; the retry uses neither.
    p.evaluate("location.hash='#/chat?p=HUST-048'")
    p.wait_for_timeout(150)
    p.fill("#chat-input", "Bản nháp")
    p.click('[data-a="retry"]')
    p.locator(".err").nth(1).wait_for(state="attached")
    assert [(b["message"], b["programmeId"]) for b in sent] == [
        ("[[quota]] Hồ sơ cần nộp?", "HUST-007")
    ] * 2, sent
    assert p.input_value("#chat-input") == "Bản nháp" and "p=HUST-048" in p.url
    assert p.locator(".turn .turn-scope").first.inner_text() == stamp, (
        "an earlier question keeps its programme"
    )
    assert (
        p.locator('[data-a="retry"]').count() == 1
        and "Đã thử lại" in p.locator(".err").first.inner_text()
    ), "one retry per failure"
    # A change while the answer is on its way does not move the answer either.
    p.fill("#chat-input", "[[slow]] Hạn nộp?")
    p.press("#chat-input", "Enter")
    p.wait_for_selector(".pending-turn")
    p.evaluate("location.hash='#/chat?p=HUST-007'")
    p.locator(".turn .answer").first.wait_for(state="attached")
    assert (
        sent[2]["programmeId"] == "HUST-048"
        and "NCKU NRSL" in p.locator(".turn .turn-scope").nth(2).inner_text()
    )


@test
def refusals_and_failures_read_as_what_they_are(x):
    p = x.open()
    reply = {}
    p.route("**/api/chat", lambda r: r.fulfill(status=reply["status"], json=reply["body"]))
    error = lambda code, status=503: {
        "status": status,
        "body": {"error": {"code": code, "message": "SECRET-DETAIL", "trace_id": None}},
    }
    cases = [
        ("RATE_LIMITED", 429),
        ("BUDGET_EXHAUSTED", 429),
        ("PROVIDER_RATE_LIMITED", 429),
        ("PROVIDER_NOT_CONFIGURED", 503),
        ("PROVIDER_TIMEOUT", 504),
        ("BUSY", 429),
        ("UNKNOWN_CODE", 500),
    ]
    seen = set()
    for i, (code, status) in enumerate(cases):
        reply.update(error(code, status))
        x.ask(f"Câu {code}?", i)
        t = p.locator(".turn .a").nth(i).inner_text()
        assert (
            "Không thể trả lời lúc này" in t
            and "không phải thiếu bằng chứng" in t
            and "SECRET-DETAIL" not in t
            and code not in t
        ), t
        seen.add(t)
    assert len(seen) >= 4, "the reader is told different things for different causes"
    # Not an answer: an unlabelled or empty body is a system error, never shown as text.
    reply.update(
        {
            "status": 200,
            "body": {"action": "ANSWER", "answer": "KHÔNG ĐƯỢC HIỂN THỊ", "citations": []},
        }
    )
    x.ask("Câu hỏng?", len(cases))
    assert "Không thể trả lời lúc này" in p.locator(
        ".turn .a"
    ).last.inner_text() and "KHÔNG ĐƯỢC HIỂN THỊ" not in p.inner_text("body")
    # An expired session offers sign-in and does not promise to keep the page.
    reply.update(error("UNAUTHENTICATED", 401))
    x.ask("Hết phiên?", len(cases) + 1)
    last = p.locator(".turn").last
    assert (
        last.locator('[data-a="signin"]').count() == 1 and "vẫn được giữ" not in last.inner_text()
    )


def like_the_sample(p, change):
    """Lets the real answer through with `change` applied to it."""

    def handle(route):
        got = route.fetch()
        body = got.json()
        if got.ok:
            change(body["rag"])
        route.fulfill(response=got, json=body)

    p.route("**/api/chat", handle)


@test
def abstention_is_not_an_error(x):
    p = x.open()
    like_the_sample(
        p,
        lambda b: b.update(action="ABSTAIN", answer=None, reason_code="NO_EVIDENCE", citations=[]),
    )
    x.ask("Harvard?", 0)
    t = p.inner_text(".turn .a")
    assert "Chưa đủ bằng chứng" in t and "Không thể trả lời" not in t and "NO_EVIDENCE" not in t, t
    assert p.locator('[data-a="retry"], .sources').count() == 0


@test
def two_sources_of_one_announcement(x):
    p = x.open()
    names = {"E1": "HUC-001", "E4": "HUC-001", "E2": "H26-A-7EDE69D82B84"}

    def rename(b):
        for c in b["citations"]:
            if c["label"] in names:
                c["source_label"] = c["anchor"]["source_variant_id"] = names[c["label"]]

    like_the_sample(p, rename)
    x.ask("Trao đổi hè Tokyo?", 0)
    rows = [re.sub(r"\s+", " ", t).strip() for t in p.locator(".src-item").all_inner_texts()]
    name = "Học bổng trao đổi hè 2027 tại Viện Khoa học Tokyo (Nhật Bản)"
    assert (
        len(rows) == 3 and rows[1].startswith("2, 4 " + name) and rows[2].startswith("3 " + name)
    ), rows
    assert "Cùng thông báo với nguồn 2" in rows[2] and "Cùng thông báo" not in rows[1], rows
    p.locator(".src-item").nth(2).click()
    p.wait_for_selector("#dr-title")
    assert p.inner_text("#dr-title") == "Nguồn 3 trên 4" and "mẫu thứ hai" in p.inner_text(
        ".drawer.evidence"
    ), "each number keeps its own passage"


@test
def unknown_links_open_the_chat_page(x):
    p = x.open()
    for h in (
        "#/constructor",
        "#/__proto__",
        "#/nope",
        "#/chat?p=constructor",
        "#/detail?p=toString",
        "#/sources",
        "#/approval",
        "#/builds",
        "#/source?s=HUST-007",
        "#/chat?p=%E0%A4%A",
    ):
        x.go(h)
        want = "Khám phá chương trình" if h.startswith("#/detail") else "Bạn muốn tìm cơ hội nào?"
        assert p.inner_text("main h1") == want, h
        assert (
            "Không gian quản trị" not in p.inner_text("body")
            and p.locator(".admin-ui").count() == 0
        ), h


@test
def focus_follows_the_reader(x):
    p = x.open()
    if not x.wide:
        p.click(".menu-btn")
        assert focus(p) == "nav-close"
        p.keyboard.press("Escape")
        assert focus(p) == "nav-open", focus(p)
        p.click(".menu-btn")
    p.locator('.side:visible [data-a="help"]').click()
    assert focus(p) == "hp-close", focus(p)
    for _ in range(12):
        p.keyboard.press("Shift+Tab")
        assert p.evaluate("!!document.activeElement.closest('[role=dialog]')"), (
            "Tab stays in the open dialog"
        )
    p.keyboard.press("Escape")
    p.wait_for_timeout(100)
    assert p.locator("#hp-title").count() == 0 and focus(p) == "help", focus(p)
    p.locator('[data-a="nav"][data-arg="explore"]:visible').last.click()
    p.wait_for_selector("#ex-q")
    assert p.evaluate("document.activeElement.innerText") == "Khám phá chương trình"
    # The programme page and back: the same row, at the same place.
    row = p.locator(".open-programme").nth(20)
    row.scroll_into_view_if_needed()
    name, y = row.inner_text(), p.evaluate("scrollY")
    row.click()
    p.wait_for_selector(".facts")
    assert p.evaluate("document.activeElement.innerText") == name and p.evaluate("scrollY") == 0
    p.click('[data-a="detail-back"]')
    p.wait_for_selector("#ex-q")
    assert (
        p.evaluate("document.activeElement.innerText") == name
        and abs(p.evaluate("scrollY") - y) <= 2
    )


@test
def explore_filters_and_empty_result(x):
    p = x.open(hash="#/explore")
    p.fill("#ex-q", "zzzz")
    assert "Không tìm thấy" in p.inner_text(".empty h2") and p.locator(".prog").count() == 0
    p.click('.empty [data-a="ex-clear"]')
    assert p.locator(".prog").count() == 30 and focus(p) == "ex-q" and p.input_value("#ex-q") == ""
    for chip in p.locator(".tabs .chip").all():
        chip.click()
        assert p.locator(".prog").count() == int(chip.inner_text().split()[-1]), chip.inner_text()
    p.click('[data-a="ex-clear"]')
    if not x.wide:
        p.click('[data-a="ex-filters"]')
    p.select_option("#ex-country", "Nhật Bản")
    stamps = p.locator(".prog div>.stamp").all_inner_texts()
    assert stamps and all("Nhật Bản" in s for s in stamps)


@test
def cycle_goes_to_chat_and_is_dropped_with_its_programme(x):
    p = x.open(hash="#/detail?p=HUST-009")
    assert "Chọn kỳ tuyển ở trên" in p.inner_text("main"), "no cycle is guessed among several"
    p.locator('main [data-a="ask"].primary').click()
    p.wait_for_selector("#chat-input")
    assert "c=" not in p.url
    x.go("#/detail?p=HUST-009")
    p.locator('[data-a="pick-cycle"]').nth(1).click()
    cycle = re.search(r"c=([\w-]+)", p.url)[1]
    p.locator('main [data-a="ask"].primary').click()
    p.wait_for_selector("#chat-input")
    assert f"c={cycle}" in p.url and p.locator(".prompts button").count() == 3
    p.click("#scope-toggle")
    p.select_option("#scope-p", "HUST-003")
    p.wait_for_timeout(100)
    assert "p=HUST-003" in p.url and "c=" not in p.url, p.url


@test
def reading_guide_columns_line_up(x):
    p = x.open(
        hash="#/detail?p=HUST-048"
    )  # two topics have a second place, whose topic name is hidden
    lefts = p.evaluate(
        "['.ln .where','.ln .open'].map(q=>[...new Set([...document.querySelectorAll('.ln:not(.docs) '+q.slice(4))].map(e=>Math.round(q.endsWith('open')?e.getBoundingClientRect().right:e.getBoundingClientRect().left)))])"
    )
    assert [len(v) for v in lefts] == [1, 1], lefts
    assert not any(t[:1].islower() for t in p.locator(".ln .where").all_inner_texts())
    x.go()
    p.click("#scope-toggle")
    cut = p.evaluate(
        "[...document.querySelectorAll('.scope-panel select')].filter(e=>e.scrollWidth>e.clientWidth+1||e.clientWidth<200).length"
    )
    assert cut == 0, "a picker is too narrow for its text"


@test
def account_history_continues_and_destructive_steps_ask_first(x):
    ctx = x.browser.new_context(
        viewport={"width": x.w, "height": x.h},
        locale="vi-VN",
        has_touch=not x.wide,
        extra_http_headers={"x-client": str(x.client), "x-survey": f"account{x.client + 20}"},
    )
    x.contexts.append(ctx)
    p = x.open(ctx=ctx)
    sent = []
    p.on(
        "request", lambda r: sent.append(r.post_data_json) if r.url.endswith("/api/chat") else None
    )
    x.ask("Câu đầu của tài khoản?", 0)
    assert "history" not in sent[0] and sent[0]["threadId"] is None, sent
    x.go()
    x.menu()
    p.locator('[data-a="hist-thread"]:visible').first.click()
    p.wait_for_selector(".turn .a")
    x.ask("Câu tiếp theo?", 1)
    assert re.fullmatch(r"[0-9a-f-]{36}", sent[1]["threadId"] or ""), sent
    x.menu()
    p.locator('[data-a="acct-toggle"]:visible').click()
    assert p.locator('[data-a="signout"]:visible').count() == 1
    p.locator('[data-a="acct-delete"]:visible').click()
    assert (
        focus(p) == "acct-delete-no"
        and "Không thể hoàn tác" in p.locator(".acct-menu:visible").inner_text()
    )
    p.keyboard.press("Enter")
    assert focus(p) == "acct-delete" and p.locator('[data-a="acct-delete-yes"]').count() == 0
    p.locator('[data-a="hist-clear"]:visible').click()
    assert "Không thể hoàn tác" in p.locator(".side:visible .confirm").inner_text()
    p.locator('[data-a="hist-clear-no"]:visible').click()
    assert p.locator('[data-a="hist-thread"]:visible').count() == 1, "cancel keeps the history"
    p.locator('[data-a="hist-clear"]:visible').click()
    with p.expect_response(
        lambda r: r.url.endswith("/api/threads") and r.request.method == "DELETE"
    ) as gone:
        p.locator('[data-a="hist-clear-yes"]:visible').click()
    assert gone.value.ok
    p.wait_for_timeout(200)
    x.go()
    x.menu()
    p.locator(".hist:visible", has_text="Chưa có cuộc trò chuyện nào").wait_for()


@test
def every_page_fits_and_the_read_only_admin_opens(x):
    p = x.open()

    def fits(at):
        assert p.evaluate("document.documentElement.scrollWidth-innerWidth") <= 0, (
            "sideways overflow at " + at
        )

    for h in ("", "#/explore", "#/saved", "#/detail?p=HUST-009", "#/detail?p=HUST-044"):
        x.go(h)
        fits(h or "chat")
    for path in ("/privacy", "/terms"):
        p.goto(BASE + path)
        fits(path)
    ctx = x.browser.new_context(
        viewport={"width": x.w, "height": x.h},
        locale="vi-VN",
        extra_http_headers={"x-client": str(x.client), "x-survey": "admin"},
    )
    x.contexts.append(ctx)
    p = x.open(ctx=ctx)
    for h, title in (
        ("sources", "nguồn"),
        ("source?s=DOC-005", "nguồn"),
        ("approval?s=DOC-005", "Phê duyệt theo phạm vi"),
        ("builds", "Bản dựng chỉ mục"),
    ):
        x.go("#/" + h)
        assert title.lower() in p.inner_text("main h1").lower(), h
        fits(h)
    x.go("#/approval?s=DOC-005")
    p.fill("#ap-reason", "Lý do minh họa đủ dài")
    p.click('[data-form="approval"] button[type=submit]')
    assert focus(p) == "ap-commit"
    p.click('[data-a="ap-cancel"]')
    assert "Chưa ghi nhận quyết định" in p.inner_text("aside [role=status]")


@test
def a_page_that_cannot_start_says_so(x):
    p = x.open()
    p.goto("about:blank")
    p.route(re.compile(r"/_next/static/.*\.js"), lambda r: r.abort())
    p.goto(BASE + "/")
    assert not p.locator("#boot-note").is_visible(), "the load notice flashes on a normal load"
    p.locator("#boot-note").wait_for(state="visible", timeout=12000)
    assert "tải lại trang" in p.inner_text("#boot-note")


@test
def a_restricted_or_broken_source_offers_no_link(x):
    ctx = x.browser.new_context(
        viewport={"width": x.w, "height": x.h},
        locale="vi-VN",
        extra_http_headers={"x-client": str(x.client), "x-survey": "admin"},
    )
    x.contexts.append(ctx)
    p = x.open(ctx=ctx, hash="#/source?s=DOC-005")
    p.locator('main [data-a="cite"]').first.click()
    body = p.locator("[role=dialog]")
    for state, text in (
        ("restricted", "Nguồn bị hạn chế truy cập"),
        ("broken", "Không thể mở trích dẫn"),
    ):
        p.select_option("#dr-access", state)
        assert text in body.inner_text(), state
        assert body.locator("a.btn").count() == 0, state
    p.select_option("#dr-access", "available")
    assert "Không thể mở trích dẫn" not in body.inner_text()


@test
def what_this_site_is_and_everything_published_is_listed(x):
    p = x.open(hash="#/explore")
    published = json.loads(
        (Path(__file__).parent.parent / "publication/PUBLICATION_MANIFEST.json").read_text("utf-8")
    )["programmes"]
    assert p.locator(".prog").count() == len(published), (
        "a published programme is missing from the list"
    )
    p.locator(".bookmark").first.click()
    p.locator("#save-invite").wait_for()
    p.click('[data-a="invite-close"]')
    assert p.locator("#save-invite").count() == 0 and p.locator(".prog").count() == len(
        published
    ), "sign-in stays optional"
    x.menu()
    p.locator('[data-a="help"]').locator("visible=true").first.click()
    text = p.inner_text(".drawer")
    assert "Đồ án nghiên cứu độc lập" in text and "Không phải kênh thông tin chính thức" in text
    if not x.wide:  # Help lies over the menu: the menu is out of reach until Help is closed
        assert p.evaluate("!!document.querySelector('.sheet').closest('[inert]')"), (
            "the menu under Help can still be reached"
        )
    p.keyboard.press("Escape")
    p.wait_for_timeout(150)
    assert p.locator(".drawer").count() == 0 and p.locator(".sheet").count() == (0 if x.wide else 1)


def run(spec):
    (name, w, h, client), part = spec
    out = []
    with sync_playwright() as pw:
        browser = getattr(pw, name).launch()
        version = browser.version
        for fn in TESTS[part::2]:
            x = Page(browser, w, h, client + 10 * part)  # its own guest and accounts
            try:
                fn(x)
                assert not x.errors, x.errors
                out.append((fn.__name__, None))
            except Exception as e:  # one failure must not hide the others
                line = (
                    traceback.extract_tb(e.__traceback__)[1].lineno
                    if len(traceback.extract_tb(e.__traceback__)) > 1
                    else 0
                )
                out.append((fn.__name__, f"line {line}: {str(e)[:400]}"))
            for c in x.contexts:
                try:
                    c.close()
                except Exception as e:  # an error raised inside a route handler surfaces here
                    out.append((fn.__name__, f"close: {str(e)[:200]}"))
        browser.close()
    return f"{name} {version} {w}x{h}", out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    failed = total = 0
    with ThreadPoolExecutor(5) as pool:
        for label, out in pool.map(run, [(spec, part) for spec in RUNS for part in (0, 1)]):
            bad = [(n, e) for n, e in out if e]
            total, failed = total + len(out), failed + len(bad)
            print(f"{label}: {len(out) - len(bad)}/{len(out)}")
            for n, e in bad:
                print("   FAIL", n, e)
    print(f"browser tests {total}, failed {failed}")
    sys.exit(1 if failed else 0)
