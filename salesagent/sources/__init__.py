from . import agency_reviews, funding, hiring, jobboards, maps

SOURCES = {
    "maps": maps.hunt,
    "job_boards": jobboards.hunt,
    "hiring": hiring.hunt,
    "funding": funding.hunt,
    "agency_reviews": agency_reviews.hunt,
}
