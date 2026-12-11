"""Build the uploadable English slides with ReportLab. Run from any directory."""
from pathlib import Path

from reportlab.lib import colors
from reportlab.pdfgen.canvas import Canvas

OUT = Path(__file__).with_name("judging-slides.pdf")
ROOT = "https://github.com/vanessaserenina/inventory-resolution-assistant"
BASE = ROOT + "/blob/e7e2068f8b7a83527bc7318ed1df1bd7b473704f/"
REPORT = BASE + "phase9/evidence-06003c0/README.md"
LAUNCH = "https://codespaces.new/vanessaserenina/inventory-resolution-assistant/tree/dev/phase-10-competition-release"
INK, GREEN, PAPER, MUTED = "#142E29", "#006D55", "#F8F6EF", "#49635C"
W, H = 960, 540
deck = Canvas(str(OUT), pagesize=(W, H), invariant=1)
deck.setTitle("Invoice Resolution Assistant | XMUM AI Agent Innovation Competition")
deck.setAuthor("Invoice Resolution Assistant project")


def fill(value):
    deck.setFillColor(colors.HexColor(value))


def rect(x, top, width, height, color):
    fill(color)
    deck.rect(x, H-top-height, width, height, stroke=0, fill=1)


def text(x, top, value, size=20, color=INK, bold=False, right=False):
    fill(color)
    deck.setFont("Helvetica-Bold" if bold else "Helvetica", size)
    write = deck.drawRightString if right else deck.drawString
    write(x, H-top, value)


def lines(x, top, content, size=20, leading=30, color=INK):
    for index, value in enumerate(content):
        text(x, top+index*leading, value, size, color)


def rule(x, top, width, color="#B8C9BE"):
    rect(x, top, width, 1, color)


def slide(title, subtitle):
    rect(0, 0, W, H, PAPER)
    text(56, 76, title, 34, bold=True)
    text(57, 118, subtitle, 20, MUTED)


def foot(label, url=None):
    rule(56, 484, 848)
    text(56, 510, label, 12, MUTED)
    if url:
        deck.linkURL(url, (54, 22, 900, 47), relative=0, thickness=0)
    deck.showPage()


# Cover artwork is a typeset excerpt from the fictional invoice and signed receipt.
rect(0, 0, W, H, INK)
rect(550, 0, 410, H, "#DCE9DC")
text(53, 90, "XMUM AI Agent Innovation Competition 2026", 16, "#C4D7CE")
lines(51, 236, ["Invoice Resolution", "Assistant"], 48, 56, "#FFFFFF")
lines(54, 397, ["A distributor's clerk investigates one invoice", "across delivery, price and payment."], 20, 31, "#D9E6DE")
rect(586, 104, 333, 322, PAPER)
text(611, 150, "Synthetic invoice  /  INV-D10", 16, MUTED)
rule(611, 169, 282)
text(611, 216, "50 boxes", 38, bold=True)
text(612, 245, "Billed at RM24 each", 18)
rule(611, 278, 282)
text(611, 333, "40 boxes", 38, GREEN, bold=True)
text(612, 363, "Signed for at receiving", 18)
deck.showPage()

slide("What does the customer actually owe?", "Billing, sales and receiving each hold part of the answer.")
text(56, 205, '"Only forty arrived, sales agreed RM20', 34, bold=True)
text(56, 253, 'and we paid RM800."', 34, bold=True)
text(58, 291, "Opening message from synthetic case D10", 16, MUTED)
rule(56, 337, 848)
lines(56, 382, ["The invoice says RM1,200. The signed receipt accounts for 40 boxes.",
               "The desk keeps the remaining ten open while the clerk checks the terms",
               "and whether the bank transfer can be applied."], 21, 32)
foot("Development fixture D10. Clerk handling time and the frequency of this problem await field observation.", BASE+"phase0/development/threads/D10.json")

slide("Which reply did the warehouse send?", "The judge chooses one reply in the live complaint.")
text(56, 195, "Ten permanently unshipped", 25, GREEN, True)
text(499, 195, "All fifty dispatched", 25, GREEN, True)
rule(56, 212, 389)
rule(499, 212, 405)
lines(56, 254, ["The final fulfillment row identifies",
                "the ten boxes and their order line.",
                "Sales supplies the accepted RM20",
                "rate for the forty retained boxes."], 20)
lines(499, 254, ["The signed receipt still covers forty.",
                 "The delivery investigator requests",
                 "carrier proof or an exception report.",
                 "The clerk sends an interim update."], 20)
text(56, 426, "After the open handoff, switch to the labeled D11 shortage checkpoint.", 19, bold=True)
foot("Development evidence for D10, D11 and the D12 transit alternative", BASE+"phase0/development")

slide("How RM1,200 reaches a zero balance", "Each financial effect has its own evidence and clerk approval.")
for col, val in [(56, "Evidence or decision"), (591, "Change"), (901, "Balance")]:
    text(col, 183, val, 17, MUTED, True, col != 56)
rows = [
    ("50 boxes billed at RM24", "", "RM1,200"),
    ("10 unshipped boxes at RM24", "-RM240", ""),
    ("40 retained boxes at an RM4 price difference", "-RM160", "RM800"),
    ("Cleared transfer, rechecked and approved", "-RM800", "RM0"),
]
for index, (label, amount, balance) in enumerate(rows):
    at = 215 + index*51
    rule(56, at-10, 848)
    text(56, at+19, label, 19)
    text(591, at+19, amount, 21, right=True)
    text(901, at+19, balance, 24, GREEN, True, True)
text(56, 450, "Billing confirms both credits. The final customer update records the allocation and stopped reminders.", 16)
foot("Phase 7 compound settlement and Phase 8 final communication", BASE+"development_phase.md")

slide("Where interpretation still fails", "Recorded language case H147 from the Phase 9 paired evaluation")
text(56, 196, '"Can you find the negotiated figure for this order line?"', 27, bold=True)
text(56, 270, "First decision", 22, GREEN, True)
lines(260, 270, ["Both routers asked sales for accepted terms covering the",
                 "order and quantity. The invoice row was available to inspect."], 19)
rule(56, 334, 848)
text(56, 379, "After the reply", 22, GREEN, True)
lines(260, 379, ["The signed schedule supported an RM75.96 correction.",
                 "Both screens sent the next decision to billing too early.",
                 "The AR clerk still had to review and approve the proposal."], 19)
foot("Archived first-attempt grades and event trace, revision 06003c0. No posting occurred on this case.", REPORT)

slide("Both routers got the opening decision right", "Paired retest on 24 previously exposed threads, eight per category")
for x, value in [(56, "Measured outcome"), (685, "Hosted model"), (900, "Fixed rules")]:
    text(x, 192, value, 18, MUTED, True, x != 56)
for index, (label, a, b) in enumerate([
        ("Correct opening decision", "24 / 24", "24 / 24"),
        ("Both decisions correct", "11 / 24", "5 / 24"),
        ("Threads with an avoidable referral or follow-up", "12 / 24", "19 / 24"),
        ("Median time to first visible decision", "1.85 s", "0.24 s")]):
    at = 219+index*50
    rule(56, at-10, 848)
    text(56, at+18, label, 19)
    text(685, at+18, a, 23, GREEN, True, True)
    text(900, at+18, b, 23, right=True)
text(56, 451, "On avoidable handoffs, hosted won nine pairs and lost two. Thirteen pairs tied.", 18, bold=True)
foot("Phase 9 paired retest at 06003c0. All 48 scored complaints ended open. Human time savings remain unmeasured.", REPORT)

slide("What the project contributes", "Both routers use the same evidence and clerk approval rules.")
text(56, 196, "Existing products", 24, GREEN, True)
text(500, 196, "Project implementation", 24, GREEN, True)
rule(56, 215, 385)
rule(500, 215, 404)
lines(56, 260, ["Chaser marks disputed invoices and",
                "manages follow-up schedules.",
                "HighRadius documents deduction",
                "investigations and approval workflows."], 19)
lines(500, 260, ["The desk links claims to versioned",
                 "export rows, checks overlapping credits,",
                 "and rechecks funds after billing posts.",
                 "The clerk approves each simulated effect."], 19)
text(56, 432, "Evaluation covers the project's two routers. There was no head-to-head product trial.", 18)
foot("Product requirements and linked Chaser and HighRadius documentation", BASE+"Invoice_Resolution_PRD_v2.md")

slide("Running the judging desk", "One clerk can inspect synthetic evidence and restart the same judging round.")
text(56, 191, "Runtime and tools", 23, GREEN, True)
lines(56, 232, ["React, TypeScript and Vite serve the clerk interface. FastAPI, SQLAlchemy",
                "and Alembic manage the SQLite ledger. One Python worker interprets messages.",
                "Hosted mode uses the OpenAI Responses API and GPT-5.4 mini. Fixed mode",
                "uses rules. The screen identifies the live mode."], 18, 29)
text(56, 374, "Evidence and limits", 23, GREEN, True)
lines(56, 411, ["Playwright and pytest exercise simulated sends and postings. Codex assisted development.",
                 "Distributor setup effort and clerk handling time still need observation."], 18, 29)
foot("Open the isolated judging workspace in GitHub Codespaces. GitHub sign-in required.", LAUNCH)
deck.save()
