# Generates the three Falstad circuits (CircuitJS legacy text format).
# Parts: 12 V adapter, relay contact (analog switch driven by a 20 Hz square wave),
# lock = 15 ohm + 50 mH, optional 1N4004 across the lock, 100 pF stray capacitance across the contact.
def circuit(diode):
    lines = [
        "$ 1 5.0E-6 10.20027730826997 50 5.0 50 5.0E-11",
        "v 96 288 96 128 0 0 40.0 12.0 0.0 0.0 0.5",          # 0 adapter, + at top
        "g 96 288 96 320 0",                                    # 1
        "w 96 128 192 128 0",                                   # 2
        "159 192 128 256 128 0 0.05 1.0E10 1.5",                # 3 relay contact
        "v 224 240 224 144 0 2 20.0 2.5 2.5 0.0 0.5",           # 4 control square wave 0..5 V
        "g 224 240 224 272 0",                                  # 5
        "w 256 128 320 128 0",                                  # 6
        "r 320 128 320 192 0 15.0",                             # 7 lock resistance
        "l 320 192 320 256 0 0.05 0.0",                         # 8 lock inductance
        "g 320 256 320 288 0",                                  # 9
        "w 192 128 192 96 0",                                   # 10
        "w 256 128 256 96 0",                                   # 11
        "c 192 96 256 96 0 1.0E-10 0.0",                        # 12 stray capacitance of the contact
    ]
    if diode == "correct":
        lines += ["w 320 128 384 128 0", "d 384 256 384 128 2 1N4004", "g 384 256 384 288 0"]
    elif diode == "backwards":
        lines += ["w 320 128 384 128 0", "d 384 128 384 256 2 1N4004", "g 384 256 384 288 0"]
    # text labels go after every real element so the scope element numbers stay put
    note = {"correct": "1N4007 diode", "none": "No diode", "backwards": "Diode backwards"}[diode]
    lines += [
        "x 30 208 30 208 0 14 12 V",
        "x 176 56 176 56 0 14 Relay contact, closed 25 ms of every 50 ms",
        "x 150 312 150 312 0 14 Pi relay signal, 20 Hz",
        "x 250 224 250 224 0 14 Lock coil",
        "x 396 192 396 192 0 14 " + note,
    ]
    # scopes: voltage across the contact (element 3), current through the lock (element 8)
    lines += ["o 3 64 0 2 20.0 1.0 0", "o 8 64 3 1 20.0 1.0 1"]
    return "\n".join(lines) + "\n"

if __name__ == "__main__":
    for d in ("correct", "none", "backwards"):
        open(f"lock_{d}.txt", "w").write(circuit(d))
        print("wrote", d)
