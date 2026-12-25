"""Pipeline configuration. Every default is the value used in the VitalDB propofol work."""
from dataclasses import dataclass, field

@dataclass
class Config:
    fs: float = 128.0              # EEG sampling rate of the source, Hz
    highpass_hz: float = 0.5       # zero-phase Butterworth, order 2
    epoch_s: float = 5.0           # epoch length, s
    max_ptp_uv: float = 500.0      # epoch rejected above this peak-to-peak
    max_nan_frac: float = 0.1      # epoch rejected above this NaN fraction
    bands: dict = field(default_factory=lambda: {"delta": (0.3, 4.0), "theta": (4.0, 8.0),
                                                 "alpha": (8.0, 14.0), "beta": (14.0, 30.0)})
    exponent_band: tuple = (1.0, 40.0)   # 1/f fit range
    exponent_exclude: tuple = (7.0, 15.0)  # alpha peak excluded from the 1/f fit
    ke0_per_min: float = 0.26      # effect-site equilibration applied to the concentration series
    maintenance_dce_dt: float = 0.002    # ug/mL per epoch: maintenance mask threshold, on the lagged series
    min_epochs: int = 20           # minimum maintenance epochs per case
    min_quintile_epochs: int = 2   # a quintile must hold this many epochs to be used
    emax_bounds: tuple = (0.05, 30.0, 0.3, 6.0)  # ec50_lo, ec50_hi, hill_lo, hill_hi
    boot: int = 4000
    seed: int = 0
