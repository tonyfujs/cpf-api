I initially built the response of preprocess_data() to match the main tables available in the original Excel sheet, but I know realize it is a bit cumbersome, and that the outputs (and potentially the computations) could be much simpler. I want to modify the output, and rethink the computations (functions) from first principles so they are easier to follow, test, and understand.
1) From Tables to values
The current Tables output contains country and group_mean indicator values for the best_year, and the selected benchmark group. Instead, I want to replace it with a values output that would return country and group_mean indicator values for the best_year and all available benchmark groups. Summary of changes: names is more explicit (values instead of tables) and both group_mean benchmarks are included in the response
2) From bar_chart to percentile_rank_mean
This table can stay mostly the same. It already has the correct information, and the selected benchmark does not impact the result. The only addition needed are: direction and sub_category (as in the current graphs output) 
3) From bar_chart_sector_means to percentile_rank_sector_mean
This table can stay the same. It already has the correct information, and the selected benchmark does not impact the result
4) From graphs to distance
This table will now only display the benchmarking_score information (percentile_rank will be removed). benchmarking_score will be renamed to benchmark_score, and a new benchmark_type (income_group or region) will be added. 

Finally, I want to keep the current output and API endpoint for the time being, until the new implementation is fully tested and validated.