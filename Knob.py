"""
Knob.py
Vendigo browsing knob (rotary potentiometer) for the Raspberry Pi Pico 2 W.

Built on top of the professor's unmodified PicoLibrary Sensors.AnalogSensor,
so no PicoLibrary file needs to change.

Wokwi Stage 1 wiring (see diagram.json):
    pot1:SIG -> GP26 (ADC0)
    pot1:VCC -> 3V3
    pot1:GND -> GND

Usage:
    from Knob import Knob
    knob = Knob(pin=26)
    raw = knob.readValue()            # 0..65535, smoothed and clamped
    idx = knob.readIndex(4)           # 0..3, which of 4 products is selected
    pct = knob.readPercent()          # 0..100

Note: the potentiometer is provisional for the physical Freenove build. If it
is swapped for a rotary encoder later, only this file (and selectProduct() in
vendigo_machine.py) needs to change.
"""

from Sensors import AnalogSensor

# Pico ADC pins usable from MicroPython (GP26, GP27, GP28)
_ADC_PINS = (26, 27, 28)


class Knob:
    """UML Knob: reads the browsing potentiometer through an ADC pin."""

    def __init__(self, pin=26, minValue=0, maxValue=65535, samples=4, name="Knob"):
        """Configure the ADC pin, input range, and sample count for the selection knob."""
        if pin not in _ADC_PINS:
            raise ValueError("Knob must be connected to an ADC pin (GP26, GP27 or GP28)")
        if maxValue <= minValue:
            raise ValueError("Knob maxValue must be greater than minValue")

        self.pin = pin
        self.name = name
        self.minValue = minValue
        self.maxValue = maxValue
        self.samples = samples if samples > 0 else 1

        # Reuse the PicoLibrary AnalogSensor for the actual ADC access
        self._sensor = AnalogSensor(pin=pin, name=name)
        self.adc = self._sensor._pinio

    def readRaw(self):
        """Return one unsmoothed 16-bit ADC reading (0..65535)."""
        return self._sensor.rawValue()

    def readValue(self):
        """
        Return the knob position as a 16-bit value clamped to [minValue, maxValue].
        Several quick readings are averaged to reduce ADC jitter; this does not
        sleep, so it is safe to call every loop tick.
        """
        total = 0
        for _ in range(self.samples):
            total += self._sensor.rawValue()
        value = total // self.samples

        if value < self.minValue:
            return self.minValue
        if value > self.maxValue:
            return self.maxValue
        return value

    def readPercent(self):
        """Return the knob position as 0..100."""
        span = self.maxValue - self.minValue
        return ((self.readValue() - self.minValue) * 100) // span

    def readIndex(self, count):
        """
        Map the knob position to an index 0..count-1 by splitting the range
        into equal sections (e.g. count=4 for four products).
        """
        if count <= 1:
            return 0
        span = (self.maxValue - self.minValue) + 1
        index = ((self.readValue() - self.minValue) * count) // span
        if index < 0:
            return 0
        if index >= count:
            return count - 1
        return index


# Test code: run Knob.py directly in Wokwi and turn the potentiometer
if __name__ == "__main__":
    import time
    from Log import Log, WARN

    Log.level = WARN
    knob = Knob(pin=26)
    print("Turn the knob. Ctrl+C to stop.")
    try:
        while True:
            print(f"raw={knob.readValue():5d}  percent={knob.readPercent():3d}%  product={knob.readIndex(4)}")
            time.sleep(0.5)
    except KeyboardInterrupt:
        print("Knob test finished")
