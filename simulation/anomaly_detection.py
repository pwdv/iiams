"""Train and use the Isolation Forest sensor anomaly model."""

import logging
import math
import os
from pathlib import Path

from django.conf import settings

logger = logging.getLogger(__name__)

FEATURE_NAMES = ('temperature', 'vibration')
_cached_model_path = None
_cached_model_modified_at = None
_cached_model = None


class InsufficientTrainingData(ValueError):
    """Raised when there are too few usable readings to train the model."""


def train_anomaly_model(readings):
    """Fit and save an Isolation Forest from known-normal historical readings."""
    features = []
    for temperature, vibration in readings:
        if _valid_reading(temperature, vibration):
            features.append([float(temperature), float(vibration)])

    minimum_samples = settings.AI_ANOMALY_MIN_TRAINING_SAMPLES
    if len(features) < minimum_samples:
        raise InsufficientTrainingData(
            f'Need at least {minimum_samples} valid readings; found {len(features)}.'
        )

    contamination = settings.AI_ANOMALY_CONTAMINATION
    if not 0 < contamination <= 0.5:
        raise ValueError('AI_ANOMALY_CONTAMINATION must be greater than 0 and at most 0.5.')

    from joblib import dump
    from sklearn.ensemble import IsolationForest

    model = IsolationForest(
        n_estimators=100,
        contamination=contamination,
        random_state=42,
    )
    model.fit(features)

    model_path = Path(settings.AI_ANOMALY_MODEL_PATH)
    model_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = model_path.with_suffix(model_path.suffix + '.tmp')
    try:
        dump({'model': model, 'features': FEATURE_NAMES}, temporary_path)
        os.replace(temporary_path, model_path)
    finally:
        if temporary_path.exists():
            temporary_path.unlink()

    _clear_model_cache()
    return len(features)


def predict_anomaly(temperature, vibration):
    """Return True/False when a model is available, otherwise None."""
    if not _valid_reading(temperature, vibration):
        return None

    model = _load_model()
    if model is None:
        return None

    try:
        return bool(model.predict([[float(temperature), float(vibration)]])[0] == -1)
    except Exception:
        logger.exception('Isolation Forest could not evaluate a sensor reading.')
        return None


def _load_model():
    global _cached_model_path, _cached_model_modified_at, _cached_model

    model_path = Path(settings.AI_ANOMALY_MODEL_PATH)
    try:
        modified_at = model_path.stat().st_mtime_ns
    except OSError:
        modified_at = None

    if str(model_path) == _cached_model_path and modified_at == _cached_model_modified_at:
        return _cached_model

    _cached_model_path = str(model_path)
    _cached_model_modified_at = modified_at
    _cached_model = None
    if modified_at is None:
        logger.info('No trained Isolation Forest model found at %s.', model_path)
        return None

    try:
        from joblib import load

        saved_model = load(model_path)
        if saved_model.get('features') != FEATURE_NAMES:
            raise ValueError('Saved model feature names do not match the current sensor inputs.')
        _cached_model = saved_model['model']
    except Exception:
        logger.exception('Could not load the Isolation Forest model from %s.', model_path)

    return _cached_model


def _valid_reading(temperature, vibration):
    try:
        return math.isfinite(float(temperature)) and math.isfinite(float(vibration))
    except (TypeError, ValueError):
        return False


def _clear_model_cache():
    global _cached_model_path, _cached_model_modified_at, _cached_model
    _cached_model_path = None
    _cached_model_modified_at = None
    _cached_model = None
