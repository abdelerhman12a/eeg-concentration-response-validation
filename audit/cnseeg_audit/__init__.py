"""cnseeg-audit: bring-your-own-data audit harness for EEG drug-effect models.

The harness runs a fixed set of falsification gates over a customer's own
recordings and their own model output, and emits a machine-readable result
set plus a V&V 40 credibility matrix. It ships with a deterministic synthetic
benchmark so the gates can be exercised, and audited, without any data.
"""
__version__ = "0.1.0"
