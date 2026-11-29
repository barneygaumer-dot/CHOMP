#!/usr/bin/env python3

import serial
import time

PORT = __import__("os").environ.get("CHOMP_PORT", "/dev/ttyUSB0")
BAUD = 115200

CONNECT = bytes.fromhex("34 52 05 10 9B")
END = bytes.fromhex("34 52 05 EE 79")
ACK = b"\x06"

print("CHOMP v0.1.0 - FIRST CONTACT")
print(f"Device: {PORT}")
print(f"Baud:   {BAUD}")
print("-" * 60)

try:
    with serial.Serial(
        port=PORT,
        baudrate=BAUD,
        bytesize=serial.EIGHTBITS,
        parity=serial.PARITY_NONE,
        stopbits=serial.STOPBITS_ONE,
        timeout=0.2,
        write_timeout=1,
        exclusive=True,
        rtscts=False,
        dsrdtr=False,
        xonxoff=False
    ) as radio:

        radio.dtr = True
        radio.rts = False
        time.sleep(0.2)
        radio.reset_input_buffer()

        connected = False

        try:
            for attempt in range(1, 3):
                print(f"[TX] Attempt {attempt}: {CONNECT.hex(' ').upper()}")

                radio.write(CONNECT)
                radio.flush()

                response = radio.read(1)

                if response:
                    print(f"[RX] {response.hex(' ').upper()}")
                else:
                    print("[RX] TIMEOUT")

                if response == ACK:
                    connected = True
                    print("[SUCCESS] RADIO ACKNOWLEDGED")
                    break

                if response not in (b"", b"\x00"):
                    print("[ABORT] Unexpected response")
                    break

        finally:
            print(f"[TX] END: {END.hex(' ').upper()}")
            radio.write(END)
            radio.flush()
            time.sleep(0.1)

        if connected:
            print("[SUCCESS] FIRST CONTACT ESTABLISHED")
        else:
            print("[FAIL] Handshake not established")

except serial.SerialException as exc:
    print(f"[ERROR] {exc}")

print("[INFO] Session closed")
