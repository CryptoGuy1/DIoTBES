"""
Model evaluation utilities for HLF-IoT performance prediction.

Provides comprehensive metrics for regression model assessment.
"""

import logging
from typing import Dict, List, Optional, Tuple

import numpy as np
from sklearn.base import BaseEstimator
from sklearn.model_selection import cross_val_score, KFold
from sklearn.metrics import (
    r2_score,
    mean_squared_error,
    mean_absolute_error,
    mean_absolute_percentage_error,
)

logger = logging.getLogger(__name__)


def evaluate_model(
    model: BaseEstimator,
    X_test: np.ndarray,
    y_test: np.ndarray,
) -> Dict[str, float]:
    """
    Evaluate model performance on test data.
    
    Args:
        model: Trained model
        X_test: Test features
        y_test: Test targets
        
    Returns:
        Dictionary with evaluation metrics
    """
    y_pred = model.predict(X_test)
    
    metrics = {
        "r2": r2_score(y_test, y_pred),
        "rmse": np.sqrt(mean_squared_error(y_test, y_pred)),
        "mae": mean_absolute_error(y_test, y_pred),
        "mape": mean_absolute_percentage_error(y_test, y_pred) * 100,
    }
    
    # Additional statistics
    metrics["y_test_mean"] = np.mean(y_test)
    metrics["y_test_std"] = np.std(y_test)
    metrics["y_pred_mean"] = np.mean(y_pred)
    metrics["y_pred_std"] = np.std(y_pred)
    
    # Normalized RMSE
    metrics["nrmse"] = metrics["rmse"] / metrics["y_test_std"] if metrics["y_test_std"] > 0 else np.inf
    
    return metrics


def cross_validate(
    model: BaseEstimator,
    X: np.ndarray,
    y: np.ndarray,
    cv: int = 5,
    scoring: str = "r2",
) -> Dict[str, float]:
    """
    Perform cross-validation.
    
    Args:
        model: Model to evaluate
        X: Feature matrix
        y: Target vector
        cv: Number of folds
        scoring: Scoring metric
        
    Returns:
        Dictionary with CV results
    """
    scores = cross_val_score(model, X, y, cv=cv, scoring=scoring)
    
    return {
        f"cv_{scoring}_mean": scores.mean(),
        f"cv_{scoring}_std": scores.std(),
        f"cv_{scoring}_min": scores.min(),
        f"cv_{scoring}_max": scores.max(),
    }


def compare_models(
    models: Dict[str, BaseEstimator],
    X_test: np.ndarray,
    y_test: np.ndarray,
) -> Dict[str, Dict[str, float]]:
    """
    Compare multiple models on the same test set.
    
    Args:
        models: Dictionary mapping model names to trained models
        X_test: Test features
        y_test: Test targets
        
    Returns:
        Dictionary mapping model names to their metrics
    """
    results = {}
    
    for name, model in models.items():
        results[name] = evaluate_model(model, X_test, y_test)
    
    return results


def compute_prediction_intervals(
    model: BaseEstimator,
    X: np.ndarray,
    confidence: float = 0.95,
    n_bootstrap: int = 100,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """
    Compute prediction intervals using bootstrap.
    
    Note: This is a simple bootstrap approach. For production use,
    consider conformal prediction or quantile regression.
    
    Args:
        model: Trained model
        X: Features for prediction
        confidence: Confidence level (default 95%)
        n_bootstrap: Number of bootstrap iterations
        
    Returns:
        Tuple of (predictions, lower_bound, upper_bound)
    """
    predictions = model.predict(X)
    
    # For tree-based ensembles, we can use individual tree predictions
    if hasattr(model, "estimators_"):
        tree_predictions = np.array([
            tree.predict(X) for tree in model.estimators_
        ])
        
        alpha = (1 - confidence) / 2
        lower = np.percentile(tree_predictions, alpha * 100, axis=0)
        upper = np.percentile(tree_predictions, (1 - alpha) * 100, axis=0)
    
    # For pipeline, try to access the regressor
    elif hasattr(model, "named_steps") and "regressor" in model.named_steps:
        regressor = model.named_steps["regressor"]
        
        if hasattr(regressor, "estimators_"):
            # Transform X through pipeline steps
            X_transformed = X
            for name, step in model.named_steps.items():
                if name != "regressor":
                    X_transformed = step.transform(X_transformed)
            
            tree_predictions = np.array([
                tree.predict(X_transformed) for tree in regressor.estimators_
            ])
            
            alpha = (1 - confidence) / 2
            lower = np.percentile(tree_predictions, alpha * 100, axis=0)
            upper = np.percentile(tree_predictions, (1 - alpha) * 100, axis=0)
        else:
            # Fallback: use residual-based intervals
            lower = predictions * 0.9
            upper = predictions * 1.1
            logger.warning("Using simple ±10% prediction intervals")
    
    else:
        lower = predictions * 0.9
        upper = predictions * 1.1
        logger.warning("Using simple ±10% prediction intervals")
    
    return predictions, lower, upper


def residual_analysis(
    y_true: np.ndarray,
    y_pred: np.ndarray,
) -> Dict[str, float]:
    """
    Analyze prediction residuals.
    
    Args:
        y_true: True values
        y_pred: Predicted values
        
    Returns:
        Dictionary with residual statistics
    """
    residuals = y_true - y_pred
    
    return {
        "residual_mean": np.mean(residuals),
        "residual_std": np.std(residuals),
        "residual_min": np.min(residuals),
        "residual_max": np.max(residuals),
        "residual_skew": _skewness(residuals),
        "residual_kurtosis": _kurtosis(residuals),
    }


def _skewness(x: np.ndarray) -> float:
    """Compute skewness."""
    n = len(x)
    mean = np.mean(x)
    std = np.std(x, ddof=1)
    if std == 0:
        return 0
    return (n / ((n - 1) * (n - 2))) * np.sum(((x - mean) / std) ** 3)


def _kurtosis(x: np.ndarray) -> float:
    """Compute excess kurtosis."""
    n = len(x)
    mean = np.mean(x)
    std = np.std(x, ddof=1)
    if std == 0:
        return 0
    m4 = np.mean((x - mean) ** 4)
    return m4 / (std ** 4) - 3


def format_metrics_table(
    results: Dict[str, Dict[str, float]],
    metrics: List[str] = None,
) -> str:
    """
    Format comparison results as text table.
    
    Args:
        results: Dictionary from compare_models()
        metrics: Metrics to include (default: r2, rmse, mae, mape)
        
    Returns:
        Formatted table string
    """
    if metrics is None:
        metrics = ["r2", "rmse", "mae", "mape"]
    
    # Header
    header = f"{'Model':<20}" + "".join(f"{m:>12}" for m in metrics)
    separator = "-" * len(header)
    
    lines = [header, separator]
    
    for model_name, model_metrics in results.items():
        row = f"{model_name:<20}"
        for metric in metrics:
            value = model_metrics.get(metric, np.nan)
            if metric == "r2":
                row += f"{value:>12.4f}"
            elif metric == "mape":
                row += f"{value:>11.1f}%"
            else:
                row += f"{value:>12.4f}"
        lines.append(row)
    
    return "\n".join(lines)
