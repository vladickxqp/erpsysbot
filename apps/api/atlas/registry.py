"""Import every model and job handler so SQLAlchemy metadata and the job registry are complete."""


def load_modules() -> None:
    import atlas.ai.models  # noqa: F401
    import atlas.core.ratelimit  # noqa: F401
    import atlas.jobs.models  # noqa: F401
    import atlas.modules.identity.models  # noqa: F401
