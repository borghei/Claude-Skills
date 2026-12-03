def total(lines):
    return sum(l.price * l.qty for l in lines)
