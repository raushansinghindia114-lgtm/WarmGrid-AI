# Data provenance

## Simulated fixtures

[The seed generator](../backend/app/seed.py) uses fixed UUIDs, a fixed clock and a seeded random generator. It places fictional shelters and requests near coarse Delhi neighborhood anchors. Coordinates, descriptions, accessibility, volunteer labels, distances and capacities are simulated. The application accepts only records marked `SIMULATED`. Never add real personal data.

## DUSIB snapshot

[Delhi Urban Shelter Improvement Board](https://delhishelterboard.in/occupancy-report/) publishes day and night occupancy by shelter code. The report checked on December 17, 2026 at report time 07:45:12 UTC contained 382 distinct NS codes, December 10–16 observations and 5,348 potential measurements. Of those, 3,080 were numeric and 2,268 were missing. Counts and dates change as the report rolls forward.

[The importer](../scripts/import_dusib.py) keeps source dates in Delhi local time, interprets unlabeled clock times as Asia/Kolkata and normalizes timestamps to UTC. It preserves leading zeros, missing readings and counts above capacity. It does not estimate coordinates, accessibility, facilities or present-day vacancies. Only location link text is used from the location column. Embedded contact tables and reporter names are excluded.

The output is an isolated JSON snapshot. Git ignores this directory except this guide. Keep raw reports and normalized outputs out of source control.
