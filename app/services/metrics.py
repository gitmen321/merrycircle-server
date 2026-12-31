"""Reporting business calculations over repository-provided database aggregates."""

from app.repositories.metrics import MetricsRepository


async def statistics(repository, event_id=None, seed="all", date_from=None, date_to=None):
    result = await MetricsRepository.coerce(repository).aggregate(event_id, seed, date_from, date_to)
    money = result.pop("raw_money")
    gross_fees = result.pop("raw_gross_fees")
    fees = result.pop("raw_fees")
    refunds = result.pop("raw_refunds")
    result.update(
        gross_ticket_value_paise=money - gross_fees,
        refunds_paise=refunds,
        platform_fees_paise=fees,
        event_creation_fees_paise=0,
        organizer_proceeds_paise=money - refunds - fees,
        platform_revenue_paise=fees,
        simulated=True,
    )
    return result
