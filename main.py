"""
main.py
Unified simulation and physical-demo entry point for Vendigo (ISM 6106) on Raspberry Pi Pico 2 W (MicroPython).

PROVISIONAL HARDWARE & PIN ASSIGNMENTS (for Wokwi Stage 1 & initial physical build):
- I2C0 16x2 LCD   : SDA = GP0, SCL = GP1
- Stock LED Ring  : DIN = GP2 (8 NeoPixels)
- Servo Lock      : PWM = GP9 (Wokwi only; 0 deg locked, 90 deg unlocked)
- Confirm Button  : GP14 (active-low with internal pull-up)
- Drawer Switch   : GP15 (Wokwi: held = closed; physical demo: press to toggle)
- RFID RC522      : SPI0 SCK GP6, MOSI GP7, MISO GP4, CS GP5, RST GP22 (physical only)
- Passive Buzzer  : GP16 (PWM)
- Browsing Knob   : GP26 (ADC0, simulated potentiometer; provisional for physical build)
"""

import time
from Log import Log, WARN
from vendigo_hardware import LCD, Knob, Button, LEDStrip, Buzzer, ServoLock, Drawer
from vendigo_models import Product, Inventory, PaymentService
from vendigo_machine import MobileVendingMachine


# Provisional pin definitions for Raspberry Pi Pico 2 W
PIN_LCD_SDA = 0
PIN_LCD_SCL = 1
PIN_LED_RING = 2
PIN_SERVO_LOCK = 9
PIN_CONFIRM_BTN = 14
PIN_DRAWER_SWITCH = 15
PIN_BUZZER = 16
PIN_KNOB_ADC = 26

# False = physical RFID demo; True = Wokwi (no RFID reader required).
SIMULATE_PAYMENT = False


def build_sample_inventory():
    """Create Stage 1 sample products demonstrating Ready, Low Stock, and Out of Stock."""
    inventory = Inventory(lowStockThreshold=2)
    inventory.addProduct(Product("P1", "Potato Chips", "Chips", 150, stock=4, drawerId=1))
    inventory.addProduct(Product("P2", "Granola Bar", "Granola Bar", 200, stock=2, drawerId=1))
    inventory.addProduct(Product("P3", "Bottled Water", "Water Bottle", 125, stock=1, drawerId=1))
    inventory.addProduct(Product("P4", "Trail Mix", "Trail Mix", 250, stock=0, drawerId=1))
    return inventory


def main():
    # Suppress verbose PicoLibrary per-poll info logs while keeping warnings/errors visible
    Log.level = WARN
    lcd = LCD(sda=PIN_LCD_SDA, scl=PIN_LCD_SCL)
    if not SIMULATE_PAYMENT:
        lcd.displayLine1("   Welcome to")
        lcd.displayLine2("    VENDIGO!")
        time.sleep(3)
    knob = Knob(pin=PIN_KNOB_ADC)
    confirm_button = Button(pin=PIN_CONFIRM_BTN, name="Confirm", debounceMs=200, lowActive=True)
    drawer_switch = Button(pin=PIN_DRAWER_SWITCH, name="Drawer", debounceMs=30, lowActive=True)
    led_strip = LEDStrip(pin=PIN_LED_RING, numLEDs=8, brightness=0.5)
    buzzer = Buzzer(pin=PIN_BUZZER)
    # The physical demo uses logical drawer state, not servo actuation.
    servo_lock = ServoLock(pin=PIN_SERVO_LOCK, lockedAngle=0, unlockedAngle=90) if SIMULATE_PAYMENT else None
    drawer = Drawer(drawerId=1, servoLock=servo_lock, closedSwitch=drawer_switch,
                    manualDemo=not SIMULATE_PAYMENT)

    inventory = build_sample_inventory()
    payment_service = PaymentService()

    machine = MobileVendingMachine(
        inventory=inventory,
        paymentService=payment_service,
        drawers=[drawer],
        lcd=lcd,
        knob=knob,
        button=confirm_button,
        ledStrip=led_strip,
        buzzer=buzzer,
        simulatePayment=SIMULATE_PAYMENT,
    )

    if SIMULATE_PAYMENT:
        print("Vendigo Wokwi ready. Hold Drawer button (Ctrl+Click) to close drawer.")
    else:
        print("Vendigo physical demo ready. Tap RFID card and press blue button to open/close.")
    while True:
        machine.update()
        time.sleep_ms(40)


if __name__ == "__main__":
    main()
