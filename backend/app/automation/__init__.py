from .base import ATSAutomation
from .greenhouse import GreenhouseAutomation
from .lever import LeverAutomation
from .workday import WorkdayAutomation

_REGISTRY: dict[str, type[ATSAutomation]] = {
    "greenhouse": GreenhouseAutomation,
    "lever": LeverAutomation,
    # Workday support is partial (single-step only) -- see
    # automation/workday.py's module docstring before relying on it.
    "workday": WorkdayAutomation,
}


def get_automation(ats: str) -> ATSAutomation:
    cls = _REGISTRY.get(ats)
    if not cls:
        raise ValueError(
            f"No automation module for ATS '{ats}'. Supported: {list(_REGISTRY)}"
        )
    return cls()
