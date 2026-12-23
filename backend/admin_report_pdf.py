"""The admin report as an A4 PDF, from the same dict the admin page shows."""

from html import escape

from branding import LOGO_SVG, SITE_NAME, SITE_TAG
from learning_report_pdf import STATUS_LABELS, _day, html_to_pdf

LONGEST_WORD = 30
NONE = '<span class="muted">-</span>'


def _cell(text: str) -> str:
    """Escaped text for a table cell. The PDF engine never breaks inside a word, so one
    long email would push the other columns off the page: split long words ourselves."""
    return " ".join(
        "<br/>".join(escape(word[i:i + LONGEST_WORD]) for i in range(0, len(word), LONGEST_WORD))
        for word in text.split()
    )


def _pct(value) -> str:
    return NONE if value is None else f"{value}%"


def _mastery(value) -> str:
    return NONE if value is None else f"{round(value * 100)}%"


def _letterhead() -> str:
    return f"""
    <table style="margin: 0 0 12pt 0;"><tr>
      <td style="width: 40pt; padding: 0 0 8pt 0; border-bottom: 2px solid #6d28d9;">
        <img src="logo.svg" style="width: 32pt; height: 32pt;"/></td>
      <td style="padding: 4pt 0 8pt 0; border-bottom: 2px solid #6d28d9;">
        <b style="font-size: 20pt; color: #1a1033;">{SITE_NAME}</b>
        <span style="font-size: 8.5pt; color: #6d28d9;">&nbsp;{SITE_TAG}</span></td>
    </tr></table>
    """


def report_html(report: dict) -> str:
    summary, course = report["summary"], report["filters"]["course"]
    course_rows = "".join(
        f"""<tr><td>{_cell(c['name'])}</td><td class="num">{c['students']}</td><td class="num">{c['answered']}</td>
        <td class="num">{_pct(c['accuracy'])}</td><td class="num">{_mastery(c['average_mastery'])}</td>
        <td class="num">{c['mastered']}</td></tr>"""
        for c in report["courses"]
    )
    filter_rows = "".join(
        f"<tr><td>{escape(f['label'])}</td><td>{_cell(f['value'])}</td></tr>" for f in report["applied_filters"]
    )
    student_rows = "".join(
        f"""<tr><td class="num">{number}</td><td>{_cell(s['email'])}</td>
        <td>{STATUS_LABELS[s['status']] if course else _cell(', '.join(s['courses'])) or NONE}</td>
        <td class="num">{s['answered']}</td><td class="num">{_pct(s['accuracy'])}</td>
        <td class="num">{_mastery(s['mastery'])}</td>
        <td class="num">{s['cards_marked']}</td><td class="num">{s['materials']}</td>
        <td>{_day(s['last_active_at'], '%d&nbsp;%b&nbsp;%Y') if s['last_active_at'] else NONE}</td></tr>"""
        for number, s in enumerate(report["students"], start=1)
    )
    courses = f"""<h2>Courses</h2><table>
      <tr><th>Course</th><th class="num">Students</th><th class="num">Answers</th><th class="num">Accuracy</th>
          <th class="num">Avg. mastery</th><th class="num">Mastered</th></tr>{course_rows}</table>""" if course_rows else ""
    students = f"""<table>
      <tr><th class="num">#</th><th>Student</th><th>{'Status' if course else 'Courses'}</th><th class="num">Answers</th>
          <th class="num">Accuracy</th><th class="num">Mastery</th>
          <th class="num">Cards</th><th class="num">Materials</th><th>Last active</th></tr>{student_rows}</table>
      """ if student_rows else '<p class="muted">No students match these filters.</p>'
    return f"""
    {_letterhead()}
    <h1>{_cell(report['title'])}</h1>
    <p class="muted">Generated on {report['generated_at'][:16]} UTC</p>
    <h2>Filters applied</h2>
    <table>{filter_rows}</table>
    <h2>Summary</h2>
    <table>
      <tr><td>Students</td><td>{summary['students']}</td></tr>
      <tr><td>Active in this period</td><td>{summary['active_students']}</td></tr>
      <tr><td>Questions answered</td><td>{summary['answered']}</td></tr>
      <tr><td>Accuracy</td><td>{_pct(summary['accuracy'])}</td></tr>
      <tr><td>Average mastery</td><td>{_mastery(summary['average_mastery'])}</td></tr>
    </table>
    {courses}
    <h2>Student records ({summary['students']})</h2>
    {students}
    <p class="muted small" style="margin-top: 14pt;">
      A student takes a course if they added it, filed
      material under it, or answered questions about it. Last active is within the chosen period, in UTC.
    </p>
    """


def render_pdf(report: dict) -> bytes:
    return html_to_pdf(report_html(report), images={"logo.svg": LOGO_SVG.encode()})
