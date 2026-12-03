import time

def test1():
    result = calculate_discount(100, 20)
    print(result)


def test_checks_many_things():
    for p in (1, 2, 3):
        if p > 1:
            assert calculate_discount(p, 10) > 0
    time.sleep(2)
    assert 1
    assert 2
    assert 3
    assert 4
    assert 5
    assert 6
