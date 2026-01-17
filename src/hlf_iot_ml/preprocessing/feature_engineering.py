"""
Feature engineering for HLF-IoT performance modeling.

This module computes derived metrics from raw experimental data:
- Energy per transaction (total and incremental)
- Carbon emissions
- Composite metrics (EDP, Sustainability Index)
- Regime classification
"""

import logging
from typing import Optional

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)

# EPA eGRID 2023 emission factor for RMPA subregion (Rocky Mountain Power Area)
# Source: https://www.epa.gov/egrid
# Value: 1036.6 lb CO2/MWh = 0.47 kg CO2/kWh
EMISSION_FACTOR_KG_PER_KWH = 0.47

# Regime classification thresholds
SUCCESS_RATE_THRESHOLD = 95.0  # percent
P99_LATENCY_THRESHOLD = 800   # milliseconds


def compute_derived_metrics(
    df: pd.DataFrame,
    baseline_power: Optional[float] = None,
    emission_factor: float = EMISSION_FACTOR_KG_PER_KWH,
) -> pd.DataFrame:
    """
    Compute derived energy and performance metrics.
    
    Args:
        df: DataFrame with raw experimental data
        baseline_power: Baseline power in Watts (idle system). 
                       If None, uses Power_Baseline_W column or estimates from data.
        emission_factor: CO2 emission factor in kg/kWh
        
    Returns:
        DataFrame with additional derived columns
    """
    df = df.copy()
    
    # Determine baseline power
    if baseline_power is not None:
        df["Power_Baseline_W"] = baseline_power
    elif "Power_Baseline_W" not in df.columns:
        if "Power_Total_W" in df.columns:
            # Estimate baseline as minimum observed power
            df["Power_Baseline_W"] = df["Power_Total_W"].min() * 0.95
            logger.info(f"Estimated baseline power: {df['Power_Baseline_W'].iloc[0]:.1f} W")
        else:
            df["Power_Baseline_W"] = 35.0  # Default assumption
            logger.warning("Using default baseline power: 35 W")
    
    # Incremental power (workload-attributable)
    if "Power_Total_W" in df.columns:
        df["Power_Incremental_W"] = df["Power_Total_W"] - df["Power_Baseline_W"]
        df["Power_Incremental_W"] = df["Power_Incremental_W"].clip(lower=0)
    
    # Energy per transaction
    if "TPS_Committed" in df.columns and df["TPS_Committed"].notna().any():
        tps = df["TPS_Committed"].replace(0, np.nan)
        
        if "Power_Total_W" in df.columns:
            df["J_tx_Total"] = df["Power_Total_W"] / tps
        
        if "Power_Incremental_W" in df.columns:
            df["J_tx_Incremental"] = df["Power_Incremental_W"] / tps
    
    # Emission factor column (for traceability)
    df["EF_kgCO2_per_kWh"] = emission_factor
    
    # CO2 per transaction
    if "J_tx_Total" in df.columns:
        # Convert J to kWh: J / 3600 / 1000 = J / 3600000
        # Then multiply by EF (kg/kWh) and convert to grams (* 1000)
        df["CO2_tx_Total_g"] = (df["J_tx_Total"] / 3600) * emission_factor * 1000
    
    if "J_tx_Incremental" in df.columns:
        df["CO2_tx_Incremental_g"] = (df["J_tx_Incremental"] / 3600) * emission_factor * 1000
    
    # Energy-Delay Product (J·s)
    if "J_tx_Incremental" in df.columns and "Latency_Avg_s" in df.columns:
        df["EDP_Incremental_Js"] = df["J_tx_Incremental"] * df["Latency_Avg_s"]
    
    if "J_tx_Total" in df.columns and "Latency_Avg_s" in df.columns:
        df["EDP_Total_Js"] = df["J_tx_Total"] * df["Latency_Avg_s"]
    
    # Sustainability Index: TPS / (Power × Latency)
    if all(col in df.columns for col in ["TPS_Committed", "Power_Total_W", "Latency_Avg_s"]):
        denominator = df["Power_Total_W"] * df["Latency_Avg_s"]
        df["SI_Total"] = df["TPS_Committed"] / denominator.replace(0, np.nan)
    
    if all(col in df.columns for col in ["TPS_Committed", "Power_Incremental_W", "Latency_Avg_s"]):
        denominator = df["Power_Incremental_W"] * df["Latency_Avg_s"]
        df["SI_Incremental"] = df["TPS_Committed"] / denominator.replace(0, np.nan)
    
    return df


def classify_regime(
    df: pd.DataFrame,
    success_threshold: float = SUCCESS_RATE_THRESHOLD,
    p99_threshold: float = P99_LATENCY_THRESHOLD,
) -> pd.DataFrame:
    """
    Classify each trial into Operational or Degraded regime.
    
    Operational: System performing within acceptable bounds
    Degraded: System under stress or experiencing failures
    
    Args:
        df: DataFrame with Success_Rate and Latency_P99_ms columns
        success_threshold: Minimum success rate for Operational (default: 95%)
        p99_threshold: Maximum P99 latency in ms for Operational (default: 800ms)
        
    Returns:
        DataFrame with Regime column added
    """
    df = df.copy()
    
    # Check required columns
    has_success = "Success_Rate" in df.columns
    has_p99 = "Latency_P99_ms" in df.columns
    
    if not has_success and not has_p99:
        logger.warning("Cannot classify regime: missing Success_Rate and Latency_P99_ms")
        df["Regime"] = "Unknown"
        return df
    
    # Build classification condition
    if has_success and has_p99:
        is_operational = (
            (df["Success_Rate"] >= success_threshold) &
            (df["Latency_P99_ms"] <= p99_threshold)
        )
    elif has_success:
        is_operational = df["Success_Rate"] >= success_threshold
        logger.warning("Regime classification based on Success_Rate only")
    else:
        is_operational = df["Latency_P99_ms"] <= p99_threshold
        logger.warning("Regime classification based on Latency_P99_ms only")
    
    df["Regime"] = np.where(is_operational, "Operational", "Degraded")
    
    # Log distribution
    regime_counts = df["Regime"].value_counts()
    total = len(df)
    logger.info(f"Regime distribution: "
                f"Operational={regime_counts.get('Operational', 0)} "
                f"({regime_counts.get('Operational', 0)/total*100:.1f}%), "
                f"Degraded={regime_counts.get('Degraded', 0)} "
                f"({regime_counts.get('Degraded', 0)/total*100:.1f}%)")
    
    return df


def compute_offered_load(df: pd.DataFrame) -> pd.DataFrame:
    """
    Compute offered load from sensor configuration.
    
    Offered Load = SensorCount × EmissionRate (tx/s)
    
    Args:
        df: DataFrame with SensorCount and EmissionRate columns
        
    Returns:
        DataFrame with Offered_Load column added
    """
    df = df.copy()
    
    if "SensorCount" in df.columns and "EmissionRate" in df.columns:
        df["Offered_Load"] = df["SensorCount"] * df["EmissionRate"]
    
    return df


def add_interaction_features(df: pd.DataFrame) -> pd.DataFrame:
    """
    Add interaction features that may improve model performance.
    
    Args:
        df: DataFrame with configuration parameters
        
    Returns:
        DataFrame with interaction features added
    """
    df = df.copy()
    
    # Offered load interaction
    if "SensorCount" in df.columns and "EmissionRate" in df.columns:
        df["Load_Interaction"] = df["SensorCount"] * df["EmissionRate"]
    
    # Worker-load ratio
    if "Workers" in df.columns and "Load_Interaction" in df.columns:
        df["Worker_Load_Ratio"] = df["Workers"] / df["Load_Interaction"].replace(0, np.nan)
    
    # Block efficiency proxy
    if "MaxMessageCount" in df.columns and "BatchTimeout" in df.columns:
        df["Block_Efficiency"] = df["MaxMessageCount"] / df["BatchTimeout"]
    
    return df


def aggregate_trials(
    df: pd.DataFrame,
    group_cols: list = None,
    agg_cols: list = None,
) -> pd.DataFrame:
    """
    Aggregate multiple trials per configuration.
    
    Args:
        df: DataFrame with trial-level data
        group_cols: Columns to group by (default: Config_ID + features)
        agg_cols: Columns to aggregate (default: targets + metrics)
        
    Returns:
        DataFrame with one row per configuration
    """
    if group_cols is None:
        group_cols = ["Config_ID"]
        for col in ["MaxMessageCount", "BatchTimeout", "Workers", 
                    "SensorCount", "EmissionRate"]:
            if col in df.columns:
                group_cols.append(col)
    
    if agg_cols is None:
        agg_cols = [
            "TPS_Committed", "Latency_Avg_s", "Latency_P99_ms",
            "J_tx_Incremental", "J_tx_Total", "Success_Rate",
            "Power_Total_W", "Power_Incremental_W",
        ]
        agg_cols = [c for c in agg_cols if c in df.columns]
    
    # Compute aggregations
    agg_dict = {col: ["mean", "std", "count"] for col in agg_cols}
    
    result = df.groupby(group_cols, as_index=False).agg(agg_dict)
    
    # Flatten column names
    result.columns = [
        f"{col[0]}_{col[1]}" if col[1] else col[0]
        for col in result.columns
    ]
    
    # Determine dominant regime
    if "Regime" in df.columns:
        regime_mode = df.groupby(group_cols)["Regime"].agg(
            lambda x: x.value_counts().index[0]
        ).reset_index()
        regime_mode.columns = group_cols + ["Regime_Dominant"]
        result = result.merge(regime_mode, on=group_cols)
    
    return result
