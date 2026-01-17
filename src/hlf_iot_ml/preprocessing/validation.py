"""
Data validation utilities for HLF-IoT experiments.

Ensures data quality and completeness before model training.
"""

import logging
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)

# Required columns for ML pipeline
REQUIRED_FEATURES = [
    "MaxMessageCount",
    "BatchTimeout",
    "Workers",
    "SensorCount",
    "EmissionRate",
]

REQUIRED_TARGETS = [
    "TPS_Committed",
    "Latency_Avg_s",
]

OPTIONAL_TARGETS = [
    "J_tx_Incremental",
    "J_tx_Total",
]

REGIME_COLUMNS = [
    "Success_Rate",
    "Latency_P99_ms",
]


def check_required_columns(
    df: pd.DataFrame,
    required: List[str],
    raise_error: bool = True,
) -> Tuple[bool, List[str]]:
    """
    Check if DataFrame contains required columns.
    
    Args:
        df: DataFrame to check
        required: List of required column names
        raise_error: Whether to raise ValueError if columns missing
        
    Returns:
        Tuple of (all_present, missing_columns)
    """
    missing = [col for col in required if col not in df.columns]
    all_present = len(missing) == 0
    
    if not all_present:
        msg = f"Missing required columns: {missing}"
        if raise_error:
            raise ValueError(msg)
        logger.warning(msg)
    
    return all_present, missing


def validate_dataset(
    df: pd.DataFrame,
    check_features: bool = True,
    check_targets: bool = True,
    check_regime: bool = True,
    min_rows: int = 10,
) -> Dict[str, any]:
    """
    Comprehensive dataset validation.
    
    Args:
        df: DataFrame to validate
        check_features: Validate feature columns
        check_targets: Validate target columns
        check_regime: Validate regime classification columns
        min_rows: Minimum required rows
        
    Returns:
        Dictionary with validation results
    """
    results = {
        "valid": True,
        "n_rows": len(df),
        "n_columns": len(df.columns),
        "warnings": [],
        "errors": [],
    }
    
    # Check minimum rows
    if len(df) < min_rows:
        results["errors"].append(f"Insufficient data: {len(df)} rows (minimum: {min_rows})")
        results["valid"] = False
    
    # Check features
    if check_features:
        present, missing = check_required_columns(df, REQUIRED_FEATURES, raise_error=False)
        results["features_present"] = present
        results["features_missing"] = missing
        if not present:
            results["errors"].append(f"Missing features: {missing}")
            results["valid"] = False
    
    # Check targets
    if check_targets:
        present, missing = check_required_columns(df, REQUIRED_TARGETS, raise_error=False)
        results["targets_present"] = present
        results["targets_missing"] = missing
        if not present:
            results["errors"].append(f"Missing targets: {missing}")
            results["valid"] = False
        
        # Check optional targets
        optional_present = [col for col in OPTIONAL_TARGETS if col in df.columns]
        if not optional_present:
            results["warnings"].append(
                f"Optional targets not found: {OPTIONAL_TARGETS}. "
                "Energy modeling will not be available."
            )
    
    # Check regime columns
    if check_regime:
        present, missing = check_required_columns(df, REGIME_COLUMNS, raise_error=False)
        results["regime_columns_present"] = present
        if not present:
            results["warnings"].append(
                f"Missing regime columns: {missing}. "
                "Regime classification will be limited."
            )
    
    # Check for missing values in critical columns
    critical_cols = REQUIRED_FEATURES + REQUIRED_TARGETS
    critical_cols = [c for c in critical_cols if c in df.columns]
    
    missing_counts = df[critical_cols].isnull().sum()
    cols_with_missing = missing_counts[missing_counts > 0]
    
    if len(cols_with_missing) > 0:
        results["warnings"].append(
            f"Missing values detected: {cols_with_missing.to_dict()}"
        )
    
    # Check value ranges
    range_issues = _check_value_ranges(df)
    if range_issues:
        results["warnings"].extend(range_issues)
    
    # Check for duplicates
    if "Config_ID" in df.columns and "Trial" in df.columns:
        duplicates = df.duplicated(subset=["Config_ID", "Trial"]).sum()
        if duplicates > 0:
            results["warnings"].append(f"Found {duplicates} duplicate (Config_ID, Trial) pairs")
    
    # Summary
    results["n_warnings"] = len(results["warnings"])
    results["n_errors"] = len(results["errors"])
    
    return results


def _check_value_ranges(df: pd.DataFrame) -> List[str]:
    """Check if values are within expected ranges."""
    issues = []
    
    range_checks = {
        "MaxMessageCount": (1, 1000),
        "BatchTimeout": (0.1, 30),
        "Workers": (1, 500),
        "SensorCount": (1, 10000),
        "EmissionRate": (0.01, 100),
        "TPS_Committed": (0, 1000),
        "Latency_Avg_s": (0, 60),
        "Success_Rate": (0, 100),
        "J_tx_Incremental": (0, 100),
        "Power_Total_W": (0, 1000),
    }
    
    for col, (min_val, max_val) in range_checks.items():
        if col not in df.columns:
            continue
        
        below_min = (df[col] < min_val).sum()
        above_max = (df[col] > max_val).sum()
        
        if below_min > 0:
            issues.append(f"{col}: {below_min} values below expected minimum ({min_val})")
        if above_max > 0:
            issues.append(f"{col}: {above_max} values above expected maximum ({max_val})")
    
    return issues


def validate_for_training(
    df: pd.DataFrame,
    features: List[str],
    target: str,
    regime: Optional[str] = None,
) -> pd.DataFrame:
    """
    Validate and prepare data for model training.
    
    Args:
        df: Input DataFrame
        features: List of feature column names
        target: Target column name
        regime: Filter to specific regime (optional)
        
    Returns:
        Cleaned DataFrame ready for training
    """
    df = df.copy()
    
    # Check columns exist
    check_required_columns(df, features + [target])
    
    # Filter by regime
    if regime and "Regime" in df.columns:
        original_len = len(df)
        df = df[df["Regime"] == regime]
        logger.info(f"Filtered to {regime}: {len(df)}/{original_len} rows")
    
    # Remove rows with missing values in features or target
    cols = features + [target]
    df = df.dropna(subset=cols)
    
    # Remove infinite values
    for col in cols:
        if df[col].dtype in [np.float64, np.float32]:
            df = df[~np.isinf(df[col])]
    
    logger.info(f"Training data: {len(df)} rows, {len(features)} features")
    
    return df


def print_validation_report(results: Dict) -> None:
    """Print formatted validation report."""
    print("\n" + "=" * 60)
    print("DATASET VALIDATION REPORT")
    print("=" * 60)
    
    print(f"\nDataset size: {results['n_rows']} rows × {results['n_columns']} columns")
    print(f"Overall status: {'✓ VALID' if results['valid'] else '✗ INVALID'}")
    
    if results["errors"]:
        print(f"\n❌ ERRORS ({results['n_errors']}):")
        for error in results["errors"]:
            print(f"   • {error}")
    
    if results["warnings"]:
        print(f"\n⚠️  WARNINGS ({results['n_warnings']}):")
        for warning in results["warnings"]:
            print(f"   • {warning}")
    
    if results["valid"] and not results["warnings"]:
        print("\n✓ Dataset passed all validation checks")
    
    print("=" * 60 + "\n")
