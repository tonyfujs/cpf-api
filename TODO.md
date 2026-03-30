I previously committed an incorrect fix where I replaced the country_best_year by the global_best_year in the computations of percentile_rank and percentile_rank_sector_mean tables. country_best_year was indeed the correct year to use for these computations. The logic is described below:

## STEP 1
Each country's value is pulled from the most recent year that country has data for that specific indicator. So if Peru's most recent food price inflation data is from 2025, Peru gets its 2025 value. If another country only has data up to 2021, it gets its 2021 value. There is one exception: if the most recent year has fewer than 80 (MIN_YEAR_CUTOFF) countries with data globally, the system instead averages that country's values across all years after 2010 (MIN_COUNTRIES_FOR_LATEST), rather than pinning to a single year. This handles indicators where recent data is sparse.

## STEP 2
The group average is computed from those same per-country values — so it inherits the same year logic as the selected country. The "High income group average" is the average of each HIC country's most recent available value, where "most recent" means something different for each country.