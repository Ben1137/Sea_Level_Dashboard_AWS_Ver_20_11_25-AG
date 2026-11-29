# backend/lambdas/get_predictions/main.py
import json
import logging
import sys
import os
import time
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from typing import Optional, Dict, List
from contextvars import ContextVar

# Free plan: forecasts are computed only from data before this time (today 00:00). Set per request
# by lambda_handler from "data_until" (added by app.py, never taken from the browser).
_DATA_UNTIL: ContextVar[Optional[datetime]] = ContextVar("data_until", default=None)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)  # defined before the optional imports that log

# Add paths for shared modules
current_dir = os.path.dirname(os.path.abspath(__file__))
backend_dir = os.path.join(current_dir, '..', '..')
sys.path.insert(0, backend_dir)

try:
    from shared.database import engine, db_manager
    from sqlalchemy import text
    DATABASE_AVAILABLE = True
except ImportError as e:
    print(f"[ERROR] Database import error in get_predictions: {e}")
    DATABASE_AVAILABLE = False

# Import Kalman filter module
try:
    from shared.kalman_filter import KalmanFilterSeaLevel, KalmanConfig
    KALMAN_AVAILABLE = True
except ImportError as e:
    KALMAN_AVAILABLE = False
    print(f"[WARNING] Kalman filter not available: {e}")

# Import fallback prediction libraries
try:
    from statsmodels.tsa.arima.model import ARIMA
    ARIMA_AVAILABLE = True
except ImportError:
    ARIMA_AVAILABLE = False
    print("[WARNING] ARIMA not available")

try:
    from prophet import Prophet
    PROPHET_AVAILABLE = True
except ImportError:
    PROPHET_AVAILABLE = False
    print("[WARNING] Prophet not available")

# Import baseline integration
try:
    from shared.baseline_integration import (
        integrate_with_kalman_filter,
        integrate_with_arima
    )
    BASELINE_INTEGRATION_AVAILABLE = True
except ImportError:
    logger.warning("Baseline integration not available for predictions")
    BASELINE_INTEGRATION_AVAILABLE = False


class _TTLCache:
    """Small bounded TTL cache for forecasts (one per process).

    The previous plain dict grew without limit (one entry per station × steps, steps up to 2000)
    and used timedelta.seconds, which wraps every 24 h, so day-old forecasts looked fresh again.
    """

    def __init__(self, ttl_seconds, max_entries):
        from collections import OrderedDict
        self.ttl, self.max = ttl_seconds, max_entries
        self._d = OrderedDict()

    def get(self, key):
        item = self._d.get(key)
        if item is None:
            return None
        stored, value = item
        if time.monotonic() - stored > self.ttl:
            self._d.pop(key, None)
            return None
        self._d.move_to_end(key)
        return value

    def set(self, key, value):
        self._d[key] = (time.monotonic(), value)
        self._d.move_to_end(key)
        while len(self._d) > self.max:
            self._d.popitem(last=False)

    def clear(self):
        self._d.clear()


CACHE_EXPIRY = 3600  # 1 hour
MODEL_CACHE = _TTLCache(CACHE_EXPIRY, max_entries=int(os.getenv("PREDICTION_CACHE_ENTRIES", "64")))


def get_prediction_data(station: str, days_back: int = 30) -> pd.DataFrame:
    """Get historical data for predictions"""
    if not DATABASE_AVAILABLE or not engine:
        return pd.DataFrame()
    
    try:
        end_date = _DATA_UNTIL.get() or datetime.now()
        start_date = end_date - timedelta(days=days_back)
        
        sql_query = '''
            SELECT m."Tab_DateTime", m."Tab_Value_mDepthC1"
            FROM "Monitors_effective" m
            JOIN "Locations" l ON m."Tab_TabularTag" = l."Tab_TabularTag"
            WHERE l."Station" = :station
            AND m."Tab_DateTime" >= :start_date
            AND m."Tab_DateTime" < :end_date
            AND m."Tab_Value_mDepthC1" IS NOT NULL
            ORDER BY m."Tab_DateTime"
        '''
        
        with engine.connect() as connection:
            result = connection.execute(text(sql_query), {
                'station': station,
                'start_date': start_date,
                'end_date': end_date
            })
            df = pd.DataFrame(result.fetchall())
            if not df.empty:
                df.columns = ['Tab_DateTime', 'Tab_Value_mDepthC1']
                df['Tab_DateTime'] = pd.to_datetime(df['Tab_DateTime'])
                # Clean data
                df = df.dropna()
                df = df[~df['Tab_Value_mDepthC1'].isin([np.inf, -np.inf])]
            return df
    except Exception as e:
        logger.error(f"Error getting prediction data: {e}")
        return pd.DataFrame()


def get_exogenous_data(station: str, days_back: int = 30) -> Optional[pd.DataFrame]:
    """
    Get exogenous variables (pressure, wind) for improved predictions
    Optional: implement if you have weather data available
    """
    # Placeholder for weather data retrieval
    # In production, fetch from weather API or database
    return None


def generate_simple_forecast(station: str, steps: int = 240) -> List[Dict]:
    """Generate simple forecast when advanced models fail"""
    try:
        df = get_prediction_data(station, days_back=7)
        if df.empty:
            logger.warning(f"No data available for simple forecast: {station}")
            return []
        
        # Use last value with small random variations
        last_value = df['Tab_Value_mDepthC1'].iloc[-1]
        last_time = df['Tab_DateTime'].iloc[-1]
        
        result = []
        for i in range(steps):
            # Add small tidal-like variation
            tidal_component = 0.05 * np.sin(2 * np.pi * i / 12.42)  # M2 tide
            noise = np.random.normal(0, 0.01)  # Small noise
            predicted_value = last_value + tidal_component + noise
            
            timestamp = last_time + timedelta(hours=i+1)
            result.append({
                'ds': timestamp.isoformat(),
                'yhat': float(predicted_value),
                'yhat_lower': float(predicted_value - 0.05),
                'yhat_upper': float(predicted_value + 0.05),
                'type': 'simple_forecast'
            })
        
        logger.info(f"Generated simple forecast for {station}: {len(result)} points")
        return result
        
    except Exception as e:
        logger.error(f"Simple forecast failed: {e}")
        return []


def kalman_predict(station: str, steps: int = 240) -> Optional[List[Dict]]:
    """
    Generate predictions using Kalman filter state-space model
    
    Args:
        station: Station identifier
        steps: Number of hours to forecast (default 240 = 10 days)
    
    Returns:
        List of predictions with timestamps and confidence intervals
    """
    if not KALMAN_AVAILABLE:
        logger.warning("Kalman filter not available, generating simple forecast")
        return generate_simple_forecast(station, steps)
    
    try:
        logger.info(f"Starting Kalman prediction for station={station}, steps={steps}")
        
        # Check cache
        cache_key = f"kalman_{station}_{steps}_{_DATA_UNTIL.get() or 'live'}"
        cached_result = MODEL_CACHE.get(cache_key)
        if cached_result is not None:
            logger.info(f"Using cached Kalman prediction for {station}")
            return cached_result
        
        # Get historical data (need more for Kalman filter)
        logger.info(f"Fetching historical data for {station}")
        df = get_prediction_data(station, days_back=60)
        logger.info(f"Retrieved {len(df)} data points for {station}")
        
        if df.empty or len(df) < 48:  # Need at least 2 days of hourly data
            logger.warning(f"Insufficient data for Kalman filter: {len(df)} points")
            return generate_simple_forecast(station, steps)
        
        # INTEGRATE BASELINE RULES HERE
        if BASELINE_INTEGRATION_AVAILABLE:
            try:
                df = integrate_with_kalman_filter(df, use_corrections=True)
                logger.info(f"Applied baseline corrections for Kalman training: {station}")
            except Exception as e:
                logger.warning(f"Baseline integration failed: {e}")
        
        # Configure model
        config = KalmanConfig(
            use_level=True,
            use_trend=True,
            use_seasonal=True,
            tidal_periods=[12.42, 12.00, 24.07, 25.82],  # Major tidal constituents
            use_exogenous=False  # Set to True if weather data available
        )
        
        # Initialize and fit model
        logger.info(f"Initializing Kalman model for {station}")
        kalman_model = KalmanFilterSeaLevel(config)
        
        # Get exogenous data if available
        exog = get_exogenous_data(station, days_back=60)
        
        # Fit model
        logger.info(f"Fitting Kalman model for {station}")
        kalman_model.fit(df, exog)
        logger.info(f"Kalman model fitted successfully for {station}")
        
        # Generate forecast
        logger.info(f"Generating forecast for {station}, steps={steps}")
        forecast_df = kalman_model.forecast(steps=steps, alpha=0.05)
        logger.info(f"Forecast generated: {len(forecast_df)} points")
        
        # Get nowcast (current filtered state)
        logger.info(f"Getting nowcast for {station}")
        nowcast = kalman_model.get_nowcast()
        
        # Decompose signal for diagnostics
        try:
            components = kalman_model.decompose()
            logger.info(f"Signal decomposition completed for {station}")
        except Exception as e:
            logger.warning(f"Signal decomposition failed for {station}: {e}")
        
        # Convert to JSON format
        logger.info(f"Converting forecast to JSON for {station}")
        result = kalman_model.to_json(forecast_df)
        logger.info(f"JSON conversion completed: {len(result)} forecast points")
        
        # Add nowcast to beginning
        result.insert(0, {
            'ds': nowcast['timestamp'],
            'yhat': nowcast['filtered_value'],
            'type': 'nowcast',
            'uncertainty': nowcast['uncertainty']
        })
        
        # Cache result
        MODEL_CACHE.set(cache_key, result)
        
        logger.info(f"Kalman filter prediction completed for {station}: "
                   f"{len(result)} points with confidence intervals")
        
        return result
        
    except Exception as e:
        logger.error(f"Kalman filter prediction failed for {station}: {e}")
        import traceback
        logger.error(f"Full traceback: {traceback.format_exc()}")
        return generate_simple_forecast(station, steps)


def arima_predict(station: str, steps: int = 240) -> Optional[List[float]]:
    """Generate ARIMA predictions (fallback method)"""
    if not ARIMA_AVAILABLE:
        logger.warning("ARIMA not available")
        return None
    
    try:
        df = get_prediction_data(station, days_back=30)
        if df.empty or len(df) < 24:
            logger.warning(f"Not enough data for ARIMA prediction: {len(df)} points")
            return None
        
        # INTEGRATE BASELINE RULES HERE
        if BASELINE_INTEGRATION_AVAILABLE:
            try:
                df = integrate_with_arima(df, use_corrections=True)
                logger.info(f"Applied baseline corrections for ARIMA training: {station}")
            except Exception as e:
                logger.warning(f"Baseline integration failed: {e}")
        
        # Resample to hourly
        df = df.set_index('Tab_DateTime')
        hourly_data = df['Tab_Value_mDepthC1'].resample('h').mean().fillna(method='ffill')
        
        # Fit ARIMA model
        model = ARIMA(hourly_data, order=(5, 1, 0))
        model_fit = model.fit()
        
        # Make predictions
        forecast = model_fit.forecast(steps=steps)
        
        # Convert to list format
        result = []
        last_date = hourly_data.index[-1]
        for i, value in enumerate(forecast):
            timestamp = last_date + timedelta(hours=i+1)
            result.append({
                'ds': timestamp.isoformat(),
                'yhat': float(value)
            })
        
        return result
        
    except Exception as e:
        logger.error(f"ARIMA prediction failed: {e}")
        return None


def prophet_predict(station: str, steps: int = 240) -> Optional[List[Dict]]:
    """Generate Prophet predictions (fallback method)"""
    if not PROPHET_AVAILABLE:
        logger.warning("Prophet not available")
        return None
    
    try:
        df = get_prediction_data(station, days_back=90)
        if df.empty or len(df) < 24:
            logger.warning(f"Not enough data for Prophet prediction: {len(df)} points")
            return None
        
        # Prepare data for Prophet
        prophet_df = pd.DataFrame({
            'ds': df['Tab_DateTime'],
            'y': df['Tab_Value_mDepthC1']
        })
        
        # Create and fit model
        model = Prophet(
            daily_seasonality=True,
            yearly_seasonality=False,
            changepoint_prior_scale=0.05
        )
        model.fit(prophet_df)
        
        # Make future dataframe
        future = model.make_future_dataframe(periods=steps, freq='H')
        forecast = model.predict(future)
        
        # Get only future predictions
        future_forecast = forecast[forecast['ds'] > prophet_df['ds'].max()]
        
        # Convert to required format
        result = []
        for _, row in future_forecast.iterrows():
            result.append({
                'ds': row['ds'].isoformat(),
                'yhat': float(row['yhat']),
                'yhat_lower': float(row.get('yhat_lower', row['yhat'])),
                'yhat_upper': float(row.get('yhat_upper', row['yhat']))
            })
        
        return result
        
    except Exception as e:
        logger.error(f"Prophet prediction failed: {e}")
        return None


def ensemble_predict(station: str, steps: int = 240) -> Optional[List[Dict]]:
    """
    Ensemble prediction combining multiple models
    Weighted average based on recent performance
    """
    predictions = {}
    weights = {}
    
    # Get predictions from all available models
    if KALMAN_AVAILABLE:
        kalman_pred = kalman_predict(station, steps)
        if kalman_pred:
            predictions['kalman'] = kalman_pred
            weights['kalman'] = 0.5  # Highest weight for Kalman
    
    if ARIMA_AVAILABLE:
        arima_pred = arima_predict(station, steps)
        if arima_pred:
            predictions['arima'] = arima_pred
            weights['arima'] = 0.3
    
    # Prophet removed - not suitable for sea level predictions
    
    if not predictions:
        return None
    
    # Normalize weights
    total_weight = sum(weights.values())
    weights = {k: v/total_weight for k, v in weights.items()}
    
    # Combine predictions
    ensemble_result = []
    for i in range(steps):
        combined = {'ds': None, 'yhat': 0, 'yhat_lower': 0, 'yhat_upper': 0}
        count = 0
        
        for model_name, preds in predictions.items():
            if i < len(preds):
                pred = preds[i]
                weight = weights[model_name]
                
                if combined['ds'] is None:
                    combined['ds'] = pred['ds']
                
                combined['yhat'] += pred.get('yhat', 0) * weight
                combined['yhat_lower'] += pred.get('yhat_lower', pred.get('yhat', 0)) * weight
                combined['yhat_upper'] += pred.get('yhat_upper', pred.get('yhat', 0)) * weight
                count += 1
        
        if count > 0:
            ensemble_result.append(combined)
    
    return ensemble_result


def normalize_model_name(model_name: str) -> str:
    """
    Normalize model names to handle variations from frontend.
    Maps 'kalman_filter' -> 'kalman' while preserving other model names.

    Args:
        model_name: Raw model name from request

    Returns:
        Normalized model name
    """
    model_mapping = {
        'kalman_filter': 'kalman',
        'kalman': 'kalman',
        'ensemble': 'ensemble',
        'arima': 'arima',
        'prophet': 'prophet',
        'all': 'all'
    }
    normalized = model_mapping.get(model_name, model_name)
    logger.info(f"Normalized model name: '{model_name}' -> '{normalized}'")
    return normalized


def lambda_handler(event, context):
    """Lambda handler for predictions - supports multiple stations"""
    try:
        # Parse parameters
        params = event.get('queryStringParameters') or {}
        logger.info(f"Received params: {params}")

        stations_param = params.get('stations') or params.get('station')
        raw_models = [m.strip().lower() for m in params.get('model', 'kalman').split(',')]
        # Normalize model names to handle frontend variations
        models = [normalize_model_name(m) for m in raw_models]
        steps = int(params.get('steps', 240))
        until = params.get('data_until')
        _DATA_UNTIL.set(datetime.fromisoformat(until) if until else None)
        
        logger.info(f"stations_param: {stations_param}")
        
        if not stations_param:
            logger.error("No station parameter found")
            return {
                "statusCode": 400,
                "headers": {
                    "Content-Type": "application/json",
                    "Access-Control-Allow-Origin": "*"
                },
                "body": json.dumps({"error": "Station parameter is required"})
            }
        
        # Support multiple stations separated by comma
        # Handle URL encoding
        import urllib.parse
        stations_param = urllib.parse.unquote(stations_param)
        stations = [s.strip() for s in stations_param.split(',')]
        logger.info(f"Generating predictions for stations={stations}, models={models}, steps={steps}")
        
        results = {}
        
        # Process each station
        for station in stations:
            station_results = {}
            
            # Primary: Use Kalman filter if requested
            if 'kalman' in models or 'all' in models:
                kalman_result = kalman_predict(station, steps)
                if kalman_result:
                    station_results['kalman'] = kalman_result
                else:
                    station_results['kalman'] = []
            
            # Ensemble prediction
            if 'ensemble' in models or 'all' in models:
                ensemble_result = ensemble_predict(station, steps)
                if ensemble_result:
                    station_results['ensemble'] = ensemble_result
                else:
                    station_results['ensemble'] = []
            
            # Fallback models
            if 'arima' in models or 'all' in models:
                arima_result = arima_predict(station, steps)
                if arima_result:
                    station_results['arima'] = arima_result
                else:
                    station_results['arima'] = []
            
            # Prophet removed - not suitable for sea level predictions
            
            # Add station metadata
            station_results['metadata'] = {
                'station': station,
                'generated_at': datetime.now().isoformat(),
                'forecast_hours': steps,
                'models_used': [k for k in station_results.keys() if k != 'metadata']
            }
            
            results[station] = station_results
        
        # Add global metadata
        results['global_metadata'] = {
            'stations': stations,
            'total_stations': len(stations),
            'generated_at': datetime.now().isoformat(),
            'forecast_hours': steps,
            'requested_models': models
        }
        
        return {
            "statusCode": 200,
            "headers": {
                "Content-Type": "application/json",
                "Access-Control-Allow-Origin": "*",
                "Access-Control-Allow-Methods": "GET, OPTIONS",
                "Access-Control-Allow-Headers": "Content-Type"
            },
            "body": json.dumps(results)
        }
        
    except Exception as e:
        logger.error(f"Error in predictions handler: {e}")
        return {
            "statusCode": 500,
            "headers": {
                "Content-Type": "application/json",
                "Access-Control-Allow-Origin": "*"
            },
            "body": json.dumps({"error": str(e)})
        }