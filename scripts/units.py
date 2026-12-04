#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Dimensional Exact-Decimal Quantity Engine (units.py) — L0 Pure Python Stdlib.

Provides:
  - Strict `to_decimal()` accepting only valid thousands-separator grouping (`1,234.56`),
    rejecting malformed comma strings like `'1,5'` or `'1,2,3'`.
  - `Qty(Decimal, unit, dim)` value object with `UnitMismatchError` dimensional guard.
  - Declarative unit conversion registry (`UNIT_CONVERSIONS`, `register_unit_conversion`).
"""
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from typing import Any


class UnitMismatchError(ValueError):
    """Raised when attempting illegal arithmetic across incompatible dimensions or units."""


_VALID_COMMA_NUM_RE = re.compile(r"^[+-]?\d{1,3}(?:,\d{3})+(?:\.\d+)?$")

# Dimension -> {unit_symbol: factor_to_base_unit_as_Decimal}
UNIT_CONVERSIONS: dict[str, dict[str, Decimal]] = {
    "mass": {
        "mg": Decimal("0.000001"),
        "g": Decimal("0.001"),
        "kg": Decimal("1"),
        "t": Decimal("1000"),
        "ton": Decimal("1000"),
        "tonne": Decimal("1000"),
        "吨": Decimal("1000"),
    },
    "energy": {
        "Wh": Decimal("0.001"),
        "kWh": Decimal("1"),
        "度": Decimal("1"),
        "MWh": Decimal("1000"),
        "GWh": Decimal("1000000"),
    },
    "currency_cny": {
        "分": Decimal("0.01"),
        "元": Decimal("1"),
        "CNY": Decimal("1"),
        "RMB": Decimal("1"),
        "千元": Decimal("1000"),
        "万元": Decimal("10000"),
        "亿元": Decimal("100000000"),
    },
    "currency_usd": {
        "USD": Decimal("1"),
        "$": Decimal("1"),
        "kUSD": Decimal("1000"),
        "MUSD": Decimal("1000000"),
    },
    "volume": {
        "mL": Decimal("0.001"),
        "L": Decimal("1"),
        "升": Decimal("1"),
        "m3": Decimal("1000"),
        "立方米": Decimal("1000"),
    },
    "co2e": {
        "gCO2e": Decimal("0.001"),
        "kgCO2e": Decimal("1"),
        "tCO2e": Decimal("1000"),
        "MtCO2e": Decimal("1000000000"),
    },
    "ratio": {
        "ratio": Decimal("1"),
        "%": Decimal("0.01"),
        "pct": Decimal("0.01"),
        "bps": Decimal("0.0001"),
        "ppm": Decimal("0.000001"),
    },
    "count": {
        "unit": Decimal("1"),
        "个": Decimal("1"),
        "台": Decimal("1"),
        "件": Decimal("1"),
        "条": Decimal("1"),
        "万台": Decimal("10000"),
        "万件": Decimal("10000"),
    },
}

_UNIT_TO_DIM: dict[str, str] = {
    unit: dim for dim, u_map in UNIT_CONVERSIONS.items() for unit in u_map
}


def register_unit_conversion(dim: str, unit: str, factor_to_base: Decimal | int | float | str) -> None:
    """Register or override a declarative unit conversion factor."""
    UNIT_CONVERSIONS.setdefault(dim, {})[unit] = Decimal(str(factor_to_base))
    _UNIT_TO_DIM[unit] = dim


def to_decimal(val: Decimal | int | float | str) -> Decimal:
    """Convert scalar to exact Decimal cleanly.

    Accepts valid thousands-separator grouping (`\\d{1,3}(?:,\\d{3})+`),
    rejecting malformed comma strings such as `'1,5'` or `'1,2,3'`.
    """
    if isinstance(val, Decimal):
        if not val.is_finite():
            raise ValueError(f"Non-finite Decimal value: {val!r}")
        return val
    if isinstance(val, bool):
        raise ValueError("Boolean cannot be converted to Decimal quantity")
    if isinstance(val, int):
        return Decimal(val)
    s = str(val).strip()
    if "," in s:
        if not _VALID_COMMA_NUM_RE.match(s):
            raise ValueError(f"Invalid thousands-separator format in Decimal value: {val!r}")
        s = s.replace(",", "")
    try:
        d = Decimal(s)
    except InvalidOperation as exc:
        raise ValueError(f"Cannot convert {val!r} to Decimal") from exc
    if not d.is_finite():
        raise ValueError(f"Non-finite Decimal value: {val!r}")
    return d


class Qty:
    """Dimensional exact-Decimal value object preventing cross-dimension addition/subtraction."""

    __slots__ = ("value", "unit", "dim")

    def __init__(self, value: Decimal | int | float | str, unit: str, dim: str | None = None) -> None:
        self.value: Decimal = to_decimal(value)
        self.unit: str = str(unit).strip()
        if not self.unit:
            raise ValueError("Qty requires a non-empty unit")
        inferred = _UNIT_TO_DIM.get(self.unit)
        if dim is not None:
            if inferred is not None and inferred != dim:
                raise UnitMismatchError(f"Unit {self.unit!r} belongs to dim {inferred!r}, not {dim!r}")
            self.dim: str = dim
        elif inferred is not None:
            self.dim = inferred
        else:
            self.dim = f"custom:{self.unit}"

    def to(self, target_unit: str) -> "Qty":
        """Convert to another unit within the same dimension family."""
        target = str(target_unit).strip()
        if target == self.unit:
            return Qty(self.value, self.unit, self.dim)
        u_map = UNIT_CONVERSIONS.get(self.dim)
        if not u_map or self.unit not in u_map or target not in u_map:
            raise UnitMismatchError(
                f"Cannot convert Qty({self.value} {self.unit}, dim={self.dim}) to {target!r}"
            )
        base_val = self.value * u_map[self.unit]
        converted = base_val / u_map[target]
        return Qty(converted, target, self.dim)

    def _align_other(self, other: Any) -> "Qty":
        if not isinstance(other, Qty):
            raise UnitMismatchError(f"Cannot combine Qty({self.unit}) with non-Qty {type(other).__name__}")
        if self.dim != other.dim:
            raise UnitMismatchError(
                f"Dimension mismatch: cannot combine {self.unit} (dim={self.dim}) with {other.unit} (dim={other.dim})"
            )
        return other.to(self.unit)

    def __add__(self, other: Any) -> "Qty":
        aligned = self._align_other(other)
        return Qty(self.value + aligned.value, self.unit, self.dim)

    def __sub__(self, other: Any) -> "Qty":
        aligned = self._align_other(other)
        return Qty(self.value - aligned.value, self.unit, self.dim)

    def __neg__(self) -> "Qty":
        return Qty(-self.value, self.unit, self.dim)

    def __mul__(self, scalar: Decimal | int | float) -> "Qty":
        if isinstance(scalar, Qty):
            raise UnitMismatchError("Direct Qty * Qty multiplication requires explicit compound dimension")
        return Qty(self.value * to_decimal(scalar), self.unit, self.dim)

    def __rmul__(self, scalar: Decimal | int | float) -> "Qty":
        return self.__mul__(scalar)

    def __truediv__(self, other: Any) -> "Qty | Decimal":
        if isinstance(other, Qty):
            aligned = self._align_other(other)
            if aligned.value == 0:
                raise ZeroDivisionError("Division by zero Qty")
            return self.value / aligned.value
        divisor = to_decimal(other)
        if divisor == 0:
            raise ZeroDivisionError("Division by zero")
        return Qty(self.value / divisor, self.unit, self.dim)

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Qty) or self.dim != other.dim:
            return False
        return self.value == other.to(self.unit).value

    def __lt__(self, other: "Qty") -> bool:
        return self.value < self._align_other(other).value

    def __le__(self, other: "Qty") -> bool:
        return self.value <= self._align_other(other).value

    def __gt__(self, other: "Qty") -> bool:
        return self.value > self._align_other(other).value

    def __ge__(self, other: "Qty") -> bool:
        return self.value >= self._align_other(other).value

    def __repr__(self) -> str:
        return f"Qty({self.value!s}, {self.unit!r}, dim={self.dim!r})"

    def __str__(self) -> str:
        return f"{self.value} {self.unit}"
