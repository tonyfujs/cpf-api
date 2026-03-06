import sys
sys.path.insert(0, ".")

import pandas as pd
from data_inputs import load_data
from analysis   import preprocess_data

EXCEL_PATH = "./inputs/GRID_Master_Yemen_U2.xlsx"

# Define globals
country_code = "PER"
benchmark     = "income_group" # "income_group" or "region"

# Load data
ds   = load_data(EXCEL_PATH)
data = ds["data"]
ref  = ds["ref"]

# Compute results for plotting and tables
results = preprocess_data(data, ref, country_code=country_code, benchmark=benchmark)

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


