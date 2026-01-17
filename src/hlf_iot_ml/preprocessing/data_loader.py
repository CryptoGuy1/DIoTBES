"""
Data loading utilities for Caliper and energy measurement results.

This module handles loading and merging data from:
- Hyperledger Caliper benchmark outputs (JSON/CSV)
- HOBO power meter exports (CSV)
- Configuration files (YAML)
"""

import json
import logging
from pathlib import Path
from typing import Dict, List, Optional, Union

import pandas as pd
import yaml

logger = logging.getLogger(__name__)

# Required columns for ML pipeline
FEATURE_COLUMNS = [
    "MaxMessageCount",
    "BatchTimeout",
    "Workers",
    "SensorCount",
    "EmissionRate",
]

TARGET_COLUMNS = [
    "TPS_Committed",
    "Latency_Avg_s",
    "J_tx_Incremental",
]

METADATA_COLUMNS = [
    "Config_ID",
    "Trial",
    "TxVolume",
    "Success_Rate",
    "Regime",
]


class DataLoader:
    """
    Load and merge experimental data from multiple sources.
    
    Attributes:
        caliper_path: Path to Caliper results directory
        energy_path: Path to HOBO export directory
        config_path: Path to experiment configuration
    """
    
    def __init__(
        self,
        caliper_path: Optional[str] = None,
        energy_path: Optional[str] = None,
        config_path: Optional[str] = None,
    ):
        self.caliper_path = Path(caliper_path) if caliper_path else None
        self.energy_path = Path(energy_path) if energy_path else None
        self.config_path = Path(config_path) if config_path else None
        
        self._caliper_data = None
        self._energy_data = None
        self._config = None
    
    def load_all(self) -> pd.DataFrame:
        """Load and merge all data sources."""
        caliper_df = self.load_caliper()
        energy_df = self.load_energy()
        
        if energy_df is not None:
            df = self._merge_caliper_energy(caliper_df, energy_df)
        else:
            df = caliper_df
            logger.warning("No energy data loaded; energy metrics will be missing")
        
        return df
    
    def load_caliper(self) -> pd.DataFrame:
        """Load Caliper benchmark results."""
        if self.caliper_path is None:
            raise ValueError("Caliper path not specified")
        
        if not self.caliper_path.exists():
            raise FileNotFoundError(f"Caliper path not found: {self.caliper_path}")
        
        results = []
        
        # Handle directory of JSON files
        if self.caliper_path.is_dir():
            for json_file in self.caliper_path.glob("*.json"):
                data = load_caliper_results(json_file)
                if data:
                    results.append(data)
        
        # Handle single file
        elif self.caliper_path.suffix == ".json":
            data = load_caliper_results(self.caliper_path)
            if data:
                results.append(data)
        
        elif self.caliper_path.suffix in [".csv", ".xlsx"]:
            return pd.read_csv(self.caliper_path) if self.caliper_path.suffix == ".csv" \
                else pd.read_excel(self.caliper_path)
        
        if not results:
            raise ValueError(f"No valid Caliper results found in {self.caliper_path}")
        
        df = pd.DataFrame(results)
        logger.info(f"Loaded {len(df)} Caliper results")
        
        self._caliper_data = df
        return df
    
    def load_energy(self) -> Optional[pd.DataFrame]:
        """Load HOBO power meter exports."""
        if self.energy_path is None:
            return None
        
        if not self.energy_path.exists():
            logger.warning(f"Energy path not found: {self.energy_path}")
            return None
        
        results = []
        
        if self.energy_path.is_dir():
            for csv_file in self.energy_path.glob("*.csv"):
                data = load_energy_data(csv_file)
                if data is not None:
                    results.append(data)
        else:
            data = load_energy_data(self.energy_path)
            if data is not None:
                results.append(data)
        
        if not results:
            logger.warning("No valid energy data found")
            return None
        
        df = pd.concat(results, ignore_index=True)
        logger.info(f"Loaded {len(df)} energy records")
        
        self._energy_data = df
        return df
    
    def load_config(self) -> Dict:
        """Load experiment configuration."""
        if self.config_path is None:
            return {}
        
        with open(self.config_path) as f:
            self._config = yaml.safe_load(f)
        
        return self._config
    
    def _merge_caliper_energy(
        self,
        caliper_df: pd.DataFrame,
        energy_df: pd.DataFrame
    ) -> pd.DataFrame:
        """Merge Caliper and energy data by timestamp or config ID."""
        
        # Attempt merge by Config_ID and Trial if available
        if "Config_ID" in caliper_df.columns and "Config_ID" in energy_df.columns:
            merge_cols = ["Config_ID"]
            if "Trial" in caliper_df.columns and "Trial" in energy_df.columns:
                merge_cols.append("Trial")
            
            df = caliper_df.merge(energy_df, on=merge_cols, how="left")
            logger.info(f"Merged on {merge_cols}")
        
        # Fall back to index-based merge
        else:
            if len(caliper_df) != len(energy_df):
                logger.warning(
                    f"Length mismatch: Caliper={len(caliper_df)}, Energy={len(energy_df)}"
                )
            
            df = pd.concat([caliper_df.reset_index(drop=True),
                           energy_df.reset_index(drop=True)], axis=1)
        
        return df


def load_caliper_results(filepath: Union[str, Path]) -> Optional[Dict]:
    """
    Parse a single Caliper JSON result file.
    
    Args:
        filepath: Path to Caliper output JSON
        
    Returns:
        Dictionary with extracted metrics, or None if parsing fails
    """
    filepath = Path(filepath)
    
    try:
        with open(filepath) as f:
            data = json.load(f)
        
        # Extract benchmark info
        benchmarks = data.get("benchmarks", [{}])
        if not benchmarks:
            return None
        
        bench = benchmarks[0]
        
        # Extract transaction statistics
        tx_stats = bench.get("txStatistics", {})
        succ = tx_stats.get("succ", 0)
        fail = tx_stats.get("fail", 0)
        
        # Extract throughput
        throughput = bench.get("throughput", {})
        tps_submitted = throughput.get("submitted", 0)
        tps_successful = throughput.get("successful", 0)
        
        # Extract latency (convert to seconds)
        latency = bench.get("latency", {})
        lat_avg = latency.get("avg", 0) / 1000  # ms to s
        lat_min = latency.get("min", 0) / 1000
        lat_max = latency.get("max", 0) / 1000
        
        # Percentiles (keep in ms for P99 threshold comparison)
        lat_p50 = latency.get("p50", lat_avg * 1000 * 0.85)
        lat_p95 = latency.get("p95", lat_avg * 1000 * 1.5)
        lat_p99 = latency.get("p99", lat_avg * 1000 * 2.0)
        lat_p999 = latency.get("p999", lat_p99 * 1.2)
        
        # Calculate success rate
        total = succ + fail
        success_rate = (succ / total * 100) if total > 0 else 0
        
        # Extract config ID from filename if not in data
        config_id = data.get("config_id", filepath.stem)
        
        result = {
            "Config_ID": config_id,
            "TX_Submitted": succ + fail,
            "TX_Committed": succ,
            "TX_Failed": fail,
            "TPS_Submitted": tps_submitted,
            "TPS_Committed": tps_successful,
            "Latency_Avg_s": lat_avg,
            "Latency_Min_s": lat_min,
            "Latency_Max_s": lat_max,
            "Latency_P50_ms": lat_p50,
            "Latency_P95_ms": lat_p95,
            "Latency_P99_ms": lat_p99,
            "Latency_P999_ms": lat_p999,
            "Success_Rate": success_rate,
        }
        
        return result
    
    except (json.JSONDecodeError, KeyError) as e:
        logger.error(f"Failed to parse {filepath}: {e}")
        return None


def load_energy_data(filepath: Union[str, Path]) -> Optional[pd.DataFrame]:
    """
    Load HOBO power meter CSV export.
    
    Args:
        filepath: Path to HOBO CSV export
        
    Returns:
        DataFrame with power measurements, or None if loading fails
    """
    filepath = Path(filepath)
    
    try:
        # HOBO exports typically have header rows to skip
        df = pd.read_csv(filepath, skiprows=1)
        
        # Standardize column names
        col_mapping = {}
        for col in df.columns:
            col_lower = col.lower()
            if "watt" in col_lower or "power" in col_lower:
                col_mapping[col] = "Power_W"
            elif "time" in col_lower or "date" in col_lower:
                col_mapping[col] = "Timestamp"
        
        df = df.rename(columns=col_mapping)
        
        # Extract config ID from filename
        df["Source_File"] = filepath.stem
        
        return df
    
    except Exception as e:
        logger.error(f"Failed to load energy data from {filepath}: {e}")
        return None


def load_dataset(
    filepath: Union[str, Path],
    sheet_name: Optional[str] = None
) -> pd.DataFrame:
    """
    Load a processed dataset from Excel or CSV.
    
    Args:
        filepath: Path to dataset file
        sheet_name: Sheet name for Excel files
        
    Returns:
        DataFrame with experimental data
    """
    filepath = Path(filepath)
    
    if filepath.suffix == ".csv":
        return pd.read_csv(filepath)
    elif filepath.suffix in [".xlsx", ".xls"]:
        if sheet_name:
            return pd.read_excel(filepath, sheet_name=sheet_name)
        
        # Try common sheet names
        for name in ["Trial_Data", "Data", "Sheet1", "Results"]:
            try:
                return pd.read_excel(filepath, sheet_name=name)
            except ValueError:
                continue
        
        # Fall back to first sheet
        return pd.read_excel(filepath)
    else:
        raise ValueError(f"Unsupported file format: {filepath.suffix}")
