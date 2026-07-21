"""A simple example module demonstrating basic arithmetic operations."""


Number = int | float


def add(a: Number, b: Number) -> Number:
    """Return the sum of two numbers.

    Args:
        a: The first number.
        b: The second number.

    Returns:
        The sum of a and b.
    """
    return a + b


if __name__ == "__main__":
    result = add(1, 2)
    print(f"1 + 2 = {result}")
