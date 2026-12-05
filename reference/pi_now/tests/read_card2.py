from mfrc522 import MFRC522

reader = MFRC522(bus=0, device=1, pin_mode=11, pin_rst=24)
print('Hold a card or tag on reader 2... (Ctrl+C to stop)')
while True:
    status, _ = reader.MFRC522_Request(reader.PICC_REQIDL)
    if status != reader.MI_OK:
        continue
    status, uid = reader.MFRC522_Anticoll()
    if status == reader.MI_OK:
        print('Card UID:', bytes(uid[:4]).hex().upper())
