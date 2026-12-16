"""Constants for the EZVIZ Advanced integration."""

from datetime import timedelta

DOMAIN = "ezviz_advanced"
CONF_REGION = "region"
CONF_TOKEN = "token"
CONF_INSTALLATION_ID = "installation_id"
REGIONS = ("apiieu.ezvizlife.com", "apirus.ezvizru.com")
UPDATE_INTERVAL = timedelta(seconds=30)
HTTP_TIMEOUT = 10

CONF_COLOR_DISABLED_BULBS = "color_disabled_bulbs"
