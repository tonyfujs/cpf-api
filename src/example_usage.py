import sys
sys.path.insert(0, ".")

import pandas as pd
from src.data_inputs import load_data, load_indicator_selection
from src.analysis   import preprocess_data
from src.dev        import compare_graphs_results

EXCEL_PATH = "./inputs/GRID_Master_Yemen_U3.xlsx"

# Define globals
country_code = "PER"
benchmark     = "income_group" # "income_group" or "region"

# Load data
ds   = load_data(EXCEL_PATH)
data = ds["data"]
ref  = ds["ref"]
# Load indicators
indicators = load_indicator_selection("./indicators.yaml")

# Compute results for plotting and tables
results = preprocess_data(data, ref, country_code=country_code, benchmark=benchmark, indicators=indicators)

# Check results against Excel reference
comparison = compare_graphs_results(results["graphs"], bnchmrk_path="./inputs/bchmrk.csv")

# Tables output 

results["tables"].head()
results["bar_chart"].head()
results["bar_chart_sector_means"].head()
results["graphs"].head()


# TESTS
indicator = "food_price_inflation"
year = 2001
ind_data = data[data["indicator_short"] == indicator]
year_data = data[data["year"] == year]

# # Trying to match Excel results
coverage = data.groupby("year").size()
# #coverage = ind_data.groupby("year")["country_code"].nunique()
# best_global_year = int(coverage.idxmax())


