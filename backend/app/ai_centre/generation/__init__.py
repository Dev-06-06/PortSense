"""Answer generation contracts."""
__all__ = ["ProviderAnswerGenerator", "GenerationError"]


def __getattr__(name: str):
    if name in __all__:
        from .generator import GenerationError, ProviderAnswerGenerator

        return {
            "ProviderAnswerGenerator": ProviderAnswerGenerator,
            "GenerationError": GenerationError,
        }[name]
    raise AttributeError(name)
