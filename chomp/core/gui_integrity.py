"""Pure GUI comparison helpers; no hardware access."""
from decimal import Decimal, InvalidOperation
NUMERIC = {"channel", "rx_hz", "tx_hz", "rx_mhz", "tx_mhz", "offset_hz"}
def inventory_sort_key(field, value):
    text = str(value)
    if field in NUMERIC:
        try:
            number = Decimal(text)
            if number.is_finite():
                return (0, number)
        except InvalidOperation:
            pass
    return (1, text.casefold())

def verify_adoption(authorized_working, current_working, expected, actual):
    if authorized_working != current_working:
        raise ValueError("Working state changed after authorization")
    if len(expected) != 188416 or expected != actual:
        raise ValueError("Readback differs from authorized image")
