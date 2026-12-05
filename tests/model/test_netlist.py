from keycardsim.model.pins import BUTTON_GPIO, HEADER, SPI_GPIOS, Gpio, Wiring, build_pin_plan

# (physical pin, net) for every GPIO net in reference/netlist.py
NETLIST = [
    (11, "IN1"), (13, "IN2"), (15, "BTN"), (18, "RST2"), (19, "MOSI"), (21, "MISO"),
    (22, "RST1"), (23, "SCK"), (24, "SDA1"), (26, "SDA2"),
    (29, "LED1G"), (31, "LED1R"), (32, "LED2G"), (36, "LED2R"),
]  # fmt: skip


def test_doors_one_and_two_match_the_reference_netlist() -> None:
    plan = build_pin_plan(2, Wiring.DIRECT)
    d1, d2 = plan.doors[1], plan.doors[2]
    nets = {
        "IN1": d1.relay, "IN2": d2.relay, "RST1": d1.rst, "RST2": d2.rst,
        "SDA1": d1.cs, "SDA2": d2.cs, "LED1G": d1.green, "LED1R": d1.red,
        "LED2G": d2.green, "LED2R": d2.red, "BTN": Gpio(BUTTON_GPIO),
        "MOSI": Gpio(SPI_GPIOS["MOSI"]), "MISO": Gpio(SPI_GPIOS["MISO"]),
        "SCK": Gpio(SPI_GPIOS["SCK"]),
    }  # fmt: skip
    for physical, net in NETLIST:
        assert nets[net] == Gpio(HEADER[physical]), net
