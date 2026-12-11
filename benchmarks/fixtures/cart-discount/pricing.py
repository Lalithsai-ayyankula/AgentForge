def subtotal(lines):
    return sum(line.cents * line.quantity for line in lines)
