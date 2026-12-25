"""cnseeg - concentration-attributable EEG drug-effect validation harness."""
__version__ = "0.1.0"
from .config import Config
from .features import epoch_features
from .estimators import estimate_case, fit_emax, emax_pred, TARGETS
from .stats import summarise
