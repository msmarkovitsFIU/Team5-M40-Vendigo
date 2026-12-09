"""
vendigo_machine.py
Stage 1 controller class (MobileVendingMachine) implementing the UML operations
and the Revised Shopping State Diagram transitions.
"""

import time
from vendigo_models import Order

# Top-level states (Overall State Diagram)
STATE_PARKED = "Parked and Available"
STATE_SHOPPING = "Shopping"

# Shopping substates (Diagram 2 - Revised Shopping State Detail)
SHOPPING_BROWSING = "0 - Browsing"
SHOPPING_AWAITING_CARD = "1 - Awaiting Card"
SHOPPING_CHECKING_PAYMENT = "2 - Checking Payment"
SHOPPING_DRAWER_RELEASED = "3 - Drawer Released"
SHOPPING_NEEDS_HELP = "4 - Needs Operator Help"
SHOPPING_DRAWER_OPEN = "5 - Drawer Open"
SHOPPING_THANK_YOU = "6 - Thank You"


def format_price_and_stock(price_cents, qty):
    """Format price and available stock cleanly for a 16-character LCD row."""
    dollars = price_cents // 100
    cents = price_cents % 100
    price_str = f"${dollars}.{cents:02d}"
    stock_str = f"Qty:{qty}"
    gap = 16 - len(price_str) - len(stock_str)
    if gap < 1:
        gap = 1
    return price_str + (" " * gap) + stock_str


class MobileVendingMachine:
    """Main Vendigo state machine coordinating Stage 1 shopping and pickup."""

    def __init__(
        self,
        inventory,
        paymentService,
        drawers,
        lcd,
        knob,
        button,
        ledStrip,
        buzzer,
        simulatePayment=True,
    ):
        """Connect the machine to its inventory, payment service, drawers, and controls."""
        self.inventory = inventory
        self.paymentService = paymentService
        self.rfidReader = None
        self._cardReady = False
        # In physical-demo mode, use the same reader setup as rfid_test.py.
        if not simulatePayment:
            from mfrc522 import MFRC522
            self.rfidReader = MFRC522(
                sck=6, mosi=7, miso=4, rst=22, cs=5, spi_id=0
            )
        # Physical demo: one manually operated drawer; GP15 toggles its logical state.
        self.drawers = drawers  # Drawer mode is configured by main.py
        self.webController = None       # Stage 3
        self.lcd = lcd
        self.knob = knob
        self.button = button
        self.ledStrip = ledStrip
        self.buzzer = buzzer
        self.movementController = None  # Stage 3
        self.navigationController = None  # Stage 3

        self.orders = {}
        self.state = STATE_PARKED
        self.shoppingState = None
        self.selectedIndex = 0
        self.pendingOrder = None
        self.requestedLocation = None

        now = time.ticks_ms()
        self.stateEnteredMs = now
        self.lastShoppingActivityMs = now

        # UML timing constants (ms)
        self.browseTimeoutMs = 30000
        self.checkoutTimeoutMs = 30000
        self.pickupTimeoutMs = 30000
        self.thankYouDurationMs = 2000
        self.finishHoldMs = 2000

        # True: automatic simulated approval; False: RFID presence triggers simulated approval
        self._simulatePayment = simulatePayment
        self._orderCounter = 0
        self._lastKnobValue = self.knob.readValue()
        self._parkedKnobValue = self._lastKnobValue
        self._statusMessage = None
        self._statusUntilMs = 0
        self._waitingDrawerMessageShown = False

        # Ensure all servo latches start in the locked position
        for drawer in self.drawers:
            if simulatePayment:
                drawer.servoLock.lock()
            else:
                drawer.lock()

        self.updateDisplay()
        self.updateLEDStatus()

    def _getSelectedProduct(self):
        """Return the selected product, or None if inventory is empty."""
        if not self.inventory.products:
            return None
        if self.selectedIndex < 0 or self.selectedIndex >= len(self.inventory.products):
            self.selectedIndex = 0
        return self.inventory.products[self.selectedIndex]

    def _getDrawerForProduct(self, product):
        """Find the product's assigned drawer, falling back to the first available drawer."""
        if product is not None:
            for drawer in self.drawers:
                if drawer.drawerId == product.drawerId:
                    return drawer
        return self.drawers[0] if self.drawers else None

    def _getActiveDrawer(self):
        """Return the drawer for the pending order or current selection."""
        if self.pendingOrder is not None:
            product = self.inventory.findProduct(self.pendingOrder.productId)
            return self._getDrawerForProduct(product)
        return self._getDrawerForProduct(self._getSelectedProduct())

    def _showTemporaryStatus(self, line1, line2, durationMs=1200):
        """Display a two-line message and record when it should expire."""
        self._statusMessage = (line1, line2)
        self._statusUntilMs = time.ticks_add(time.ticks_ms(), durationMs)
        self.lcd.displayLine1(line1)
        self.lcd.displayLine2(line2)

    def _clearTemporaryStatusIfExpired(self):
        """Restore the regular display when the temporary message expires."""
        if self._statusMessage is not None:
            if time.ticks_diff(time.ticks_ms(), self._statusUntilMs) >= 0:
                self._statusMessage = None
                self.updateDisplay()

    def _knobIndexFromAdc(self, raw_value):
        """Map the knob's ADC reading to a product index."""
        count = len(self.inventory.products)
        if count <= 1:
            return 0
        span = (self.knob.maxValue - self.knob.minValue) + 1
        bucket = span // count
        candidate = (raw_value - self.knob.minValue) // bucket
        if candidate < 0:
            candidate = 0
        elif candidate >= count:
            candidate = count - 1

        # Apply small boundary hysteresis for adjacent bucket transitions
        if abs(candidate - self.selectedIndex) == 1:
            margin = min(1024, bucket // 6)
            boundary = self.knob.minValue + max(self.selectedIndex, candidate) * bucket
            if abs(raw_value - boundary) < margin and 0 < raw_value < self.knob.maxValue:
                return self.selectedIndex
        return candidate

    def setState(self, state):
        """Set a new machine state and record when it was entered."""
        if self.state != state:
            self.state = state
            self.stateEnteredMs = time.ticks_ms()
            print(f"[STATE] -> {self.state}")

    def setShoppingState(self, shoppingState):
        """Set a new shopping state, reset its timer, and clear temporary status."""
        if self.shoppingState != shoppingState:
            self.shoppingState = shoppingState
            self.stateEnteredMs = time.ticks_ms()
            self._statusMessage = None
            print(f"[SHOPPING] -> {self.shoppingState}")

    def allDrawersSecured(self):
        """Return whether all drawers are secured."""
        for drawer in self.drawers:
            if not drawer.isSecured():
                return False
        return True

    def canMove(self):
        """Stage 3 stub: movement allowed only when parked/driving with drawers secured."""
        return self.state != STATE_SHOPPING and self.allDrawersSecured()

    def stopMoving(self):
        """Stage 3 stub: no drive motors in Stage 1."""
        pass

    def startShopping(self):
        """Transition from Parked and Available into Shopping (0 - Browsing)."""
        if not self.allDrawersSecured():
            return False
        self.setState(STATE_SHOPPING)
        self.setShoppingState(SHOPPING_BROWSING)
        self.lastShoppingActivityMs = time.ticks_ms()
        self.selectProduct()
        self.updateDisplay()
        self.updateLEDStatus()
        return True

    def canFinishShopping(self):
        """Finish allowed only while Browsing with no pending order and drawers secured."""
        return (
            self.state == STATE_SHOPPING
            and self.shoppingState == SHOPPING_BROWSING
            and self.pendingOrder is None
            and self.allDrawersSecured()
        )

    def finishShopping(self):
        """Return from Shopping to Parked and Available when safe."""
        if not self.canFinishShopping():
            return False
        self.shoppingState = None
        self._statusMessage = None
        self._parkedKnobValue = self.knob.readValue()
        self.setState(STATE_PARKED)
        self.updateDisplay()
        self.updateLEDStatus()
        return True

    def selectProduct(self):
        """Map the current knob reading to selectedIndex and return True if changed."""
        raw_value = self.knob.readValue()
        new_index = self._knobIndexFromAdc(raw_value)
        self._lastKnobValue = raw_value
        if new_index != self.selectedIndex:
            self.selectedIndex = new_index
            return True
        return False

    def browseProducts(self):
        """Poll the knob while Browsing and update LCD/LED when selection changes."""
        if self.selectProduct():
            self._statusMessage = None
            self.lastShoppingActivityMs = time.ticks_ms()
            self.updateDisplay()
            self.updateLEDStatus()

    def confirmPurchase(self):
        """Start one purchase for the selected product if in Browsing and in stock."""
        if self.shoppingState != SHOPPING_BROWSING or self.pendingOrder is not None:
            return

        product = self._getSelectedProduct()
        if product is None or not product.isAvailable():
            self.buzzer.playError()
            label = product.lcdLabel if product is not None else "Item"
            self._showTemporaryStatus(label, "Out of stock!", durationMs=1200)
            print(f"[INFO] Purchase blocked: {label} is out of stock")
            return

        self._orderCounter += 1
        order_id = f"ORD-{self._orderCounter:04d}"
        order = Order(
            orderId=order_id,
            productId=product.productId,
            amountCents=product.priceCents,
            pickupLocation="Walk-up",
            purchaseType="walkup",
        )
        self.pendingOrder = order
        self.orders[order_id] = order
        self.setShoppingState(SHOPPING_AWAITING_CARD)

        if self._simulatePayment:
            # Original Wokwi mode: no physical card required.
            self.processCardTap("STAGE1-SIM")
        else:
            # Require an empty reader before accepting a new tap.
            self._cardReady = False
            self.updateDisplay()

    def processCardTap(self, cardId):
        """Verify payment, reduce stock once, and unlock the product's drawer."""
        if self.shoppingState != SHOPPING_AWAITING_CARD or self.pendingOrder is None:
            return

        order = self.pendingOrder
        order.cardId = cardId
        self.setShoppingState(SHOPPING_CHECKING_PAYMENT)

        result = self.paymentService.charge(cardId, order.amountCents, order.orderId)
        if result != "APPROVED":
            self.buzzer.playError()
            order.markCancelled()
            self.pendingOrder = None
            self.setShoppingState(SHOPPING_BROWSING)
            self._showTemporaryStatus("Payment declined", "Try again", durationMs=1500)
            return

        if not order.inventoryApplied:
            if not self.inventory.purchaseProduct(order.productId):
                order.markException()
                self.buzzer.playError()
                self.setShoppingState(SHOPPING_NEEDS_HELP)
                self.updateDisplay()
                self.updateLEDStatus()
                return
            order.markInventoryApplied()

        order.markPaid(f"PAY-{order.orderId}")
        drawer = self._getActiveDrawer()
        if drawer is None:
            order.markException()
            self.buzzer.playError()
            self.setShoppingState(SHOPPING_NEEDS_HELP)
            self.updateDisplay()
            self.updateLEDStatus()
            return

        drawer.unlock()
        order.markAccessGranted()
        self.setShoppingState(SHOPPING_DRAWER_RELEASED)
        self.updateDisplay()
        self.updateLEDStatus()
        print(f"[ORDER] {order.orderId} approved for {order.productId}; drawer {drawer.drawerId} unlocked")
        if not self._simulatePayment:
            self.buzzer.playSuccess()

    def completePickup(self):
        """Finish pickup after the drawer closes and relocks."""
        if self.pendingOrder is None:
            return

        self.pendingOrder.markCollected()
        print(f"[ORDER] {self.pendingOrder.orderId} collected; drawer relocked")

        product = self.inventory.findProduct(self.pendingOrder.productId)
        if product is not None:
            self.lcd.displayLine1(product.lcdLabel)
            self.lcd.displayLine2(f"{product.availableQuantity()} left")
            time.sleep_ms(1500)

        self.pendingOrder = None
        MobileVendingMachine.setShoppingState(self, SHOPPING_THANK_YOU)
        self.updateDisplay()
        self.buzzer.playSuccess()

    def cancelPurchase(self):
        """Cancel an unpaid pending order and return to Browsing."""
        if self.pendingOrder is not None and not self.pendingOrder.inventoryApplied:
            self.pendingOrder.markCancelled()
            self.pendingOrder = None
        self.setShoppingState(SHOPPING_BROWSING)
        self.lastShoppingActivityMs = time.ticks_ms()
        self.updateDisplay()
        self.updateLEDStatus()

    def resolveException(self, outcome):
        """Reconcile an exception once all drawers are closed and locked."""
        if not self.allDrawersSecured():
            return False
        if self.pendingOrder is not None:
            if outcome == "reversed":
                self.inventory.restoreProduct(self.pendingOrder.productId)
                self.paymentService.refund(self.pendingOrder.orderId)
                self.pendingOrder.markReversed()
            else:
                self.pendingOrder.markCollected()
            self.pendingOrder = None
        self.setShoppingState(SHOPPING_BROWSING)
        self.lastShoppingActivityMs = time.ticks_ms()
        self.updateDisplay()
        self.updateLEDStatus()
        return True

    def handleShoppingTimeout(self):
        """Enforce Diagram 2 browsing and pickup timeouts."""
        now = time.ticks_ms()
        if self.shoppingState == SHOPPING_BROWSING:
            if time.ticks_diff(now, self.lastShoppingActivityMs) >= self.browseTimeoutMs:
                if self.canFinishShopping():
                    print("[INFO] Browse timeout -> returning to Parked")
                    self.finishShopping()
        elif self.shoppingState in (SHOPPING_DRAWER_RELEASED, SHOPPING_DRAWER_OPEN):
            if time.ticks_diff(now, self.stateEnteredMs) >= self.pickupTimeoutMs:
                print("[WARN] Pickup timeout -> Needs Operator Help")
                self.buzzer.playError()
                if self.pendingOrder is not None:
                    self.pendingOrder.markException()
                self.setShoppingState(SHOPPING_NEEDS_HELP)
                self.updateDisplay()
                self.updateLEDStatus()

    def updateDisplay(self):
        """Refresh the 16x2 LCD for the current state or active temporary notice."""
        if self._statusMessage is not None:
            self.lcd.displayLine1(self._statusMessage[0])
            self.lcd.displayLine2(self._statusMessage[1])
            return

        if self.state == STATE_PARKED:
            if not self.allDrawersSecured():
                self.lcd.displayLine1("Hold Drawer Btn")
                self.lcd.displayLine2("Ctrl+Click Drw" if self._simulatePayment else "Blue = closed")
            else:
                self.lcd.displayLine1("Vendigo Ready" if self._simulatePayment else "   Welcome to")
                self.lcd.displayLine2("Turn knob" if self._simulatePayment else "    VENDIGO!")
            return

        if self.shoppingState == SHOPPING_BROWSING:
            product = self._getSelectedProduct()
            if product is None:
                self.lcd.displayLine1("No Products")
                self.lcd.displayLine2("")
            else:
                self.lcd.displayLine1(product.lcdLabel)
                self.lcd.displayLine2(
                    format_price_and_stock(product.priceCents, product.availableQuantity())
                )
        elif self.shoppingState == SHOPPING_AWAITING_CARD:
            amount = self.pendingOrder.amountCents if self.pendingOrder else 0
            self.lcd.displayLine1(f"Pay ${amount // 100}.{amount % 100:02d}")
            self.lcd.displayLine2("Tap your card")
        elif self.shoppingState == SHOPPING_DRAWER_RELEASED:
            self.lcd.displayLine1("Payment approved")
            self.lcd.displayLine2("Collect item" if self._simulatePayment else "Blue: open")
        elif self.shoppingState == SHOPPING_DRAWER_OPEN:
            self.lcd.displayLine1("Drawer Open")
            self.lcd.displayLine2("Close drawer" if self._simulatePayment else "Blue: close")
        elif self.shoppingState == SHOPPING_THANK_YOU:
            self.lcd.displayLine1("Thank you!")
            self.lcd.displayLine2("Pickup complete")
        elif self.shoppingState == SHOPPING_NEEDS_HELP:
            self.lcd.displayLine1("Needs Help")
            self.lcd.displayLine2("Close+Hold 2s" if self._simulatePayment else "Close+Green 2s")

    def updateLEDStatus(self):
        """Update the NeoPixel ring to show stock status or fault attention."""
        if self.state == STATE_PARKED:
            if self.allDrawersSecured():
                self.ledStrip.showReady()
            else:
                self.ledStrip.showOutOfStock()
            return

        if self.shoppingState == SHOPPING_NEEDS_HELP:
            self.ledStrip.showOutOfStock()
            return

        product = self._getSelectedProduct()
        if product is None or not product.isAvailable():
            self.ledStrip.showOutOfStock()
        elif product.availableQuantity() <= self.inventory.lowStockThreshold:
            self.ledStrip.showLowStock()
        else:
            self.ledStrip.showReady()

    def update(self):
        """Run one non-blocking iteration of the Vendigo state machine."""
        self.button.poll()
        for drawer in self.drawers:
            drawer.update()

        if self.state == STATE_PARKED:
            if not self.allDrawersSecured():
                self.button.wasPressed()  # Discard confirm presses until drawer closed
                self._parkedKnobValue = self.knob.readValue()
                if not self._waitingDrawerMessageShown:
                    self._waitingDrawerMessageShown = True
                    self.updateDisplay()
                    self.updateLEDStatus()
                return

            if self._waitingDrawerMessageShown:
                self._waitingDrawerMessageShown = False
                self._parkedKnobValue = self.knob.readValue()
                self.updateDisplay()
                self.updateLEDStatus()

            knob_moved = abs(self.knob.readValue() - self._parkedKnobValue) > 1500
            if knob_moved or self.button.wasPressed():
                self.startShopping()
            return

        if self.state == STATE_SHOPPING:
            if self.shoppingState == SHOPPING_BROWSING:
                self._clearTemporaryStatusIfExpired()
                self.browseProducts()
                if self.button.wasPressed():
                    self.lastShoppingActivityMs = time.ticks_ms()
                    self.confirmPurchase()
                else:
                    self.handleShoppingTimeout()

            elif self.shoppingState == SHOPPING_AWAITING_CARD:
                self.button.wasPressed()  # Ignore extra confirmation presses
                if not self.allDrawersSecured():
                    self.cancelPurchase()
                    self._showTemporaryStatus("Order cancelled", "Close drawer")
                elif time.ticks_diff(time.ticks_ms(), self.stateEnteredMs) >= self.checkoutTimeoutMs:
                    self.cancelPurchase()
                    self._showTemporaryStatus("Payment timeout", "Try again")
                elif self.rfidReader is not None:
                    status, tag_type = self.rfidReader.request(self.rfidReader.REQIDL)
                    if status != self.rfidReader.OK:
                        self._cardReady = True
                    elif self._cardReady:
                        self._cardReady = False
                        print("[RFID] Card detected; demo payment requested")
                        # Actual RFID presence triggers the existing simulated
                        # payment account. No real money or card UID validation.
                        self.processCardTap("STAGE1-SIM")

            elif self.shoppingState == SHOPPING_DRAWER_RELEASED:
                self.button.wasPressed()  # Ignore Confirm while pickup is pending
                drawer = self._getActiveDrawer()
                if drawer is not None and drawer.openedSinceUnlock:
                    self.setShoppingState(SHOPPING_DRAWER_OPEN)
                    self.updateDisplay()
                else:
                    self.handleShoppingTimeout()

            elif self.shoppingState == SHOPPING_DRAWER_OPEN:
                self.button.wasPressed()  # Ignore Confirm while pickup is pending
                drawer = self._getActiveDrawer()
                if drawer is not None and drawer.pickupCycleComplete():
                    if drawer.lock():
                        self.completePickup()
                    else:
                        self.buzzer.playError()
                        if self.pendingOrder is not None:
                            self.pendingOrder.markException()
                        self.setShoppingState(SHOPPING_NEEDS_HELP)
                        self.updateDisplay()
                        self.updateLEDStatus()
                else:
                    self.handleShoppingTimeout()

            elif self.shoppingState == SHOPPING_THANK_YOU:
                self.button.wasPressed()  # Ignore Confirm during Thank You message
                if time.ticks_diff(time.ticks_ms(), self.stateEnteredMs) >= self.thankYouDurationMs:
                    self.setShoppingState(SHOPPING_BROWSING)
                    self.finishShopping()

            elif self.shoppingState == SHOPPING_NEEDS_HELP:
                self.button.wasPressed()
                for drawer in self.drawers:
                    if drawer.isClosed() and not drawer.isSecured():
                        drawer.lock()
                if self.allDrawersSecured() and self.button.wasLongPressed(self.finishHoldMs):
                    self.resolveException("resolved")

    def saveState(self):
        """Stage 2/3 placeholder for persisting inventory/order state."""
        pass

    def restoreState(self):
        """Stage 2/3 placeholder for restoring inventory/order state."""
        pass

