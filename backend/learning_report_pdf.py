"""The weekly learning report as a downloadable A4 PDF.

Built from the same dict `learning_report.build_report` returns, so the PDF and the
page never disagree. PyMuPDF (already used to read uploads) lays out simple HTML,
so no extra dependency is needed. Everything learner-written (titles, question text,
topic names) is escaped before it goes into the HTML.
"""

import io
from datetime import date
from html import escape

import pymupdf

PAGE_MARGIN = 40

CSS = """
* { font-family: sans-serif; }
body { font-size: 10pt; color: #1f2937; }
h1 { font-size: 20pt; margin: 0 0 2pt 0; color: #111827; }
h2 { font-size: 13pt; margin: 16pt 0 6pt 0; color: #111827; }
h3 { font-size: 10.5pt; margin: 10pt 0 4pt 0; color: #111827; }
p { margin: 0 0 4pt 0; }
.muted { color: #6b7280; }
.small { font-size: 8.5pt; }
.next { background-color: #eff6ff; padding: 6pt; margin-top: 10pt; }
table { width: 100%; border-collapse: collapse; margin-top: 2pt; }
th { text-align: left; color: #6b7280; font-weight: bold; font-size: 9pt; border-bottom: 1px solid #d1d5db; padding: 3pt 4pt; }
td { padding: 3pt 4pt; border-bottom: 1px solid #e5e7eb; }
.num { text-align: right; }
.good { color: #15803d; }
.bad { color: #b91c1c; }
ul { margin: 0; padding-left: 14pt; }
li { margin-bottom: 2pt; }
"""

STATUS_LABELS = {
    "learning": "Learning",
    "improving": "Improving",
    "mastered": "Mastered",
    "not_started": "Not started",
}


def _day(iso: str, fmt: str = "%a %d %b") -> str:
    return date.fromisoformat(iso[:10]).strftime(fmt)


def _percent(score: dict):
    return round(score["correct"] / score["answered"] * 100) if score["answered"] else None


def _change(now, before, unit="%") -> str:
    if now is None or before is None:
        return '<span class="muted">no comparison</span>'
    diff = now - before
    if diff == 0:
        return "same as last week"
    css = "good" if diff > 0 else "bad"
    sign = "+" if diff > 0 else "-"
    return f'<span class="{css}">{sign}{abs(diff)}{unit} vs last week</span>'


def _score_cell(score: dict, before: dict) -> str:
    now = _percent(score)
    if now is None:
        return '<span class="muted">none this week</span>'
    return f"{now}% ({score['correct']} of {score['answered']}) &middot; {_change(now, _percent(before))}"


def _summary(report: dict) -> str:
    activity = report["activity"]
    this_week = report["accuracy"]["this_week"]
    previous = report["accuracy"]["previous_week"]
    return f"""
    <h2>Summary</h2>
    <table>
      <tr><td>Active days</td><td>{activity['active_days']} of {report['period']['days']}</td></tr>
      <tr><td>Current streak</td><td>{activity['current_streak']} day(s) &middot; best {activity['longest_streak']}</td></tr>
      <tr><td>Quiz accuracy</td><td>{_score_cell(this_week['quiz'], previous['quiz'])}</td></tr>
      <tr><td>Quick-check accuracy</td><td>{_score_cell(this_week['quick_checks'], previous['quick_checks'])}</td></tr>
    </table>
    """


def _suggestion(report: dict) -> str:
    topic = next(
        (t for t in report["topics"] if t["state"] == "active" and t["status"] != "mastered"), None
    )
    if not topic:
        return ""
    if topic["mastery"] is None:
        why = "which you haven't started yet"
    else:
        why = f"your weakest active topic at {round(topic['mastery'] * 100)}%"
    return f'<p class="next"><b>Suggested next:</b> practise {escape(topic["name"])}, {why}.</p>'


def _activity(report: dict) -> str:
    rows = "".join(
        f"""<tr><td>{_day(day['date'])}</td>
        <td class="num">{day['quiz_answers']}</td>
        <td class="num">{day['quick_check_answers']}</td>
        <td class="num">{day['cards_marked']}</td>
        <td>{'Yes' if day['active'] else '<span class="muted">No</span>'}</td></tr>"""
        for day in report["activity"]["days"]
    )
    return f"""
    <h2>Activity</h2>
    <table>
      <tr><th>Day</th><th class="num">Quiz answers</th><th class="num">Quick checks</th>
          <th class="num">Cards marked</th><th>Active</th></tr>
      {rows}
    </table>
    """


def _topics(report: dict) -> str:
    if not report["topics"]:
        return '<h2>Your topics</h2><p class="muted">You aren\'t pursuing any topics yet.</p>'
    rows = []
    for topic in report["topics"]:
        now = None if topic["mastery"] is None else round(topic["mastery"] * 100)
        before = None if topic["mastery_week_ago"] is None else round(topic["mastery_week_ago"] * 100)
        if now is None:
            change = '<span class="muted">-</span>'
        elif before is None:
            change = "new this week"
        else:
            change = _change(now, before, " pts")
        if topic["goal_mastery"] is None:
            goal = '<span class="muted">-</span>'
        else:
            goal = f"{round(topic['goal_mastery'] * 100)}%"
            if topic["goal_reached"]:
                goal += ' <span class="good">reached</span>'
            elif topic["target_date"]:
                goal += f" by {_day(topic['target_date'], '%d %b')}"
        name = escape(topic["name"])
        if topic["state"] != "active":
            name += f' <span class="muted">({topic["state"]})</span>'
        rows.append(
            f"""<tr><td>{name}</td><td>{STATUS_LABELS[topic['status']]}</td>
            <td class="num">{'-' if now is None else f'{now}%'}</td><td>{change}</td>
            <td class="num">{topic['answers_this_week']}</td><td>{goal}</td></tr>"""
        )
    return f"""
    <h2>Your topics</h2>
    <table>
      <tr><th>Topic</th><th>Status</th><th class="num">Mastery</th><th>Change</th>
          <th class="num">Answers</th><th>Goal</th></tr>
      {''.join(rows)}
    </table>
    """


def _card_list(title: str, cards: list, total: int, empty: str) -> str:
    if not cards:
        return f'<h3>{title} (0)</h3><p class="muted">{empty}</p>'
    items = "".join(
        f"<li>{escape(card['title'])} <span class=\"muted\">&middot; {escape(card['document_title'])}</span></li>"
        for card in cards
    )
    more = f'<p class="muted small">and {total - len(cards)} more</p>' if total > len(cards) else ""
    return f"<h3>{title} ({total})</h3><ul>{items}</ul>{more}"


def _review(report: dict) -> str:
    review = report["review"]
    if review["repeated_misses"]:
        misses = "<ul>" + "".join(
            f"<li>{escape(miss['question'])}"
            + (f' <span class="muted">&middot; {escape(miss["topic_name"])}</span>' if miss["topic_name"] else "")
            + f' <span class="bad">missed {miss["misses"]}&times;</span></li>'
            for miss in review["repeated_misses"]
        ) + "</ul>"
    else:
        misses = '<p class="muted">None right now.</p>'
    return (
        "<h2>What to review</h2>"
        + _card_list("Confused cards", review["confused_cards"], review["confused_total"], "No cards marked Confused.")
        + _card_list("Saved for revision", review["saved_cards"], review["saved_total"], "No cards saved for revision.")
        + "<h3>Questions you keep missing</h3>"
        + misses
    )


def _materials(report: dict) -> str:
    if not report["materials"]:
        return '<h2>Your materials</h2><p class="muted">No materials uploaded yet.</p>'
    rows = "".join(
        f"""<tr><td>{escape(m['title'])}</td>
        <td>{escape(m['topic_name']) if m['topic_name'] else '<span class="muted">-</span>'}</td>
        <td class="num">{m['understood_count']} of {m['card_count']}</td>
        <td class="num">{m['confused_count']}</td><td class="num">{m['saved_count']}</td>
        <td>{'Yes' if m['studied_this_week'] else '<span class="muted">No</span>'}</td></tr>"""
        for m in report["materials"]
    )
    return f"""
    <h2>Your materials</h2>
    <table>
      <tr><th>Material</th><th>Topic</th><th class="num">Understood</th><th class="num">Confused</th>
          <th class="num">Saved</th><th>This week</th></tr>
      {rows}
    </table>
    """


def report_html(report: dict, email: str) -> str:
    period = report["period"]
    span = f"{_day(period['start_date'], '%d %B')} - {_day(period['end_date'], '%d %B %Y')}"
    return f"""
    <h1>Weekly Learning Report</h1>
    <p class="muted">{escape(email)} &middot; {span}</p>
    {_suggestion(report)}
    {_summary(report)}
    {_activity(report)}
    {_topics(report)}
    {_review(report)}
    {_materials(report)}
    <p class="muted small" style="margin-top: 14pt;">
      Generated by Ahaia on {period['generated_at'][:16]} UTC. This report counts what you did (answers and
      cards you marked), not minutes, because reading time isn't recorded. A card you re-mark counts on the
      day of its latest mark.
    </p>
    """


def render_pdf(report: dict, email: str) -> bytes:
    return html_to_pdf(report_html(report, email))


def html_to_pdf(html: str, images: dict | None = None) -> bytes:
    """`images` maps the file names used in <img src> to their bytes."""
    archive = pymupdf.Archive()
    for name, content in (images or {}).items():
        archive.add(content, name)
    story = pymupdf.Story(html=html, user_css=CSS, archive=archive)
    buffer = io.BytesIO()
    writer = pymupdf.DocumentWriter(buffer)
    page = pymupdf.paper_rect("a4")
    content = page + (PAGE_MARGIN, PAGE_MARGIN, -PAGE_MARGIN, -PAGE_MARGIN)
    more = True
    while more:
        device = writer.begin_page(page)
        more, _ = story.place(content)
        story.draw(device)
        writer.end_page()
    writer.close()
    return buffer.getvalue()


def filename(report: dict) -> str:
    return f"ahaia-weekly-report-{report['period']['end_date']}.pdf"
