from pathlib import Path

from pytestqt.qtbot import QtBot

from keycardsim.__main__ import parse_args
from keycardsim.model.pins import Wiring
from keycardsim.model.records import Role
from keycardsim.ui.icon import icon_image, make_icon
from keycardsim.ui.main_window import MainWindow


def make_window(qtbot: QtBot, rooms: int = 2) -> MainWindow:
    window = MainWindow(rooms, live=False)
    qtbot.addWidget(window)
    return window


def test_45_rooms_simulate_system_1_with_20_doors(qtbot: QtBot) -> None:
    window = make_window(qtbot, 45)
    assert "3 systems" in window.notice.text()
    assert not window.notice.isHidden()
    assert len(window.rig.state().doors) == 20
    assert window.rig.plan.wiring is Wiring.EXPANDER
    assert not window.wiring.isEnabled()


def test_changing_the_room_count_rebuilds_the_rig(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    window.rooms.setValue(4)
    assert sorted(window.rig_view.drawing().units) == [1, 2, 3, 4]
    assert window.wiring.isEnabled()
    assert window.notice.isHidden()


def test_tick_runs_the_simulation_and_redraws(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    window.rig.tap("3E640E07", 1)
    window.tick(0.1)
    assert window.rig.state().doors[0].lock_open
    assert window.rig_view.drawing().units[1].green.lit


def test_a_card_added_in_the_app_appears_in_the_tray(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    app = window.app_view
    app.uid_edit.setText("C0FFEE01")
    app.label_edit.setText("Spare")
    app.role_combo.setCurrentIndex(app.role_combo.findData(Role.GUEST))
    app.add_button.click()
    window.tick(0.05)
    assert "C0FFEE01" in window.tray.uids()


def test_interference_switches_reach_the_rig(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    window.interference.setChecked(True)
    window.reinit_fix.setChecked(False)
    window.rig.tap("3E640E07", 1)
    window.tick(0.1)
    assert window.rig.state().doors[1].reader_deaf


def test_reset_starts_a_fresh_rig(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    window.rig.tap("3E640E07", 1)
    window.tick(0.1)
    window.reset_button.click()
    assert window.rig.state().log == []


def test_icon(qtbot: QtBot, tmp_path: Path) -> None:
    assert not make_icon().isNull()
    path = tmp_path / "icon.ico"
    assert icon_image().save(str(path), "ICO")
    assert path.stat().st_size > 0


def test_parse_args() -> None:
    assert parse_args([]).rooms == 2
    assert parse_args(["--rooms", "45"]).rooms == 45
