"""Import every capability's models so Base.metadata knows all tables.

Alembic (migrations/env.py) and the test cleanup both rely on this.
"""

from app.accounts import models as accounts_models  # noqa: F401
from app.bookings import models as bookings_models  # noqa: F401
from app.listings import models as listings_models  # noqa: F401
from app.offers import models as offers_models  # noqa: F401
