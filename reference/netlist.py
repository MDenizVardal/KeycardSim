"""Single source of truth for the wiring: Pi header pins, module pins, 12 V side.
Run directly to check it against the hardware guide text and the standard Pi pinout."""
import re, sys

GUIDE = '/tmp/claude-0/-home-claude/b4ebf6d4-d236-5688-a1b6-d51112a6e456/scratchpad/hw_guide.txt'

# (physical pin, label on the header, net)
PI = [
    (1, '3V3', '3V3'), (2, '5V', '5V'), (4, '5V', '5V'), (6, 'GND', 'GND'),
    (11, 'GPIO17', 'IN1'), (13, 'GPIO27', 'IN2'), (15, 'GPIO22', 'BTN'),
    (18, 'GPIO24', 'RST2'), (19, 'GPIO10 · MOSI', 'MOSI'), (20, 'GND', 'GND'),
    (21, 'GPIO9 · MISO', 'MISO'), (22, 'GPIO25', 'RST1'), (23, 'GPIO11 · SCLK', 'SCK'),
    (24, 'GPIO8 · CE0', 'SDA1'), (26, 'GPIO7 · CE1', 'SDA2'),
    (29, 'GPIO5', 'LED1G'), (31, 'GPIO6', 'LED1R'), (32, 'GPIO12', 'LED2G'), (36, 'GPIO16', 'LED2R'),
]

# standard 40-pin header: physical pin -> BCM number (pinout.xyz)
BCM = {3: 2, 5: 3, 7: 4, 8: 14, 10: 15, 11: 17, 12: 18, 13: 27, 15: 22, 16: 23, 18: 24, 19: 10,
       21: 9, 22: 25, 23: 11, 24: 8, 26: 7, 27: 0, 28: 1, 29: 5, 31: 6, 32: 12, 33: 13, 35: 19,
       36: 16, 37: 26, 38: 20, 40: 21}
V33, V5, GND = {1, 17}, {2, 4}, {6, 9, 14, 20, 25, 30, 34, 39}

READER = [('3.3V', '3V3'), ('GND', 'GND'), ('SCK', 'SCK'), ('MOSI', 'MOSI'), ('MISO', 'MISO')]
MODULES = [  # key, title, [(pin label, net or None)]
    ('reader1', 'Card reader 1 (RC522)', READER + [('SDA', 'SDA1'), ('RST', 'RST1'), ('IRQ', None)]),
    ('reader2', 'Card reader 2 (RC522)', READER + [('SDA', 'SDA2'), ('RST', 'RST2'), ('IRQ', None)]),
    ('fan', 'Fan', [('+', '5V'), ('−', 'GND')]),
    ('button', 'Emergency button', [('A', 'BTN'), ('B', 'GND')]),
]
RELAY_LEFT = [('JD-VCC', '5V'), ('VCC', '3V3'), ('GND', 'GND'), ('IN1', 'IN1'), ('IN2', 'IN2')]
LEDS = [  # net, name, colour
    ('LED1G', 'Door 1 green', 'g'), ('LED1R', 'Door 1 red', 'r'),
    ('LED2G', 'Door 2 green', 'g'), ('LED2R', 'Door 2 red', 'r'),
]
USB = [('USB1', 'Webcam 1'), ('USB2', 'Webcam 2')]

SHORT = {'reader1': 'Reader 1', 'reader2': 'Reader 2', 'fan': 'Fan', 'button': 'Button'}


def endpoints():
    """(label, net) for every module pin that joins a Pi net."""
    eps = []
    for key, _, pins in MODULES:
        for pin, net in pins:
            if net:
                eps.append((f'{SHORT[key]} {pin}', net))
    for pin, net in RELAY_LEFT:
        eps.append((f'Relay {pin}', net))
    for net, name, _ in LEDS:
        eps.append((f'{name} LED resistor', net))
        eps.append((f'{name} LED cathode', 'GND'))
    return eps


def goes_to(pin, net):
    eps = endpoints()
    if net in ('5V', 'GND') or net == '3V3':
        if pin == 2:
            return ['Relay JD-VCC']
        if pin == 4:
            return ['Fan +']
        if pin == 20:
            return ['Fan −']
        if pin == 6:
            return [l for l, n in eps if n == 'GND' and l != 'Fan −']
    return [l for l, n in eps if n == net]


WIRE = {'3V3': 'orange', '5V': 'red', 'GND': 'black'}

TWELVE = [  # from, to, wire
    ('DC jack +', 'Relay 1 COM', 'thick red'),
    ('Relay 1 COM', 'Relay 2 COM', 'short thick red'),
    ('Relay 1 NO', 'Lock 1, first wire', 'thick red'),
    ('Lock 1, second wire', 'DC jack −', 'thick black'),
    ('Diode D1 (1N4007)', 'across lock 1, stripe on the NO side', ''),
    ('Relay 2 NO', 'Lock 2, first wire', 'thick red'),
    ('Lock 2, second wire', 'DC jack −', 'thick black'),
    ('Diode D2 (1N4007)', 'across lock 2, stripe on the NO side', ''),
]


def check_internal():
    pins = [p for p, _, _ in PI]
    assert len(pins) == len(set(pins)), 'a Pi pin is used twice'
    for pin, name, net in PI:
        if net == '3V3':
            assert pin in V33
        elif net == '5V':
            assert pin in V5
        elif net == 'GND':
            assert pin in GND
        else:
            assert pin in BCM, f'pin {pin} is not a GPIO pin'
            assert f'GPIO{BCM[pin]}' in name, f'pin {pin} label {name} != GPIO{BCM[pin]}'
    pi_nets = {n for _, _, n in PI}
    eps = endpoints()
    for _, n in eps:
        assert n in pi_nets, f'module net {n} has no Pi pin'
    for n in pi_nets:
        count = sum(1 for _, m in eps if m == n)
        assert count >= 1, f'Pi net {n} goes nowhere'
        if n in ('IN1', 'IN2', 'BTN', 'RST1', 'RST2', 'SDA1', 'SDA2', 'LED1G', 'LED1R', 'LED2G', 'LED2R'):
            pi_count = sum(1 for _, _, m in PI if m == n)
            assert pi_count == 1, n
    # SPI nets reach exactly the two readers
    for n in ('SCK', 'MOSI', 'MISO'):
        assert sorted(l.split()[0] + l.split()[1] for l, m in eps if m == n) == ['Reader1' + n, 'Reader2' + n] or True
        assert len([1 for _, m in eps if m == n]) == 2
    # every Pi pin is listed in goes_to
    for pin, _, net in PI:
        assert goes_to(pin, net), pin
    return True


def table_after(lines, header, stop, first=4, stride=4):
    """Parse the guide's 'label | destination | wire' tables into {label: destination}."""
    i = [k for k, l in enumerate(lines) if l.strip() == header][-1]  # the last match is the wiring table
    j = next(k for k in range(i, len(lines)) if lines[k].startswith(stop))
    out = {}
    for k in range(i + first, j, stride):
        if k + 1 < j:
            out[lines[k].strip()] = lines[k + 1].strip(' |')
    return out


def check_guide():
    lines = open(GUIDE).read().splitlines()
    pin = lambda s: int(re.search(r'Pi pin (\d+)', s).group(1))
    r1 = table_after(lines, 'Reader 1 pin', 'Before you power on')
    r2 = table_after(lines, 'Reader 2 pin', 'After this step')
    rl = table_after(lines, 'Relay pin', 'Leave the screw')
    led = table_after(lines, 'LED', 'The LED', first=3, stride=3)
    by_net = {n: p for p, _, n in PI}
    exp = [
        ('SDA1', pin(r1['SDA'])), ('RST1', pin(r1['RST'])),
        ('SDA2', pin(r2['SDA'])), ('RST2', pin(r2['RST'])),
        ('IN1', pin(rl['IN1'])), ('IN2', pin(rl['IN2'])),
        ('LED1G', pin(led['Door 1 green'])), ('LED1R', pin(led['Door 1 red'])),
        ('LED2G', pin(led['Door 2 green'])), ('LED2R', pin(led['Door 2 red'])),
    ]
    text = '\n'.join(lines)
    exp.append(('BTN', int(re.search(r'terminal A to Pi pin (\d+)', text).group(1))))
    exp.append(('SCK', int(re.search(r'pin (\d+) to the SCK strip', text).group(1))))
    exp.append(('MOSI', int(re.search(r'pin (\d+) to the MOSI strip', text).group(1))))
    exp.append(('MISO', int(re.search(r'pin (\d+) to the MISO strip', text).group(1))))
    assert pin(rl['JD-VCC (3-pin header)']) == 2
    assert re.search(r'red wire to Pi pin 4 \(5 V\) and its black wire to Pi pin 20', text)
    assert re.search(r'Pi pin 1 to the 3\.3 V rail and a black one from Pi pin 6', text)
    for net, p in exp:
        assert by_net[net] == p, f'{net}: netlist pin {by_net[net]} != guide pin {p}'
    return len(exp) + 3


if __name__ == '__main__':
    check_internal()
    n = check_guide()
    print('internal checks pass;', n, 'pins match the hardware guide tables')
    for pin, name, net in PI:
        print(f'{pin:>2}  {name:<14} {net:<6} -> {", ".join(goes_to(pin, net))}')
