"""
validators.py - Pre-load data quality checks. Same DataValidator pattern
as the customer/order/product pipeline.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import pandas as pd

from src.utils.logging_config import get_logger

logger = get_logger(__name__)


@dataclass
class ValidationResult:
    table_name: str
    row_count: int
    passed: bool
    issues: List[str] = field(default_factory=list)

    def as_dict(self) -> Dict[str, Any]:
        return {
            "table_name": self.table_name,
            "row_count": self.row_count,
            "passed": self.passed,
            "issues": self.issues,
        }


class DataValidator:
    def __init__(self, null_tolerance: float = 0.0):
        self.null_tolerance = null_tolerance
        self.validation_results: Dict[str, ValidationResult] = {}

    def validate_data_quality(
        self,
        data: pd.DataFrame,
        table_name: str,
        required_columns: List[str],
    ) -> ValidationResult:
        issues: List[str] = []
        row_count = len(data)

        missing_cols = set(required_columns) - set(data.columns)
        if missing_cols:
            issues.append(f"Missing required columns: {sorted(missing_cols)}")

        for col in required_columns:
            if col not in data.columns:
                continue
            null_frac = data[col].isna().mean() if row_count else 0.0
            if null_frac > self.null_tolerance:
                issues.append(
                    f"Column '{col}' has {null_frac:.1%} nulls "
                    f"(tolerance {self.null_tolerance:.1%})"
                )

        result = ValidationResult(
            table_name=table_name, row_count=row_count,
            passed=len(issues) == 0, issues=issues,
        )
        self.validation_results[table_name] = result
        log_fn = logger.info if result.passed else logger.warning
        log_fn("Validation %s for %s: %d rows, issues=%s",
               "PASSED" if result.passed else "FAILED", table_name, row_count, issues or "none")
        return result

    def report(self) -> Dict[str, Any]:
        return {name: r.as_dict() for name, r in self.validation_results.items()}

    def all_passed(self) -> bool:
        return all(r.passed for r in self.validation_results.values())
