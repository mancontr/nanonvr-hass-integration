"""Constants for the NanoNVR integration."""

from datetime import timedelta
import logging

DOMAIN = "nanonvr"
LOGGER = logging.getLogger(__package__)

CONF_ADDON_SLUG = "addon_slug"

MANUFACTURER = "NanoNVR"

# A motion event turns the motion sensor on for this long
MOTION_DURATION = timedelta(seconds=60)

# Waits between reconnection attempts to the event stream
RECONNECT_MIN_DELAY = 1
RECONNECT_MAX_DELAY = 60
