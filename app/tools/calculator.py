"""Calculator tool for basic arithmetic operations."""

from __future__ import annotations


SUPPORTED_OPERATIONS = ("add", "subtract", "multiply", "divide", "power", "modulo")


def calculator(a: float, b: float, operation: str) -> float:
    """Perform a supported arithmetic operation on two numbers.

    Supported operations: add, subtract, multiply, divide, power, modulo.
    """
    if not isinstance(a, (int, float)):
        raise ValueError(f"'a' must be a number, got {type(a).__name__}.")
    if not isinstance(b, (int, float)):
        raise ValueError(f"'b' must be a number, got {type(b).__name__}.")
    if not isinstance(operation, str):
        raise ValueError("'operation' must be a string.")

    op = operation.strip().lower()

    if op == "add":
        return a + b
    if op == "subtract":
        return a - b
    if op == "multiply":
        return a * b
    if op == "divide":
        if b == 0:
            raise ValueError("Division by zero is not allowed.")
        return a / b
    if op == "power":
        return a ** b
    if op == "modulo":
        if b == 0:
            raise ValueError("Modulo by zero is not allowed.")
        return a % b

    raise ValueError(
        f"Unsupported operation '{operation}'. "
        f"Supported: {', '.join(SUPPORTED_OPERATIONS)}."
    )
