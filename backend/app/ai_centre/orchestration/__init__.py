"""AI Centre orchestration contracts."""
__all__ = ["AICentreOrchestrator"]


def __getattr__(name: str):
    if name in __all__:
        from .orchestrators import AICentreOrchestrator

        return {
            "AICentreOrchestrator": AICentreOrchestrator,
        }[name]
    raise AttributeError(name)
