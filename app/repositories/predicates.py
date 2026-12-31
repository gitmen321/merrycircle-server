from sqlalchemy import and_, or_

from app.database.models import Booking


def occupied_predicate(now):
    return or_(Booking.state == "CONFIRMED", and_(Booking.state == "HELD", Booking.hold_expires_at > now))
