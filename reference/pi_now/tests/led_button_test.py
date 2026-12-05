from gpiozero import LED, Button
from time import sleep

leds = {'door 1 green': LED(5), 'door 1 red': LED(6),
        'door 2 green': LED(12), 'door 2 red': LED(16)}

for name, led in leds.items():
    print(name)
    led.on()
    sleep(1)
    led.off()

button = Button(22)
print('Press the emergency button...')
button.wait_for_press()
print('Pressed!')
button.close()
for led in leds.values():
    led.close()
