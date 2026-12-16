"""Prediction engine converting XAU/USD + USD/INR to expected TN 24K/22K rates."""

from dataclasses import dataclass

TROY_OUNCE_TO_GRAMS = 31.1035
PURITY_22K_FACTOR = 0.916
SIGNAL_THRESHOLD_INR = 50.0


@dataclass(frozen=True)
class PredictionResult:
    """Computed gold rate breakdown and buy/wait recommendation."""

    base_24k_1g: float
    expected_24k_1g: float
    expected_22k_1g: float
    diff_inr: float
    signal: str
    signal_code: str


def calculate_prediction(
    xau_usd: float,
    usd_inr: float,
    current_tn_22k_rate: float,
    customs_duty_pct: float = 6.0,
    local_premium_pct: float = 1.8,
    calibration_offset_inr: float = 0.0,
) -> PredictionResult:
    """
    Calculate expected Tamil Nadu 24K and 22K 1g gold rates and generate a signal.

    Formula:
      1. base_24k_1g = (xau_usd / 31.1035) * usd_inr
      2. expected_24k_1g = base_24k_1g * (1 + customs_duty_pct/100) * (1 + local_premium_pct/100)
                           + calibration_offset_inr
      3. expected_22k_1g = expected_24k_1g * 0.916
      4. diff_inr = expected_22k_1g - current_tn_22k_rate
    """
    base_24k_1g = (xau_usd / TROY_OUNCE_TO_GRAMS) * usd_inr
    landed_with_duty = base_24k_1g * (1.0 + customs_duty_pct / 100.0)
    expected_24k_1g = (
        landed_with_duty * (1.0 + local_premium_pct / 100.0) + calibration_offset_inr
    )
    expected_22k_1g = expected_24k_1g * PURITY_22K_FACTOR
    diff_inr = expected_22k_1g - current_tn_22k_rate

    if diff_inr <= -SIGNAL_THRESHOLD_INR:
        signal = "WAIT (Likely to drop)"
        signal_code = "WAIT"
    elif diff_inr >= SIGNAL_THRESHOLD_INR:
        signal = "BUY NOW (Likely to rise)"
        signal_code = "BUY"
    else:
        signal = "NEUTRAL (Stable)"
        signal_code = "NEUTRAL"

    return PredictionResult(
        base_24k_1g=round(base_24k_1g, 2),
        expected_24k_1g=round(expected_24k_1g, 2),
        expected_22k_1g=round(expected_22k_1g, 2),
        diff_inr=round(diff_inr, 2),
        signal=signal,
        signal_code=signal_code,
    )
