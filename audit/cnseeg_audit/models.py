"""Model adapters: the thing under audit.

A model maps a concentration series to a predicted effect series on the same
epoch grid. Three built-ins cover the shapes a customer's own index usually
takes; a customer model can be supplied as a Python callable or a CSV of
pre-computed predictions.
"""
from __future__ import annotations

import numpy as np

from .metrics import emax


class Model:
    name = "model"
    kind = "builtin"

    def predict(self, ce, case_id=None, index=None):
        raise NotImplementedError

    def describe(self):
        return {"name": self.name, "kind": self.kind}


class EmaxModel(Model):
    kind = "emax"

    def __init__(self, ec50=2.2, hill=2.5, amp=-1.0, offset=0.0, name=None):
        self.ec50, self.hill, self.amp, self.offset = ec50, hill, amp, offset
        self.name = name or "emax(%.2f, %.2f)" % (ec50, hill)

    def predict(self, ce, case_id=None, index=None):
        return self.amp * emax(ce, self.ec50, self.hill) + self.offset

    def describe(self):
        d = Model.describe(self)
        d.update({"ec50": self.ec50, "hill": self.hill, "amp": self.amp, "offset": self.offset})
        return d


class LinearModel(Model):
    kind = "linear"

    def __init__(self, slope=-1.0, offset=0.0, name=None):
        self.slope, self.offset = slope, offset
        self.name = name or "linear(%.3f)" % slope

    def predict(self, ce, case_id=None, index=None):
        return self.slope * np.asarray(ce, dtype=float) + self.offset


class NullModel(Model):
    kind = "null"

    def __init__(self):
        self.name = "null"

    def predict(self, ce, case_id=None, index=None):
        return np.zeros_like(np.asarray(ce, dtype=float))


class LaggedModel(Model):
    """A model whose regressor carries a first-order lag the data may not have."""

    kind = "lagged"

    def __init__(self, inner, tau_epochs=3):
        self.inner, self.tau = inner, tau_epochs
        self.name = "%s+lag%d" % (inner.name, tau_epochs)

    def predict(self, ce, case_id=None, index=None):
        from .metrics import lag

        return self.inner.predict(lag(ce, self.tau))


class CallableModel(Model):
    """Wrap a customer's own Python function: fn(ce_array) -> effect_array."""

    kind = "callable"

    def __init__(self, fn, name="customer-callable"):
        self.fn, self.name = fn, name

    def predict(self, ce, case_id=None, index=None):
        out = np.asarray(self.fn(np.asarray(ce, dtype=float)), dtype=float)
        if out.shape != np.shape(ce):
            raise ValueError("model returned shape %s for input shape %s" % (out.shape, np.shape(ce)))
        return out
