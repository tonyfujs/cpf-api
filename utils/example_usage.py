import sys
sys.path.insert(0, ".")

import pandas as pd
from data_inputs import load_data
from analysis   import preprocess_data

EXCEL_PATH = "./inputs/GRID_Master_Yemen_subset_with_aggregates.xlsx"

# Define globals
country_code = "PER"
benchmark     = "region" # "income_group" or "region"

# Load data
ds   = load_data(EXCEL_PATH)
data = ds["data"]
ref  = ds["ref"]
breakpoint()
# Compute results for plotting and tables
results = preprocess_data(data, ref, country_code=country_code, benchmark=benchmark)

# Tables output 

results["tables"].head()
results["bar_chart"].head()
results["bar_chart_sector_means"].head()
results["graphs"].head()


