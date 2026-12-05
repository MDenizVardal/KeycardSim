from gpiozero import OutputDevice
from time import sleep

relay1 = OutputDevice(17, active_high=False, initial_value=False)
relay2 = OutputDevice(27, active_high=False, initial_value=False)


def pulse(name, relays, seconds=2):
    input(f'Press Enter to fire {name} for {seconds} s...')
    for relay in relays:
        relay.on()
    sleep(seconds)
    for relay in relays:
        relay.off()


pulse('lock 1', [relay1])
pulse('lock 2', [relay2])
pulse('both locks', [relay1, relay2])
