"""Import every capability's models so Base.metadata knows all tables.

Alembic (migrations/env.py) and the test cleanup both rely on this.
"""

from app.accounts import models as accounts_models  # noqa: F401
