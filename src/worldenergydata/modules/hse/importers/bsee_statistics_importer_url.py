"""Read BSEE's published offshore incident statistics by reporting period."""

from worldenergydata.hse.importers.bsee_statistics_importer import (
    BSEEStatisticsImporter,
)
from worldenergydata.hse.importers.bsee_statistics_importer_url import (
    BSEEStatisticsImporterURL as PackagedStatisticsImporterURL,
)
from worldenergydata.hse.incident_statistics import LISTING_URL


class BSEEStatisticsImporterURL(BSEEStatisticsImporter):
    """Fetch public totals. They lack the operator required for database import."""

    BSEE_INCIDENT_STATS_URL = LISTING_URL

    def __init__(self, db_session, use_optimized: bool = True):
        super().__init__(db_session)
        self.use_optimized = use_optimized

    def fetch_data(self) -> list[dict]:
        return PackagedStatisticsImporterURL.fetch_public_totals()
