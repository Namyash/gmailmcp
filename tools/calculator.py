"""Calculator tool for basic arithmetic operations."""

from __future__ import annotations


def calculator(a: float, b: float, operation: str) -> float:
    """Perform a supported arithmetic operation."""
    if operation == "add":
        return a + b
    if operation == "multiply":
        return a * b
    raise ValueError("Unsupported operation. Use 'add' or 'multiply'.")
