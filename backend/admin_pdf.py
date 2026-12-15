"""Draws the admin report (admin_report.build_report) as a PDF."""

from pathlib import Path

import pymupdf

LOGO = Path(__file__).resolve().parent / "assets" / "logo.svg"  # the mark in the app's header
LOGO_SIZE = 40
PAGE = pymupdf.paper_rect("a4")
LEFT, RIGHT, TOP, BOTTOM = 40, PAGE.width - 40, 44, PAGE.height - 50
PADDING = 4
LINE = 1.35  # line height, as a multiple of the font size
TABLE_SIZE = 8

INK = (0.13, 0.11, 0.23)
MUTED = (0.42, 0.39, 0.52)
ACCENT = (0.30, 0.11, 0.58)
HEADER_FILL = (0.93, 0.91, 1.0)
RULE = (0.85, 0.83, 0.92)


class _Canvas:
    """Writes down the page and starts a new one when the next piece doesn't fit."""

    def __init__(self):
        self.pdf = pymupdf.open()
        self.writers = {}  # colour -> this page's text; written once per page, as it's slow per cell
        self.regular, self.bold = pymupdf.Font("helv"), pymupdf.Font("hebo")
        self.advances = {}  # measuring is most of the work in a long log, so each character is measured once
        self.new_page()

    def flush(self):
        for writer in self.writers.values():
            writer.write_text(self.page)
        self.writers = {}

    def new_page(self):
        self.flush()
        self.page = self.pdf.new_page(width=PAGE.width, height=PAGE.height)
        self.y = TOP

    def need(self, height):
        if self.y + height > BOTTOM:
            self.new_page()

    def measure(self, text, font, size) -> float:
        total = 0
        for char in text:
            key = (font.name, char)
            if key not in self.advances:
                self.advances[key] = font.text_length(char, 1)
            total += self.advances[key]
        return total * size

    def wrap(self, text, font, size, width) -> list:
        lines, line = [], ""
        for word in str(text).split():
            candidate = f"{line} {word}" if line else word
            if self.measure(candidate, font, size) <= width:
                line = candidate
                continue
            if line:
                lines.append(line)
            while self.measure(word, font, size) > width:  # longer than a whole line, e.g. an email
                cut = len(word) - 1
                while cut > 1 and self.measure(word[:cut], font, size) > width:
                    cut -= 1
                if cut < 1:
                    break
                lines.append(word[:cut])
                word = word[cut:]
            line = word
        return lines + [line] if line or not lines else lines

    def write(self, x, y, lines, font, size, color):
        if any(lines) and color not in self.writers:
            self.writers[color] = pymupdf.TextWriter(self.page.rect, color=color)
        for number, line in enumerate(lines):
            if line:
                self.writers[color].append((x, y + size + number * size * LINE), line, font=font, fontsize=size)

    def text(self, text, size=9, bold=False, color=INK, before=0, after=3, keep=0):
        """`keep`: space that must remain under this text, so a heading isn't left alone."""
        font = self.bold if bold else self.regular
        lines = self.wrap(text, font, size, RIGHT - LEFT)
        height = len(lines) * size * LINE
        self.need(before + height + keep)
        self.y += before
        self.write(LEFT, self.y, lines, font, size, color)
        self.y += height + after

    def title(self, title, subtitle):
        """The logo, with the report's name and dates beside it."""
        with pymupdf.open(LOGO) as image, pymupdf.open("pdf", image.convert_to_pdf()) as logo:
            self.page.show_pdf_page(pymupdf.Rect(LEFT, self.y, LEFT + LOGO_SIZE, self.y + LOGO_SIZE), logo)
        x = LEFT + LOGO_SIZE + 12
        self.write(x, self.y - 2, [title], self.bold, 21, ACCENT)
        self.write(x, self.y + 27, [subtitle], self.regular, 9, MUTED)
        self.y += LOGO_SIZE + 6

    def table(self, headers, widths, rows, empty="Nothing here yet."):
        if not rows:
            self.text(empty, color=MUTED, after=6)
            return
        scale = (RIGHT - LEFT) / sum(widths)
        widths = [width * scale for width in widths]

        def lay_out(cells, font):
            wrapped = [
                self.wrap("-" if cell in (None, "") else cell, font, TABLE_SIZE, width - 2 * PADDING)
                for cell, width in zip(cells, widths)
            ]
            return wrapped, max(map(len, wrapped)) * TABLE_SIZE * LINE + 2 * PADDING

        def draw(wrapped, height, font):
            x = LEFT
            for lines, width in zip(wrapped, widths):
                self.write(x + PADDING, self.y + PADDING - 1, lines, font, TABLE_SIZE, INK)
                x += width
            self.y += height
            self.page.draw_line((LEFT, self.y), (RIGHT, self.y), color=RULE, width=0.5)

        header, header_height = lay_out(headers, self.bold)

        def draw_header():
            self.page.draw_rect((LEFT, self.y, RIGHT, self.y + header_height), color=None, fill=HEADER_FILL)
            draw(header, header_height, self.bold)

        for number, row in enumerate(rows):
            wrapped, height = lay_out(row, self.regular)
            if number == 0:
                self.need(header_height + height)
                draw_header()
            elif self.y + height > BOTTOM:
                self.new_page()
                draw_header()
            draw(wrapped, height, self.regular)
        self.y += 8

    def finish(self, footer) -> bytes:
        self.flush()
        for number, self.page in enumerate(self.pdf, start=1):
            self.write(LEFT, PAGE.height - 34, [f"{footer} · Page {number} of {len(self.pdf)}"], self.regular, 8, MUTED)
            self.flush()
        self.pdf.set_metadata({"title": "Ahaia learning report"})
        return self.pdf.tobytes(garbage=3, deflate=True)


def _percent(part, whole) -> str:
    return f"{round(100 * part / whole)}%" if whole else "-"


def _mastery(value) -> str:
    return "-" if value is None else f"{round(100 * value)}%"


def _shorten(text: str, length: int = 160) -> str:
    return text if len(text) <= length else text[: length - 1].rstrip() + "…"


def _period_text(report: dict) -> str:
    if report["from"] and report["to"]:
        return f"{report['from']} to {report['to']}"
    if report["from"]:
        return f"from {report['from']}"
    return f"up to {report['to']}" if report["to"] else "all time"


def _draw_learner(canvas: _Canvas, learner: dict) -> None:
    details = [
        learner["email"],
        *(["admin"] if learner["is_admin"] else []),
        f"joined {learner['joined_at']}",
        f"last active {learner['last_active_at']}",
        f"{learner['answers']} answers, {_percent(learner['correct_answers'], learner['answers'])} correct",
    ]
    canvas.text(learner["name"], size=11, bold=True, before=8, after=0, keep=70)
    canvas.text(" · ".join(details), size=8, color=MUTED, after=4)
    canvas.table(
        ["Topic", "State", "Level", "Mastery", "Correct", "Started", "Target date"],
        [30, 12, 12, 10, 11, 17, 13],
        [
            (
                topic["name"],
                (topic["state"] or "not added").capitalize(),
                topic["status"].replace("_", " ").capitalize(),
                _mastery(topic["mastery"]),
                f"{topic['correct_answers']} of {topic['answers']}",
                topic["started_at"],
                topic["target_date"],
            )
            for topic in learner["topics"]
        ],
        "No topics yet.",
    )
    canvas.table(
        ["Material", "Type", "Topic", "Understood", "Confused", "Added", "Last studied"],
        [30, 8, 16, 13, 11, 17, 17],
        [
            (
                _shorten(item["title"]),
                item["type"].upper(),
                item["topic"],
                f"{item['understood']} of {item['cards']}",
                item["confused"],
                item["added_at"],
                item["last_studied_at"],
            )
            for item in learner["materials"]
        ],
        "No materials yet.",
    )


def render_pdf(report: dict) -> bytes:
    canvas = _Canvas()
    period = report["period"]

    def heading(text):
        canvas.text(text, size=14, bold=True, color=ACCENT, before=12, after=2, keep=60)

    def note(text):
        canvas.text(text, size=8, color=MUTED, after=4)

    canvas.title(
        "Ahaia learning report",
        f"Generated {report['generated_at']} · Activity period: {_period_text(report)}",
    )

    heading("Summary of the period")
    canvas.table(
        ["Active users", "New accounts", "Sign-ins", "Materials added", "Questions answered", "Answered correctly"],
        [15, 15, 12, 17, 20, 20],
        [
            (
                period["active_users"],
                period["new_accounts"],
                period["sign_ins"],
                period["materials_added"],
                period["answers"],
                _percent(period["correct_answers"], period["answers"]),
            )
        ],
    )

    heading("Topics being learned")
    note("As of now, across all learners.")
    canvas.table(
        ["Topic", "Learners", "Materials", "Answers", "Correct", "Average mastery"],
        [40, 11, 12, 11, 11, 18],
        [
            (
                topic["name"],
                topic["learners"],
                topic["materials"],
                topic["answers"],
                _percent(topic["correct_answers"], topic["answers"]),
                _mastery(topic["average_mastery"]),
            )
            for topic in report["topics"]
        ],
        "Nobody has started a topic yet.",
    )

    heading(f"Learners ({len(report['learners'])})")
    note("As of now.")
    for learner in report["learners"]:
        _draw_learner(canvas, learner)

    heading("Activity log")
    shown, total = len(report["activity"]), report["activity_total"]
    if shown < total:
        note(f"Newest {shown} of {total} entries. Choose a shorter period to see the rest.")
    else:
        note(f"Entries: {total}, newest first.")
    canvas.table(
        ["Date and time", "User", "Action", "Detail"],
        [17, 22, 22, 45],
        [(entry["at"], entry["user"], entry["action"], _shorten(entry["detail"])) for entry in report["activity"]],
        "No activity in this period.",
    )
    return canvas.finish(f"Ahaia learning report · {report['generated_at']}")
