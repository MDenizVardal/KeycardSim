from pytestqt.qtbot import QtBot

from keycardsim.model.devices import DiodeMode
from keycardsim.model.pins import Wiring
from keycardsim.model.rig import Rig
from keycardsim.ui.electrical_view import ElectricalView


def make_view(qtbot: QtBot) -> tuple[ElectricalView, Rig]:
    view = ElectricalView()
    qtbot.addWidget(view)
    rig = Rig(2, Wiring.DIRECT)
    view.set_rig(rig)
    return view, rig


def test_choosing_a_diode_mode(qtbot: QtBot) -> None:
    view, rig = make_view(qtbot)
    view.radios[DiodeMode.BACKWARDS].click()
    assert rig.state().diode is DiodeMode.BACKWARDS
    assert view.chart.mode is DiodeMode.BACKWARDS
    assert "short" in view.explanation.text()


def test_checks_table_lists_every_check(qtbot: QtBot) -> None:
    view, rig = make_view(qtbot)
    view.show_state(rig.state())
    assert view.checks_table.rowCount() == len(rig.state().electrical.checks)
    assert view.checks_table.item(2, 0).text() == "12 V supply"
    assert view.checks_table.item(2, 1).text() == "flagged"


def test_bars_show_now_and_worst(qtbot: QtBot) -> None:
    view, rig = make_view(qtbot)
    rig.tap("3E640E07", 1)
    rig.advance(0.1)
    view.show_state(rig.state())
    text = view.bars["12 V"].format()
    assert "0.80 A now" in text and "1.60 A worst" in text


def test_the_chart_paints_in_every_mode(qtbot: QtBot) -> None:
    view, _ = make_view(qtbot)
    view.chart.resize(320, 160)
    for mode in DiodeMode:
        view.chart.set_mode(mode)
        assert not view.chart.grab().isNull()
