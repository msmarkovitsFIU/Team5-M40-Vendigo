"""
vendigo_hardware.py
Stage 1 hardware wrapper classes for Vendigo using the professor's PicoLibrary.
Class and operation names align with the Vendigo complete UML class diagram.
"""

import time
from Displays import LCDDisplay
from Button import Button as PicoButton
from LightStrip import LightStrip as PicoLightStrip
from Lights import GREEN, YELLOW, RED
from Buzzer import PassiveBuzzer, tones
from Motors import Servo as PicoServo
from Knob import Knob  # Knob lives in Knob.py; re-exported here for main.py


def _fit_line(text, width=16):
    """Truncate or right-pad text to fit a single 16-character LCD row."""
    s = "" if text is None else str(text)
    if len(s) >= width:
        return s[:width]
    return s + (" " * (width - len(s)))


class LCD:
    """UML LCD wrapper around PicoLibrary's LCDDisplay (16x2 I2C)."""

    def __init__(self, sda=0, scl=1, address=0x27, rows=2, columns=16):
        """Configure the LCD and record its dimensions and I2C settings."""
        self.rows = rows
        self.columns = columns
        self._display = LCDDisplay(sda=sda, scl=scl)
        self.i2c = getattr(self._display._lcd, "i2c", None)
        self.address = getattr(self._display._lcd, "i2c_addr", address)
        self._line1 = None
        self._line2 = None

    def displayLine1(self, text):
        """Display text on row 0 (16 chars max), avoiding redundant I2C writes."""
        fitted = _fit_line(text, self.columns)
        if fitted != self._line1:
            self._display.showText(fitted, row=0, col=0)
            self._line1 = fitted

    def displayLine2(self, text):
        """Display text on row 1 (16 chars max), avoiding redundant I2C writes."""
        fitted = _fit_line(text, self.columns)
        if fitted != self._line2:
            self._display.showText(fitted, row=1, col=0)
            self._line2 = fitted

    def clear(self):
        """Clear the LCD screen and reset cached line state."""
        self._display.clear()
        self._line1 = None
        self._line2 = None


class Button:
    """UML Button wrapper around PicoLibrary's Button with debounce and hold tracking."""

    def __init__(self, pin, name="Button", debounceMs=200, lowActive=True):
        """Wrap the PicoLibrary button and initialize press tracking."""
        self.pin = pin
        self.name = name
        self.debounceMs = debounceMs
        self._picoButton = PicoButton(pin, name, handler=None, lowActive=lowActive)
        self.lastPressed = self.isPressed()
        self.lastPressTime = time.ticks_ms()
        self.pressStartedMs = self.lastPressTime if self.lastPressed else 0
        self.longPressHandled = False
        self._pressEvent = False

    def poll(self):
        """Sample the button state once per loop tick with debounced edge detection."""
        now = time.ticks_ms()
        current = self.isPressed()
        if current != self.lastPressed:
            if time.ticks_diff(now, self.lastPressTime) >= self.debounceMs:
                self.lastPressed = current
                self.lastPressTime = now
                if current:
                    self._pressEvent = True
                    self.pressStartedMs = now
                    self.longPressHandled = False
                else:
                    self.longPressHandled = False

    def isPressed(self):
        """Return True while the pushbutton is physically pressed."""
        return self._picoButton.isPressed()

    def wasPressed(self):
        """Return True once per debounced press edge; consumes the pending edge."""
        if self._pressEvent:
            self._pressEvent = False
            return True
        return False

    def wasLongPressed(self, holdMs):
        """Return True once when the button has been continuously held for holdMs."""
        if self.lastPressed and not self.longPressHandled:
            if time.ticks_diff(time.ticks_ms(), self.pressStartedMs) >= holdMs:
                self.longPressHandled = True
                return True
        return False


class LEDStrip:
    """UML LEDStrip wrapper around PicoLibrary's LightStrip (NeoPixel ring)."""

    def __init__(
        self,
        pin=2,
        numLEDs=8,
        brightness=0.5,
        readyColor=GREEN,
        lowStockColor=YELLOW,
        outOfStockColor=RED,
    ):
        """Configure the LED strip and its inventory status colors."""
        self.numLEDs = numLEDs
        self.brightness = brightness
        self.readyColor = readyColor
        self.lowStockColor = lowStockColor
        self.outOfStockColor = outOfStockColor
        self.pixels = PicoLightStrip(
            pin=pin, name="StockRing", numleds=numLEDs, brightness=brightness
        )
        self._status = None

    def showReady(self):
        """Show solid green to indicate normal stock / ready status."""
        if self._status != "READY":
            self.pixels.setColor(self.readyColor)
            self._status = "READY"

    def showLowStock(self):
        """Show solid yellow to indicate low stock."""
        if self._status != "LOW":
            self.pixels.setColor(self.lowStockColor)
            self._status = "LOW"

    def showOutOfStock(self):
        """Show solid red to indicate out of stock or attention needed."""
        if self._status != "OUT":
            self.pixels.setColor(self.outOfStockColor)
            self._status = "OUT"

    def clear(self):
        """Turn off all LEDs on the ring."""
        if self._status != "OFF":
            self.pixels.off()
            self._status = "OFF"


class Buzzer:
    """UML Buzzer wrapper around PicoLibrary's PassiveBuzzer."""

    def __init__(
        self,
        pin=16,
        successFrequency=tones["C5"],
        errorFrequency=tones["A3"],
        durationMs=200,
    ):
        """Configure the passive buzzer and its success and error tones."""
        self.successFrequency = successFrequency
        self.errorFrequency = errorFrequency
        self.durationMs = durationMs
        self._buzzer = PassiveBuzzer(pin=pin, name="VendigoBuzzer")
        self.pwm = self._buzzer._buz

    def playSuccess(self):
        """Play a short two-note ascending chime for completed pickup."""
        self._buzzer.beep(self.successFrequency, 120)
        time.sleep_ms(30)
        self._buzzer.beep(tones["G5"], self.durationMs)

    def playError(self):
        """Play a low error tone (e.g., out-of-stock or exception)."""
        self._buzzer.beep(self.errorFrequency, self.durationMs)

    def stop(self):
        """Silence the buzzer."""
        self._buzzer.stop()


class ServoLock:
    """UML ServoLock wrapper around PicoLibrary's Servo."""

    def __init__(self, pin=9, lockedAngle=0, unlockedAngle=90):
        """Configure the drawer servo and its locked and unlocked angles."""
        self.lockedAngle = lockedAngle
        self.unlockedAngle = unlockedAngle
        self.commandedLocked = True
        self._servo = PicoServo(pin=pin, name="DrawerServo")
        self.pwm = self._servo._pwm

    def lock(self):
        """Move servo to the locked angle and mark latch commanded locked."""
        self._servo.setAngle(self.lockedAngle)
        self.commandedLocked = True

    def unlock(self):
        """Move servo to the unlocked angle and mark latch commanded unlocked."""
        self._servo.setAngle(self.unlockedAngle)
        self.commandedLocked = False

    def release(self):
        """Alias for unlock() matching the UML ServoLock operation."""
        self.unlock()


class Drawer:
    """One drawer interface: servo/switch in Wokwi, logical blue-button toggle on Pico."""

    def __init__(self, drawerId, servoLock, closedSwitch, settleMs=50, manualDemo=False):
        """Initialize drawer tracking for the servo or manual demo mode."""
        self.drawerId = drawerId
        self.servoLock = servoLock
        self.closedSwitch = closedSwitch
        self.manualDemo = manualDemo
        self.openedSinceUnlock = False
        self._settleMs = 40 if manualDemo else settleMs
        self._rawClosed = self.closedSwitch.isPressed()
        self._stableClosed = self._rawClosed
        self._lastChangeMs = time.ticks_ms()
        self._closed = True
        self._locked = True
        if not manualDemo and servoLock is None:
            raise ValueError("Servo mode requires a ServoLock")

    def unlock(self):
        """Reset the pickup cycle and release the drawer lock."""
        self.openedSinceUnlock = False
        if self.manualDemo:
            self._locked = False
        else:
            self.servoLock.unlock()
        return True

    def _sampleSwitch(self):
        """Sample and debounce the switch, updating the manual drawer state when applicable."""
        now = time.ticks_ms()
        reading = self.closedSwitch.isPressed()
        if reading != self._rawClosed:
            self._rawClosed = reading
            self._lastChangeMs = now
        if reading != self._stableClosed and time.ticks_diff(now, self._lastChangeMs) >= self._settleMs:
            self._stableClosed = reading
            if self.manualDemo and reading and not self._locked:
                self._closed = not self._closed
                if not self._closed:
                    self.openedSinceUnlock = True

    def isClosed(self):
        """Return whether the drawer is currently closed."""
        if self.manualDemo:
            return self._closed
        self._sampleSwitch()
        return self._stableClosed

    def update(self):
        """Refresh drawer state and track opening during pickup."""
        if self.manualDemo:
            self._sampleSwitch()
        elif not self.servoLock.commandedLocked and not self.isClosed():
            self.openedSinceUnlock = True

    def pickupCycleComplete(self):
        """Return whether the drawer has opened since unlocking and is now closed."""
        return self.openedSinceUnlock and self.isClosed()

    def lock(self):
        """Lock a closed drawer and return whether the lock command succeeded."""
        if not self.isClosed():
            return False
        if self.manualDemo:
            self._locked = True
            self.openedSinceUnlock = False
        else:
            self.servoLock.lock()
        return True

    def isSecured(self):
        """Return whether the drawer is both closed and marked locked."""
        locked = self._locked if self.manualDemo else self.servoLock.commandedLocked
        return self.isClosed() and locked
