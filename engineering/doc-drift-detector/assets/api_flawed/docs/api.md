# Payments API

### `charge(amount, currency)`

- `amount` (int): minor units
- `currency` (str): ISO code

### `refund(charge_id, reasons)`

- `charge_id` (str): the charge to refund
- `reasons` (str): free text

### `capture(charge_id)`

- `charge_id` (str): capture a held charge
