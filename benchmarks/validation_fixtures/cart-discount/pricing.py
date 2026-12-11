def subtotal(lines):
    return sum(line.cents * line.quantity for line in lines)


def discount(amount, code):
    return amount // 10 if code.strip().upper() == "SAVE10" else 0
