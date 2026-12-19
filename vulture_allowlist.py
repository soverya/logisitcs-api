"""Names vulture reports as unused that are used by a framework, not called by our code.

Checked in task 6.0 of marketplace-core. Run `uv run vulture`; it must report nothing.
Add a name here only after confirming the framework uses it.
"""

# ruff: noqa: B018, F821
# FastAPI routes, called through the router.
read_me
register
read_listing
edit_listing
list_my_offers
read_offer
list_my_bookings

# Pydantic validators (@field_validator / @model_validator) and model configuration.
_._require_asyncpg
_._require_long_secret
_._route_endpoints_differ
_._window_is_ordered
_._weight_range_is_ordered
_._date_range_is_ordered
model_config

# Response fields serialized to JSON.
access_token
token_type
expires_in

# Enum members, referenced by value from requests and the database.
CARGO
CAPACITY
LTL
FTL

# Model columns, written by the database and migrations.
updated_at

# pytest: module marks and fixtures requested by name.
pytestmark
fixed_today
clean_env
seeded

# Throwaway routes and a payload field the tests register on a test app.
err_401
err_403
err_404
err_409
err_422
validate
probe
today_probe
weight
