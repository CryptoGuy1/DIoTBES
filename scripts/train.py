#!/usr/bin/env python3
"""
Train predictive models for HLF-IoT performance.

Usage:
    python scripts/train.py --data data/processed/dataset.xlsx
    python scripts/train.py --data data/processed/dataset.xlsx --regime Operational
    python scripts/train.py --data data/processed/dataset.xlsx --tune --cv 10
"""

import argparse
import logging
import sys
from pathlib import Path

import pandas as pd

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from hlf_iot_ml.preprocessing import (
    load_dataset,
    compute_derived_metrics,
    classify_regime,
    validate_dataset,
    print_validation_report,
)
from hlf_iot_ml.models import ModelTrainer

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)


def main():
    parser = argparse.ArgumentParser(
        description="Train HLF-IoT performance prediction models"
    )
    parser.add_argument(
        "--data", "-d",
        type=str,
        required=True,
        help="Path to dataset (Excel or CSV)"
    )
    parser.add_argument(
        "--sheet",
        type=str,
        default=None,
        help="Sheet name for Excel files"
    )
    parser.add_argument(
        "--output", "-o",
        type=str,
        default="data/results/models",
        help="Output directory for trained models"
    )
    parser.add_argument(
        "--regime", "-r",
        type=str,
        choices=["Operational", "Degraded", "all"],
        default="Operational",
        help="Regime to train on (default: Operational)"
    )
    parser.add_argument(
        "--model", "-m",
        type=str,
        choices=["linear", "ridge", "polynomial", "gradient_boosting", "random_forest"],
        default="gradient_boosting",
        help="Model type (default: gradient_boosting)"
    )
    parser.add_argument(
        "--targets", "-t",
        type=str,
        nargs="+",
        default=["TPS_Committed", "Latency_Avg_s", "J_tx_Incremental"],
        help="Target variables to model"
    )
    parser.add_argument(
        "--tune",
        action="store_true",
        help="Perform hyperparameter tuning"
    )
    parser.add_argument(
        "--cv",
        type=int,
        default=5,
        help="Cross-validation folds"
    )
    parser.add_argument(
        "--baseline-power",
        type=float,
        default=None,
        help="Baseline power in Watts (for energy calculations)"
    )
    
    args = parser.parse_args()
    
    # Load data
    logger.info(f"Loading data from {args.data}")
    df = load_dataset(args.data, sheet_name=args.sheet)
    logger.info(f"Loaded {len(df)} rows")
    
    # Validate
    validation = validate_dataset(df)
    print_validation_report(validation)
    
    if not validation["valid"]:
        logger.error("Dataset validation failed. Exiting.")
        sys.exit(1)
    
    # Compute derived metrics if missing
    if "J_tx_Incremental" not in df.columns and "Power_Total_W" in df.columns:
        logger.info("Computing derived energy metrics...")
        df = compute_derived_metrics(df, baseline_power=args.baseline_power)
    
    # Classify regime if missing
    if "Regime" not in df.columns:
        logger.info("Classifying regime...")
        df = classify_regime(df)
    
    # Filter regime
    regime_filter = None if args.regime == "all" else args.regime
    
    # Create output directory
    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)
    
    # Train models for each target
    results = []
    
    for target in args.targets:
        if target not in df.columns:
            logger.warning(f"Target {target} not in dataset, skipping")
            continue
        
        logger.info(f"\n{'='*60}")
        logger.info(f"Training {args.model} model for: {target}")
        logger.info(f"{'='*60}")
        
        trainer = ModelTrainer(
            target=target,
            model_type=args.model,
        )
        
        try:
            metrics = trainer.train(
                df,
                regime=regime_filter,
                tune_hyperparameters=args.tune,
                cv=args.cv,
            )
            
            # Print results
            print(f"\nResults for {target}:")
            print(f"  R²:   {metrics['r2']:.4f}")
            print(f"  RMSE: {metrics['rmse']:.4f}")
            print(f"  MAPE: {metrics['mape']:.2f}%")
            print(f"  CV R² (mean ± std): {metrics['cv_r2_mean']:.4f} ± {metrics['cv_r2_std']:.4f}")
            
            # Feature importance
            if trainer.feature_importance:
                print("\n  Feature Importance:")
                sorted_imp = sorted(
                    trainer.feature_importance.items(),
                    key=lambda x: x[1],
                    reverse=True
                )
                for feat, imp in sorted_imp:
                    print(f"    {feat}: {imp:.4f}")
            
            # Save model
            model_path = output_dir / f"{target}_{args.model}.joblib"
            trainer.save(model_path)
            
            results.append({
                "target": target,
                "model": args.model,
                **metrics
            })
            
        except Exception as e:
            logger.error(f"Failed to train model for {target}: {e}")
            continue
    
    # Summary
    if results:
        print("\n" + "=" * 60)
        print("TRAINING SUMMARY")
        print("=" * 60)
        
        results_df = pd.DataFrame(results)
        
        print(f"\nDataset: {args.data}")
        print(f"Regime: {args.regime}")
        print(f"Model: {args.model}")
        print(f"CV folds: {args.cv}")
        
        print("\nResults:")
        for _, row in results_df.iterrows():
            print(f"  {row['target']}: R²={row['r2']:.4f}, RMSE={row['rmse']:.4f}")
        
        # Save summary
        summary_path = output_dir / "training_summary.csv"
        results_df.to_csv(summary_path, index=False)
        logger.info(f"\nSummary saved to {summary_path}")
        logger.info(f"Models saved to {output_dir}")


if __name__ == "__main__":
    main()
