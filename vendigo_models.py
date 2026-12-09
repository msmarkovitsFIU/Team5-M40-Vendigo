"""
vendigo_models.py
Stage 1 domain models for Vendigo: Product, Inventory, Order, and PaymentService.
Class and operation names align with the Vendigo complete UML class diagram.
"""


class Product:
    """Represents a vendable item assigned to a drawer."""

    def __init__(self, productId, name, lcdLabel, priceCents, stock, drawerId=1):
        """Initialize a product's identifiers, price, stock, and assigned drawer."""
        self.productId = productId
        self.name = name
        self.lcdLabel = lcdLabel
        self.priceCents = priceCents
        self.stock = stock
        self.reserved = 0
        self.drawerId = drawerId

    def availableQuantity(self):
        """Return non-reserved quantity available for purchase."""
        qty = self.stock - self.reserved
        return qty if qty > 0 else 0

    def isAvailable(self):
        """Return True when at least one unreserved unit is in stock."""
        return self.availableQuantity() > 0

    def reduceStock(self):
        """Decrement stock by exactly one if available; return True on success."""
        if self.availableQuantity() > 0:
            self.stock -= 1
            return True
        return False

    def reserve(self):
        """Reserve one unit for an advance order."""
        if self.availableQuantity() > 0:
            self.reserved += 1
            return True
        return False

    def releaseReservation(self):
        """Release one reserved unit without changing total stock."""
        if self.reserved > 0:
            self.reserved -= 1

    def collectReserved(self):
        """Finalize collection of one reserved unit."""
        if self.reserved > 0 and self.stock > 0:
            self.reserved -= 1
            self.stock -= 1
            return True
        return False

    def increaseStock(self, quantity):
        """Add restocked units to inventory."""
        if quantity > 0:
            self.stock += quantity


class Inventory:
    """Manages the catalog of products and low-stock threshold."""

    def __init__(self, lowStockThreshold=2):
        """Start an empty inventory with the given low-stock threshold."""
        self.products = []
        self.lowStockThreshold = lowStockThreshold

    def addProduct(self, product):
        """Append a product to the inventory list."""
        self.products.append(product)

    def getAvailableProducts(self):
        """Return products that currently have available stock."""
        return [p for p in self.products if p.isAvailable()]

    def findProduct(self, productId):
        """Find and return a product by productId, or None."""
        for product in self.products:
            if product.productId == productId:
                return product
        return None

    def purchaseProduct(self, productId):
        """Reduce stock by one for the given productId; return True if successful."""
        product = self.findProduct(productId)
        if product is None:
            return False
        return product.reduceStock()

    def reserveProduct(self, productId):
        """Reserve one unit of the requested product if available."""
        product = self.findProduct(productId)
        if product is None:
            return False
        return product.reserve()

    def releaseProduct(self, productId):
        """Release a reservation for the requested product if it exists."""
        product = self.findProduct(productId)
        if product is not None:
            product.releaseReservation()

    def collectReservedProduct(self, productId):
        """Collect one reserved unit of the requested product."""
        product = self.findProduct(productId)
        if product is None:
            return False
        return product.collectReserved()

    def restoreProduct(self, productId):
        """Restore one unit to the stock of an existing product."""
        product = self.findProduct(productId)
        if product is None:
            return False
        product.increaseStock(1)
        return True


class Order:
    """Tracks lifecycle flags for a single customer purchase."""

    def __init__(
        self,
        orderId,
        productId,
        amountCents,
        pickupLocation="Walk-up",
        purchaseType="walkup",
        cardId=None,
    ):
        """Initialize an order with its product, amount, and pickup details."""
        self.orderId = orderId
        self.productId = productId
        self.cardId = cardId
        self.amountCents = amountCents
        self.pickupLocation = pickupLocation
        self.purchaseType = purchaseType
        self.status = "CREATED"
        self.paymentId = None
        self.inventoryApplied = False
        self.reservationActive = False
        self.reversed = False

    def markPaid(self, paymentId):
        """Record the payment identifier and mark the order paid."""
        self.paymentId = paymentId
        self.status = "PAID"

    def markCollected(self):
        """Mark the order as collected after pickup."""
        self.status = "COLLECTED"

    def markCancelled(self):
        """Mark the order as cancelled."""
        self.status = "CANCELLED"

    def markException(self):
        """Mark the order as requiring exception handling."""
        self.status = "EXCEPTION"

    def markInventoryApplied(self):
        """Record that the inventory adjustment has been applied."""
        self.inventoryApplied = True

    def markAccessGranted(self):
        """Mark the order as having been granted drawer access."""
        self.status = "ACCESS_GRANTED"

    def markReversed(self):
        """Flag the order as reversed and update its status."""
        self.reversed = True
        self.status = "REVERSED"


class PaymentService:
    """
    Stage 1 simulated payment service (software-only approval).
    Replace charge() in Stage 2 with RFID CustomerAccount balance lookup and debit.
    """

    def __init__(self):
        """Initialize empty account and processed-order records."""
        self.accounts = []
        self.processedOrders = {}

    def findAccount(self, cardId):
        """Return the account for the given card ID, or None if not found."""
        for account in self.accounts:
            if account.cardId == cardId:
                return account
        return None

    def getBalance(self, cardId):
        """Return the account balance in cents, or None if the card is unknown."""
        account = self.findAccount(cardId)
        return account.balanceCents if account is not None else None

    def charge(self, cardId, amountCents, orderId):
        """
        Simulate payment approval once per orderId.
        In Stage 2, check CustomerAccount.canAfford(amountCents) and debit().
        """
        if orderId in self.processedOrders:
            return self.processedOrders[orderId]
        self.processedOrders[orderId] = "APPROVED"
        return "APPROVED"

    def refund(self, orderId):
        """Mark a known order as refunded and return whether it was found."""
        if orderId in self.processedOrders:
            self.processedOrders[orderId] = "REFUNDED"
            return True
        return False

    def lookupPayment(self, orderId):
        """Return the recorded payment status or UNKNOWN if absent."""
        return self.processedOrders.get(orderId, "UNKNOWN")
