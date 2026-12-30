from __future__ import annotations

import logging

from ..settings import Settings
from .base import AnalyticsProvider
from .buffer import BufferAnalyticsClient
from .instagram import InstagramAnalyticsClient

logger = logging.getLogger(__name__)


class AnalyticsRegistry:
    """Builds an AnalyticsProvider from configuration, or None if disabled."""

    @staticmethod
    def build_provider(settings: Settings | None = None) -> AnalyticsProvider | None:
        if settings is None:
            from ..settings import current_settings

            settings = current_settings()

        # Prefer first-party Instagram Insights when configured. Buffer API metrics remain experimental.
        if (
            settings.instagram_analytics_enabled
            and settings.instagram_access_token
            and settings.instagram_account_id
        ):
            logger.info("Instagram Graph API analytics enabled")
            return InstagramAnalyticsClient(
                access_token=settings.instagram_access_token,
                account_id=settings.instagram_account_id,
                api_version=settings.instagram_api_version,
            )

        if settings.buffer_access_token:
            logger.info("Buffer experimental analytics enabled")
            return BufferAnalyticsClient(access_token=settings.buffer_access_token)

        if settings.instagram_analytics_enabled:
            logger.warning(
                "INSTAGRAM_ANALYTICS_ENABLED is true but token/account are unset; analytics disabled"
            )
        return None
