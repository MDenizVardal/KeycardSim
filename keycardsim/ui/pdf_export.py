"""Writes a LogReport to an A4 PDF with Qt's own PDF writer (page numbers come from Qt)."""

from html import escape
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QPageSize, QPdfWriter, QTextDocument

from keycardsim.model.report import LogReport, ReportRow
from keycardsim.ui.frame_image import draw_frame

PHOTO_WIDTH = 96


def report_html(report: LogReport) -> str:
    s = report.summary
    denials = ", ".join(f"{escape(r.value)}: {n}" for r, n in s.denials.items()) or "none"
    per_door = ", ".join(f"{escape(name)}: {n}" for name, n in s.per_door.items()) or "none"
    emergencies = "<br>".join(escape(line) for line in s.emergencies) or "none"
    rows = "".join(_row_html(index, row) for index, row in enumerate(report.rows))
    return f"""
<h1 style="font-size:16pt">{escape(report.title)}</h1>
<p>System: {escape(report.system)}<br>
Generated: {escape(report.generated)}<br>
Filters: {escape(report.filters)}</p>
<h2 style="font-size:12pt">Summary</h2>
<table cellpadding="3">
<tr><td>Entries</td><td>{s.total}</td></tr>
<tr><td>Unlocks</td><td>{s.unlocks}</td></tr>
<tr><td>Denials</td><td>{denials}</td></tr>
<tr><td>Per door</td><td>{per_door}</td></tr>
<tr><td>Emergency</td><td>{emergencies}</td></tr>
</table>
<h2 style="font-size:12pt">Entries, newest first</h2>
<table border="1" cellspacing="0" cellpadding="3" width="100%">
<tr><th>Time</th><th>Door</th><th>Card</th><th>UID</th><th>Decision</th><th>Reason</th>
<th>Photo</th></tr>
{rows}
</table>"""


def _row_html(index: int, row: ReportRow) -> str:
    photo = "" if row.frame is None else f'<img src="frame:{index}" width="{PHOTO_WIDTH}">'
    cells = (row.time, row.door, row.card, row.uid, row.decision.value, row.reason.value)
    return "<tr>" + "".join(f"<td>{escape(c)}</td>" for c in cells) + f"<td>{photo}</td></tr>"


def export_pdf(report: LogReport, path: Path) -> None:
    with path.open("wb"):  # QPdfWriter hides open failures: raise OSError here instead
        pass
    document = QTextDocument()
    for index, row in enumerate(report.rows):
        if row.frame is not None:
            image = draw_frame(row.frame, row.time, 192, 144)
            document.addResource(
                QTextDocument.ResourceType.ImageResource.value, QUrl(f"frame:{index}"), image
            )
    document.setHtml(report_html(report))
    writer = QPdfWriter(str(path))
    writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    writer.setTitle(report.title)
    document.print_(writer)
