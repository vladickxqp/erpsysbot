"""Import every model and job handler so SQLAlchemy metadata and the job registry are complete."""


def load_modules() -> None:
    import vektor.ai.models  # noqa: F401
    import vektor.core.ratelimit  # noqa: F401
    import vektor.jobs.models  # noqa: F401
    import vektor.modules.admin.models  # noqa: F401
    import vektor.modules.backtest.models  # noqa: F401
    import vektor.modules.backtest.service  # noqa: F401 - job handler
    import vektor.modules.bot.models  # noqa: F401
    import vektor.modules.bot.service  # noqa: F401 - job handler
    import vektor.modules.exchange.models  # noqa: F401
    import vektor.modules.identity.models  # noqa: F401
    import vektor.modules.marketdata.derivatives  # noqa: F401 - job handler
    import vektor.modules.marketdata.jobs  # noqa: F401 - job handler
    import vektor.modules.marketdata.models  # noqa: F401
    import vektor.modules.notify.models  # noqa: F401
    import vektor.modules.notify.service  # noqa: F401 - job handler
    import vektor.modules.research.discovery  # noqa: F401 - job handler
    import vektor.modules.research.manage  # noqa: F401 - job handler
    import vektor.modules.research.models  # noqa: F401
    import vektor.modules.research.service  # noqa: F401 - job handler
    import vektor.modules.sentiment.models  # noqa: F401
    import vektor.modules.sentiment.service  # noqa: F401 - job handler
    import vektor.modules.signals.models  # noqa: F401
    import vektor.modules.signals.service  # noqa: F401 - job handler
    import vektor.modules.watch.models  # noqa: F401
    import vektor.modules.watch.service  # noqa: F401 - job handler
