* best_year_global: Source of discrepancy. The Excel formula count the empty cells in the coverage. 
Commented out line in load_raw_data() to check if results match after that, and if this is the only source of discrepancy.
CAUTION: This is computed on all indicators, independently of the indicators selected for the analysis.

* benchmarkig score: Different formula for water stress (1 - result) in Query_Max_Country_Year sheet, col AC

* `civic_space_index` percentile rank discrepancy
   Try fixing with https://github.com/WB-DECIS/cpf-api/pull/4 Modifying utils.py on line 66

#