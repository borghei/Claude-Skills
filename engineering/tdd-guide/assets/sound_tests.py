def test_applies_discount_to_valid_price():
    assert calculate_discount(100, 20) == 80.0


def test_rejects_negative_price():
    with pytest.raises(ValueError):
        calculate_discount(-1, 10)


def test_rejects_discount_over_100_percent():
    with pytest.raises(ValueError):
        calculate_discount(100, 120)
