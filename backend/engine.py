"""Prediction engine converting XAU/USD + USD/INR to expected TN 24K/22K rates."""

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

TROY_OUNCE_TO_GRAMS = 31.1034768
PURITY_22K_FACTOR = 0.916
SIGNAL_THRESHOLD_INR = 50.0


@dataclass(frozen=True)
class PredictionResult:
    """Computed gold rate breakdown and buy/wait recommendation."""

    base_24k_1g: float
    expected_24k_1g: float
    expected_22k_1g: float
    predicted_sovereign_8g: float
    diff_inr: float
    signal: str
    signal_code: str


@dataclass(frozen=True)
class CrossingEvaluation:
    """Result of exact Decimal bidirectional target crossing evaluation."""

    crossed_up: bool
    crossed_down: bool
    should_trigger: bool
    direction: str
    movement: float


def _to_decimal(val: float | int | str | Decimal) -> Decimal:
    return Decimal(str(val)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def evaluate_decimal_crossing(
    previous_price: float,
    current_price: float,
    target_price: float,
) -> CrossingEvaluation:
    """
    Evaluate bidirectional target crossing using exact Decimal arithmetic.
    Triggers when price reaches or jumps across target_price from either side.
    """
    prev = _to_decimal(previous_price)
    curr = _to_decimal(current_price)
    target = _to_decimal(target_price)

    crossed_up = prev < target and curr >= target
    crossed_down = prev > target and curr <= target
    should_trigger = crossed_up or crossed_down

    direction = ""
    if crossed_up:
        direction = "Upward"
    elif crossed_down:
        direction = "Downward"

    movement = float((curr - prev).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
    return CrossingEvaluation(
        crossed_up=crossed_up,
        crossed_down=crossed_down,
        should_trigger=should_trigger,
        direction=direction,
        movement=movement,
    )


def calculate_reference_baseline(
    reference_actual_22k: float,
    reference_xau_usd: float,
    reference_usd_inr: float,
    current_xau_usd: float,
    current_usd_inr: float,
) -> float | None:
    """
    Calculate reference-based baseline 22K rate from international gold movement in INR.
    Avoids double-counting currency movement, import duties, or local premiums.
    """
    if (
        reference_actual_22k <= 0
        or reference_xau_usd <= 0
        or reference_usd_inr <= 0
        or current_xau_usd <= 0
        or current_usd_inr <= 0
    ):
        return None

    reference_gold_inr = (reference_xau_usd * reference_usd_inr) / TROY_OUNCE_TO_GRAMS
    current_gold_inr = (current_xau_usd * current_usd_inr) / TROY_OUNCE_TO_GRAMS
    if reference_gold_inr <= 0:
        return None

    market_movement_pct = (current_gold_inr / reference_gold_inr) - 1.0
    baseline_predicted_22k = reference_actual_22k * (1.0 + market_movement_pct)
    return round(baseline_predicted_22k, 2)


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
      1. base_24k_1g = (xau_usd / 31.1034768) * usd_inr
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

    rounded_22k = round(expected_22k_1g, 2)
    return PredictionResult(
        base_24k_1g=round(base_24k_1g, 2),
        expected_24k_1g=round(expected_24k_1g, 2),
        expected_22k_1g=rounded_22k,
        predicted_sovereign_8g=round(rounded_22k * 8.0, 2),
        diff_inr=round(diff_inr, 2),
        signal=signal,
        signal_code=signal_code,
    )
