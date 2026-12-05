from PySide6.QtCore import QByteArray, QMimeData, QPoint, QPointF, Qt
from PySide6.QtGui import QDragEnterEvent, QDragMoveEvent, QDropEvent, QWheelEvent
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot

from keycardsim.model.devices import DiodeMode
from keycardsim.model.pins import PHYSICAL, ExpanderPin, Wiring
from keycardsim.model.records import Card, Role
from keycardsim.model.rig import Rig
from keycardsim.model.store import UNKNOWN_UID
from keycardsim.ui.card_tray import UID_MIME, CardTray
from keycardsim.ui.rig_view import RigView


def make_view(
    qtbot: QtBot, doors: int = 2, wiring: Wiring = Wiring.DIRECT
) -> tuple[RigView, Rig]:
    view = RigView()
    qtbot.addWidget(view)
    view.resize(1200, 800)
    view.show()
    rig = Rig(doors, wiring)
    view.set_rig(rig)
    return view, rig


def drop(view: RigView, uid: str, door_id: int) -> None:
    mime = QMimeData()
    mime.setData(UID_MIME, QByteArray(uid.encode("ascii")))
    event = QDropEvent(
        QPointF(view.reader_point(door_id)),
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    view.dropEvent(event)


def test_dropping_a_card_on_a_reader_taps_it_and_lights_the_green_led(qtbot: QtBot) -> None:
    view, rig = make_view(qtbot)
    drop(view, "3E640E07", 1)
    rig.advance(0.1)
    view.show_state(rig.state())
    assert len(rig.state().log) == 1
    assert view.drawing().units[1].green.lit
    assert view.drawing().pins[PHYSICAL[5]].lit  # GPIO5 drives the green LED
    assert not view.drawing().pins[PHYSICAL[17]].lit  # relay input pulled low


def test_door_at_finds_the_reader_under_a_point(qtbot: QtBot) -> None:
    view, _ = make_view(qtbot)
    assert view.door_at(view.reader_point(2)) == 2


def _point_on_lock(view: RigView, door_id: int) -> QPoint:
    return view.mapFromScene(view.drawing().units[door_id].lock.sceneBoundingRect().center())


def _card_mime(uid: str) -> QMimeData:
    mime = QMimeData()
    mime.setData(UID_MIME, QByteArray(uid.encode("ascii")))
    return mime


def test_a_card_dragged_onto_any_part_of_a_door_opens_it(qtbot: QtBot) -> None:
    """Real event path: drag events go to the viewport, as they do under Windows."""
    view, rig = make_view(qtbot)
    mime = _card_mime("5A641007")
    point = _point_on_lock(view, 2)
    actions = Qt.DropAction.CopyAction | Qt.DropAction.MoveAction
    buttons, mods = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
    enter = QDragEnterEvent(QPointF(point), actions, mime, buttons, mods)
    QApplication.sendEvent(view.viewport(), enter)
    move = QDragMoveEvent(QPointF(point), actions, mime, buttons, mods)
    QApplication.sendEvent(view.viewport(), move)
    assert move.isAccepted()
    assert view.drawing().units[2].highlighted
    drop_event = QDropEvent(QPointF(point), actions, mime, buttons, mods)
    QApplication.sendEvent(view.viewport(), drop_event)
    assert not view.drawing().units[2].highlighted
    rig.advance(0.1)
    assert rig.state().doors[1].lock_open


def test_dragging_over_empty_canvas_is_refused(qtbot: QtBot) -> None:
    view, _ = make_view(qtbot)
    actions = Qt.DropAction.CopyAction | Qt.DropAction.MoveAction
    buttons, mods = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
    corner = QPointF(QPoint(2, 2))
    mime = _card_mime("3E640E07")
    QApplication.sendEvent(view.viewport(), QDragEnterEvent(corner, actions, mime, buttons, mods))
    move = QDragMoveEvent(corner, actions, mime, buttons, mods)
    QApplication.sendEvent(view.viewport(), move)
    assert not move.isAccepted()
    assert not any(unit.highlighted for unit in view.drawing().units.values())


def test_clicking_the_button_toggles_emergency(qtbot: QtBot) -> None:
    view, rig = make_view(qtbot)
    center = view.drawing().button.sceneBoundingRect().center()
    qtbot.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, pos=view.mapFromScene(center))
    rig.advance(0.3)
    assert rig.state().emergency


def test_one_unit_per_door_and_a_hub_above_four(qtbot: QtBot) -> None:
    view, _ = make_view(qtbot, 7, Wiring.EXPANDER)
    assert sorted(view.drawing().units) == list(range(1, 8))
    assert view.drawing().hub is not None
    small, _ = make_view(qtbot, 4, Wiring.DIRECT)
    assert small.drawing().hub is None


def test_the_camera_flashes_when_it_takes_a_photo(qtbot: QtBot) -> None:
    view, rig = make_view(qtbot)
    rig.tap("DEADBEEF", 2)
    rig.advance(0.1)
    view.show_state(rig.state())
    assert view.drawing().units[2].camera.lit
    rig.advance(1.0)
    view.show_state(rig.state())
    assert not view.drawing().units[2].camera.lit


def test_a_disturbed_reader_says_so(qtbot: QtBot) -> None:
    view, rig = make_view(qtbot)
    rig.set_interference(True)
    rig.set_reinit_fix(False)
    rig.tap("3E640E07", 1)
    rig.advance(0.1)
    view.show_state(rig.state())
    assert "disturbed" in view.drawing().units[2].status.text()
    assert "disturbed" in view.drawing().units[1].status.text()


def test_the_tray_lists_every_card_and_the_unknown_one(qtbot: QtBot) -> None:
    tray = CardTray()
    qtbot.addWidget(tray)
    tray.set_cards([Card("3E640E07", "Room 101", Role.GUEST, 1, True)])
    assert tray.uids() == ["3E640E07", UNKNOWN_UID]
    mime = tray.mimeData([tray.item(0)])
    assert bytes(mime.data(UID_MIME).data()) == b"3E640E07"


def test_a_reader_shows_re_initialised_after_a_relay_change(qtbot: QtBot) -> None:
    view, rig = make_view(qtbot)
    rig.tap("3E640E07", 1)
    rig.advance(0.4)
    view.show_state(rig.state())
    assert "re-initialised" in view.drawing().units[2].status.text()


def test_a_backwards_diode_shows_the_short_and_keeps_the_door_locked(qtbot: QtBot) -> None:
    view, rig = make_view(qtbot)
    rig.set_diode(DiodeMode.BACKWARDS)
    rig.tap("3E640E07", 1)
    rig.advance(0.1)
    view.show_state(rig.state())
    assert view.drawing().supply_text.text() == "SHORT CIRCUIT"
    assert view.drawing().units[1].lock_text.text() == "LOCKED"


def test_the_expander_output_of_a_green_led_lights(qtbot: QtBot) -> None:
    view, rig = make_view(qtbot, 6, Wiring.EXPANDER)
    rig.tap("A1000106", 6)
    rig.advance(0.1)
    view.show_state(rig.state())
    assert view.drawing().expander_pins[ExpanderPin(0, 14)].lit
    assert not view.drawing().expander_pins[ExpanderPin(0, 13)].lit


def test_no_wire_crosses_a_door_unit_except_its_own(qtbot: QtBot) -> None:
    for doors, wiring in ((7, Wiring.EXPANDER), (5, Wiring.DIRECT)):
        view, _ = make_view(qtbot, doors, wiring)
        drawing = view.drawing()
        frames = {
            d: u.frame.sceneBoundingRect().adjusted(2, 2, -2, -2) for d, u in drawing.units.items()
        }
        assert drawing.wire_items
        for item, door in drawing.wire_items:
            for step in range(301):
                point = item.mapToScene(item.path().pointAtPercent(step / 300))
                for other, frame in frames.items():
                    assert other == door or not frame.contains(point), (item.toolTip(), other)


def test_signal_wires_name_their_level(qtbot: QtBot) -> None:
    view, _ = make_view(qtbot)
    wires = view.drawing().signal_wires
    assert wires
    assert all("HIGH" in w.item.toolTip() or "LOW" in w.item.toolTip() for w in wires)


def test_every_bus_is_labelled(qtbot: QtBot) -> None:
    view, _ = make_view(qtbot, 7, Wiring.EXPANDER)
    assert {label.text() for label in view.drawing().bus_labels} == {"SPI", "5 V", "12 V", "I2C"}


def test_a_rig_set_before_the_first_show_is_fitted_when_shown(qtbot: QtBot) -> None:
    view = RigView()
    qtbot.addWidget(view)
    view.resize(1200, 800)
    view.set_rig(Rig(2, Wiring.DIRECT))
    before = view.transform()
    view.show()
    assert view.transform() != before
    box = view.mapFromScene(view.sceneRect()).boundingRect()
    viewport = view.viewport().rect()
    assert viewport.contains(box)
    assert box.width() >= 0.8 * viewport.width() or box.height() >= 0.8 * viewport.height()


def test_the_reader_status_hints_at_reset_when_the_fix_is_off(qtbot: QtBot) -> None:
    view, rig = make_view(qtbot)
    rig.set_interference(True)
    rig.set_reinit_fix(False)
    rig.tap("3E640E07", 1)
    rig.advance(0.1)
    view.show_state(rig.state())
    assert "Reset to recover" in view.drawing().units[1].status.text()


def test_the_drawing_names_the_relay_boards(qtbot: QtBot) -> None:
    small, _ = make_view(qtbot, 2)
    assert small.drawing().relay_label.text() == "Relay boards: 1 × 2-channel"
    big, _ = make_view(qtbot, 20, Wiring.EXPANDER)
    assert big.drawing().relay_label.text() == "Relay boards: 3 × 8-channel"
    assert "active low" in big.drawing().relay_label.toolTip()


def assert_fits(view: RigView) -> None:
    box = view.mapFromScene(view.sceneRect()).boundingRect()
    viewport = view.viewport().rect()
    assert viewport.contains(box)
    assert box.width() >= 0.8 * viewport.width() or box.height() >= 0.8 * viewport.height()


def test_resizing_refits_until_the_user_zooms(qtbot: QtBot) -> None:
    view, _ = make_view(qtbot)
    view.resize(700, 500)
    assert_fits(view)
    view.resize(1500, 900)
    assert_fits(view)
    wheel = QWheelEvent(
        QPointF(10, 10), QPointF(10, 10), QPoint(0, 0), QPoint(0, 120),
        Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase, False,
    )  # fmt: skip
    view.wheelEvent(wheel)
    zoomed = view.transform()
    view.resize(900, 600)
    assert view.transform() == zoomed
