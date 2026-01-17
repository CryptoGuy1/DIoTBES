#!/usr/bin/env python3
"""
Preprocess raw experimental data for ML training.

Merges Caliper results with energy measurements and computes derived metrics.

Usage:
    python scripts/preprocess.py --caliper data/raw/caliper/ --energy data/raw/hobo/ --output data/processed/dataset.xlsx
"""

import argparse
import logging
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from hlf_iot_ml.preprocessing import (
    DataLoader,
    compute_derived_metrics,
    classify_regime,
    validate_dataset,
    print_validation_report,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)


def main():
    parser = argparse.ArgumentParser(
        description="Preprocess HLF-IoT experimental data"
    )
    parser.add_argument(
        "--caliper", "-c",
        type=str,
        required=True,
        help="Path to Caliper results (directory or file)"
    )
    parser.add_argument(
        "--energy", "-e",
        type=str,
        default=None,
        help="Path to HOBO energy exports (directory or file)"
    )
    parser.add_argument(
        "--config",
        type=str,
        default=None,
        help="Path to experiment configuration YAML"
    )
    parser.add_argument(
        "--output", "-o",
        type=str,
        required=True,
        help="Output file path (Excel or CSV)"
    )
    parser.add_argument(
        "--baseline-power",
        type=float,
        default=None,
        help="Baseline power in Watts"
    )
    parser.add_argument(
        "--emission-factor",
        type=float,
        default=0.47,
        help="CO2 emission factor in kg/kWh (default: 0.47 for RMPA)"
    )
    
    args = parser.parse_args()
    
    # Load data
    logger.info("Loading experimental data...")
    loader = DataLoader(
        caliper_path=args.caliper,
        energy_path=args.energy,
        config_path=args.config,
    )
    
    df = loader.load_all()
    logger.info(f"Loaded {len(df)} records")
    
    # Compute derived metrics
    logger.info("Computing derived metrics...")
    df = compute_derived_metrics(
        df,
        baseline_power=args.baseline_power,
        emission_factor=args.emission_factor,
    )
    
    # Classify regime
    logger.info("Classifying regime...")
    df = classify_regime(df)
    
    # Validate
    validation = validate_dataset(df)
    print_validation_report(validation)
    
    # Save
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    
    if output_path.suffix == ".csv":
        df.to_csv(output_path, index=False)
    else:
        df.to_excel(output_path, index=False, sheet_name="Trial_Data")
    
    logger.info(f"Saved processed data to {output_path}")
    
    # Print summary
    print("\n" + "=" * 60)
    print("PREPROCESSING SUMMARY")
    print("=" * 60)
    print(f"Total records: {len(df)}")
    print(f"Columns: {len(df.columns)}")
    
    if "Regime" in df.columns:
        regime_counts = df["Regime"].value_counts()
        print(f"\nRegime distribution:")
        for regime, count in regime_counts.items():
            print(f"  {regime}: {count} ({count/len(df)*100:.1f}%)")
    
    print(f"\nOutput: {output_path}")


if __name__ == "__main__":
    main()
