from gpiozero import OutputDevice
from time import sleep

relays = [OutputDevice(17, active_high=False, initial_value=False),
          OutputDevice(27, active_high=False, initial_value=False)]

for number, relay in enumerate(relays, start=1):
    print('relay', number, 'on')
    relay.on()
    sleep(1)
    relay.off()
    sleep(1)
