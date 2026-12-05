from datetime import datetime
from pathlib import Path

import pytest
from PySide6.QtWidgets import QFileDialog
from pytestqt.qtbot import QtBot

from keycardsim.model.pins import Wiring
from keycardsim.model.records import Decision, Role
from keycardsim.model.report import ReportFilters
from keycardsim.model.rig import Rig
from keycardsim.ui.app_view import AppView
from keycardsim.ui.pdf_export import report_html

START = datetime(2026, 12, 5, 10, 0, 0)


def make_app(qtbot: QtBot) -> tuple[AppView, Rig]:
    view = AppView()
    qtbot.addWidget(view)
    rig = Rig(2, Wiring.DIRECT, started_at=START)
    view.set_rig(rig)
    return view, rig


def two_taps(view: AppView, rig: Rig) -> None:
    rig.tap("DEADBEEF", 2)
    rig.advance(1.0)
    rig.tap("3E640E07", 1)
    rig.advance(0.1)
    view.show_state(rig.state())


def test_banner_follows_emergency(qtbot: QtBot) -> None:
    view, rig = make_app(qtbot)
    assert view.banner.isHidden()
    view.emergency_button.click()
    assert rig.state().emergency
    assert not view.banner.isHidden()
    assert view.emergency_button.text() == "Turn emergency off"


def test_doors_tab_shows_names_lock_state_and_last_activity(qtbot: QtBot) -> None:
    view, rig = make_app(qtbot)
    rig.tap("3E640E07", 1)
    rig.advance(0.1)
    view.show_state(rig.state())
    assert view.doors_table.item(0, 0).text() == "Room 101"
    assert view.doors_table.item(0, 1).text() == "open"
    assert "3E640E07" in view.doors_table.item(0, 2).text()


def test_renaming_a_door_in_the_table(qtbot: QtBot) -> None:
    view, rig = make_app(qtbot)
    view.doors_table.item(1, 0).setText("Suite")
    assert rig.state().doors[1].name == "Suite"


def test_adding_a_card(qtbot: QtBot) -> None:
    view, rig = make_app(qtbot)
    view.uid_edit.setText("c0ffee01")
    view.label_edit.setText("Spare 102")
    view.role_combo.setCurrentIndex(view.role_combo.findData(Role.GUEST))
    view.door_combo.setCurrentIndex(view.door_combo.findData(2))
    view.add_button.click()
    assert any(c.uid == "C0FFEE01" and c.door_id == 2 for c in rig.state().cards)
    assert view.cards_table.rowCount() == 5
    assert view.cards_error.text() == ""


def test_a_bad_uid_shows_the_error(qtbot: QtBot) -> None:
    view, _ = make_app(qtbot)
    view.uid_edit.setText("xyz")
    view.label_edit.setText("Bad")
    view.add_button.click()
    assert "8 hex digits" in view.cards_error.text()


def test_revoking_the_selected_card(qtbot: QtBot) -> None:
    view, rig = make_app(qtbot)
    view.cards_table.selectRow(0)
    view.revoke_button.click()
    assert not {c.uid: c for c in rig.state().cards}["3E640E07"].active


def test_log_lists_taps_newest_first_and_shows_photos(qtbot: QtBot) -> None:
    view, rig = make_app(qtbot)
    two_taps(view, rig)
    assert view.log_table.rowCount() == 2
    assert view.log_table.item(0, 2).text() == "Room 101"
    assert view.log_table.item(1, 5).text() == "photo"
    view.log_table.setCurrentCell(1, 0)
    assert not view.photo.pixmap().isNull()


def test_log_filters(qtbot: QtBot) -> None:
    view, rig = make_app(qtbot)
    two_taps(view, rig)
    view.filter_decision.setCurrentIndex(view.filter_decision.findData(Decision.DENY))
    assert view.log_table.rowCount() == 1
    assert view.filters(rig.state().time) == ReportFilters(decision=Decision.DENY)


def test_export_writes_a_pdf(qtbot: QtBot, tmp_path: Path) -> None:
    view, rig = make_app(qtbot)
    two_taps(view, rig)
    path = tmp_path / "log.pdf"
    view.export_to(path)
    data = path.read_bytes()
    assert data.startswith(b"%PDF")
    assert b"/Page" in data
    assert view.log_status.text() == "Saved log.pdf"


def test_report_html_lists_every_row_with_its_photo() -> None:
    rig = Rig(2, Wiring.DIRECT, started_at=START)
    rig.tap("DEADBEEF", 2)
    rig.advance(0.1)
    html = report_html(rig.report(ReportFilters(), START))
    assert "DEADBEEF" in html and "Unknown card" in html and 'src="frame:0"' in html


def test_export_to_a_missing_folder_raises(qtbot: QtBot, tmp_path: Path) -> None:
    view, _ = make_app(qtbot)
    with pytest.raises(OSError):
        view.export_to(tmp_path / "missing" / "log.pdf")


def test_a_failed_export_shows_could_not_save(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    view, _ = make_app(qtbot)
    path = str(tmp_path / "missing" / "log.pdf")
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (path, ""))
    view.export_button.click()
    assert view.log_status.text().startswith("Could not save")


def test_the_photo_preview_follows_the_log_after_a_refill(qtbot: QtBot) -> None:
    view, rig = make_app(qtbot)
    two_taps(view, rig)
    view.log_table.setCurrentCell(1, 0)  # the denied entry, with a photo
    assert not view.photo.pixmap().isNull()
    rig.tap("5A641007", 2)  # a newer entry without a photo: row 1 is now the earlier unlock
    rig.advance(0.1)
    view.show_state(rig.state())
    assert view.log_table.currentRow() == 1
    assert view.log_table.item(1, 5).text() == ""
    assert view.photo.text() == "No photo for this entry."


def test_a_renamed_card_shows_in_the_log(qtbot: QtBot) -> None:
    view, rig = make_app(qtbot)
    two_taps(view, rig)
    rig.rename_card("3E640E07", "Anna")
    view.show_state(rig.state())
    assert view.log_table.item(0, 2).text() == "Anna"
