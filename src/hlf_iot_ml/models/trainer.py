"""
Model training utilities for HLF-IoT performance prediction.

Supports multiple regression algorithms with hyperparameter tuning
and cross-validation.
"""

import logging
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Union

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator
from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import LinearRegression, Ridge, Lasso
from sklearn.model_selection import train_test_split, GridSearchCV
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler, PolynomialFeatures
import joblib

from .evaluation import evaluate_model, cross_validate

logger = logging.getLogger(__name__)

# Default feature set (TxVolume excluded - metadata only)
DEFAULT_FEATURES = [
    "MaxMessageCount",
    "BatchTimeout",
    "Workers",
    "SensorCount",
    "EmissionRate",
]

# Available model configurations
MODEL_CONFIGS = {
    "linear": {
        "class": LinearRegression,
        "params": {},
    },
    "ridge": {
        "class": Ridge,
        "params": {"alpha": 1.0},
        "grid": {"regressor__alpha": [0.1, 1.0, 10.0]},
    },
    "polynomial": {
        "class": LinearRegression,
        "params": {},
        "poly_degree": 2,
    },
    "gradient_boosting": {
        "class": GradientBoostingRegressor,
        "params": {
            "n_estimators": 100,
            "max_depth": 5,
            "learning_rate": 0.1,
            "random_state": 42,
        },
        "grid": {
            "regressor__n_estimators": [50, 100, 200],
            "regressor__max_depth": [3, 5, 7],
            "regressor__learning_rate": [0.05, 0.1, 0.2],
        },
    },
    "random_forest": {
        "class": RandomForestRegressor,
        "params": {
            "n_estimators": 100,
            "max_depth": 10,
            "random_state": 42,
        },
        "grid": {
            "regressor__n_estimators": [50, 100, 200],
            "regressor__max_depth": [5, 10, 15],
        },
    },
}


class ModelTrainer:
    """
    Train and evaluate regression models for HLF performance prediction.
    
    Attributes:
        features: List of feature column names
        target: Target column name
        model_type: Type of model to train
        test_size: Fraction of data for testing
        random_state: Random seed for reproducibility
    """
    
    def __init__(
        self,
        features: List[str] = None,
        target: str = "TPS_Committed",
        model_type: str = "gradient_boosting",
        test_size: float = 0.2,
        random_state: int = 42,
    ):
        self.features = features or DEFAULT_FEATURES
        self.target = target
        self.model_type = model_type
        self.test_size = test_size
        self.random_state = random_state
        
        self.model = None
        self.scaler = None
        self.metrics = None
        self.feature_importance = None
        
        self._X_train = None
        self._X_test = None
        self._y_train = None
        self._y_test = None
    
    def prepare_data(
        self,
        df: pd.DataFrame,
        regime: Optional[str] = None,
    ) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        """
        Prepare train/test splits from DataFrame.
        
        Args:
            df: Input DataFrame
            regime: Filter to specific regime (optional)
            
        Returns:
            Tuple of (X_train, X_test, y_train, y_test)
        """
        # Filter by regime if specified
        if regime and "Regime" in df.columns:
            df = df[df["Regime"] == regime].copy()
            logger.info(f"Filtered to {regime} regime: {len(df)} samples")
        
        # Check columns
        missing_features = [f for f in self.features if f not in df.columns]
        if missing_features:
            raise ValueError(f"Missing feature columns: {missing_features}")
        
        if self.target not in df.columns:
            raise ValueError(f"Missing target column: {self.target}")
        
        # Extract features and target
        X = df[self.features].values
        y = df[self.target].values
        
        # Remove NaN/inf
        mask = ~(np.isnan(X).any(axis=1) | np.isnan(y) | np.isinf(y))
        X = X[mask]
        y = y[mask]
        
        # Split
        self._X_train, self._X_test, self._y_train, self._y_test = train_test_split(
            X, y, test_size=self.test_size, random_state=self.random_state
        )
        
        logger.info(f"Training samples: {len(self._X_train)}, Test samples: {len(self._X_test)}")
        
        return self._X_train, self._X_test, self._y_train, self._y_test
    
    def build_pipeline(self) -> Pipeline:
        """Build sklearn pipeline for the specified model type."""
        config = MODEL_CONFIGS.get(self.model_type)
        if config is None:
            raise ValueError(f"Unknown model type: {self.model_type}. "
                           f"Available: {list(MODEL_CONFIGS.keys())}")
        
        steps = [("scaler", StandardScaler())]
        
        # Add polynomial features if specified
        if "poly_degree" in config:
            steps.append(("poly", PolynomialFeatures(
                degree=config["poly_degree"],
                include_bias=False
            )))
        
        # Add regressor
        regressor = config["class"](**config["params"])
        steps.append(("regressor", regressor))
        
        return Pipeline(steps)
    
    def train(
        self,
        df: pd.DataFrame = None,
        regime: Optional[str] = None,
        tune_hyperparameters: bool = False,
        cv: int = 5,
    ) -> Dict:
        """
        Train the model.
        
        Args:
            df: Input DataFrame (uses prepared data if None)
            regime: Filter to specific regime
            tune_hyperparameters: Whether to perform grid search
            cv: Cross-validation folds
            
        Returns:
            Dictionary with training metrics
        """
        # Prepare data if DataFrame provided
        if df is not None:
            self.prepare_data(df, regime)
        
        if self._X_train is None:
            raise ValueError("No training data. Call prepare_data() first or provide df.")
        
        # Build pipeline
        pipeline = self.build_pipeline()
        
        # Hyperparameter tuning
        if tune_hyperparameters:
            config = MODEL_CONFIGS.get(self.model_type, {})
            param_grid = config.get("grid", {})
            
            if param_grid:
                logger.info(f"Tuning hyperparameters with {cv}-fold CV...")
                grid_search = GridSearchCV(
                    pipeline,
                    param_grid,
                    cv=cv,
                    scoring="r2",
                    n_jobs=-1,
                )
                grid_search.fit(self._X_train, self._y_train)
                self.model = grid_search.best_estimator_
                logger.info(f"Best params: {grid_search.best_params_}")
            else:
                logger.warning(f"No grid defined for {self.model_type}, skipping tuning")
                pipeline.fit(self._X_train, self._y_train)
                self.model = pipeline
        else:
            pipeline.fit(self._X_train, self._y_train)
            self.model = pipeline
        
        # Evaluate
        self.metrics = evaluate_model(
            self.model,
            self._X_test,
            self._y_test,
        )
        
        # Cross-validation scores
        cv_results = cross_validate(self.model, self._X_train, self._y_train, cv=cv)
        self.metrics.update(cv_results)
        
        # Feature importance
        self.feature_importance = self._compute_feature_importance()
        
        logger.info(f"Training complete: R²={self.metrics['r2']:.4f}, "
                   f"RMSE={self.metrics['rmse']:.4f}")
        
        return self.metrics
    
    def _compute_feature_importance(self) -> Optional[Dict[str, float]]:
        """Compute feature importance from trained model."""
        if self.model is None:
            return None
        
        # Get the regressor from pipeline
        regressor = self.model.named_steps.get("regressor")
        
        importance = None
        
        # Tree-based models have feature_importances_
        if hasattr(regressor, "feature_importances_"):
            importance = regressor.feature_importances_
        
        # Linear models have coef_
        elif hasattr(regressor, "coef_"):
            # For polynomial features, importance is more complex
            if "poly" in self.model.named_steps:
                logger.info("Feature importance not directly interpretable for polynomial model")
                return None
            importance = np.abs(regressor.coef_)
        
        if importance is not None:
            # Handle case where importance length doesn't match features
            if len(importance) == len(self.features):
                return dict(zip(self.features, importance))
            else:
                logger.warning(f"Importance length ({len(importance)}) != features ({len(self.features)})")
        
        return None
    
    def predict(self, X: Union[np.ndarray, pd.DataFrame]) -> np.ndarray:
        """
        Make predictions with trained model.
        
        Args:
            X: Feature matrix or DataFrame
            
        Returns:
            Predicted values
        """
        if self.model is None:
            raise ValueError("Model not trained. Call train() first.")
        
        if isinstance(X, pd.DataFrame):
            X = X[self.features].values
        
        return self.model.predict(X)
    
    def save(self, filepath: Union[str, Path]) -> None:
        """Save trained model to file."""
        if self.model is None:
            raise ValueError("No model to save. Train first.")
        
        filepath = Path(filepath)
        filepath.parent.mkdir(parents=True, exist_ok=True)
        
        save_dict = {
            "model": self.model,
            "features": self.features,
            "target": self.target,
            "model_type": self.model_type,
            "metrics": self.metrics,
            "feature_importance": self.feature_importance,
        }
        
        joblib.dump(save_dict, filepath)
        logger.info(f"Model saved to {filepath}")
    
    @classmethod
    def load(cls, filepath: Union[str, Path]) -> "ModelTrainer":
        """Load trained model from file."""
        filepath = Path(filepath)
        
        save_dict = joblib.load(filepath)
        
        trainer = cls(
            features=save_dict["features"],
            target=save_dict["target"],
            model_type=save_dict["model_type"],
        )
        trainer.model = save_dict["model"]
        trainer.metrics = save_dict["metrics"]
        trainer.feature_importance = save_dict["feature_importance"]
        
        logger.info(f"Model loaded from {filepath}")
        return trainer


def train_all_targets(
    df: pd.DataFrame,
    targets: List[str] = None,
    regime: str = "Operational",
    model_type: str = "gradient_boosting",
    output_dir: Union[str, Path] = None,
) -> Dict[str, ModelTrainer]:
    """
    Train models for all target variables.
    
    Args:
        df: Input DataFrame
        targets: List of target columns (default: TPS, Latency, Energy)
        regime: Regime to train on
        model_type: Type of model
        output_dir: Directory to save models
        
    Returns:
        Dictionary mapping target names to trained ModelTrainer objects
    """
    if targets is None:
        targets = ["TPS_Committed", "Latency_Avg_s", "J_tx_Incremental"]
    
    # Filter to available targets
    targets = [t for t in targets if t in df.columns]
    
    trainers = {}
    
    for target in targets:
        logger.info(f"\n{'='*50}")
        logger.info(f"Training model for: {target}")
        logger.info(f"{'='*50}")
        
        trainer = ModelTrainer(target=target, model_type=model_type)
        trainer.train(df, regime=regime)
        trainers[target] = trainer
        
        if output_dir:
            output_path = Path(output_dir) / f"{target}_{model_type}.joblib"
            trainer.save(output_path)
    
    return trainers
