"""The planner's own read-only connection to BisTrack's hosted API (Session 2).

See docs/bistrack-api.md. Only three endpoints may ever be called (see
bistrack.client.ALLOWED_ENDPOINTS) and only the SmartViews in
bistrack.client.ALLOWED_SMARTVIEW_IDS.
"""

__version__ = "0.1.0"
