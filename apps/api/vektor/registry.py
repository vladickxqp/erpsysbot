"""Import every model and job handler so SQLAlchemy metadata and the job registry are complete."""


def load_modules() -> None:
    import vektor.ai.models  # noqa: F401
    import vektor.core.ratelimit  # noqa: F401
    import vektor.jobs.models  # noqa: F401
    import vektor.modules.identity.models  # noqa: F401
    import vektor.modules.marketdata.jobs  # noqa: F401 - job handler
    import vektor.modules.marketdata.models  # noqa: F401
