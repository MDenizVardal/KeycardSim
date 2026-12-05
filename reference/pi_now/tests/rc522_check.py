import time
import spidev
from gpiozero import OutputDevice

# name: (reset GPIO number, SPI chip select number)
READERS = {'reader 1': (25, 0), 'reader 2': (24, 1)}

# A reader sleeps while its reset pin is low, so switch both on first.
resets = {name: OutputDevice(pin, initial_value=True) for name, (pin, _) in READERS.items()}
time.sleep(0.1)

for name, (_, device) in READERS.items():
    spi = spidev.SpiDev()
    spi.open(0, device)
    spi.max_speed_hz = 1_000_000
    version = spi.xfer2([0xEE, 0x00])[1]
    spi.close()
    print(name, hex(version))
