import pandas as pd


def compare_graphs_results(
    graphs: pd.DataFrame,
    bnchmrk_path: str = "./inputs/bnchmrk.csv",
) -> pd.DataFrame:
    """
    Compare the graphs output of preprocess_data() against a reference CSV.

    Parameters
    ----------
    graphs        : the "graphs" DataFrame from preprocess_data()
    bnchmrk_path  : path to the reference CSV; must contain at least
                    indicator_short, benchmarking_score, percentile_rank

    Returns
    -------
    DataFrame with the original columns from both sources, plus:
        benchmarking_score_diff   = graphs value − reference value
        percentile_rank_diff      = graphs value − reference value
    """
    ref = pd.read_csv(bnchmrk_path)

    # Normalise column names to lower-snake-case
    ref.columns = ref.columns.str.strip().str.lower().str.replace(" ", "_")

    # Rename reference score columns to avoid clash on merge
    ref = ref.rename(columns={
        "benchmarking_score": "benchmarking_score_ref",
        "percentile_rank":    "percentile_rank_ref",
    })

    merged = graphs.merge(ref, on="indicator_short", how="outer", suffixes=("", "_ref"))

    merged["benchmarking_score_diff"] = (
        merged["benchmarking_score"] - merged["benchmarking_score_ref"]
    )
    merged["percentile_rank_diff"] = (
        merged["percentile_rank"] - merged["percentile_rank_ref"]
    )

    col_order = [
        "sector", "indicator_short", "indicator_full", "direction",
        "benchmarking_score", "benchmarking_score_ref", "benchmarking_score_diff",
        "percentile_rank",    "percentile_rank_ref",    "percentile_rank_diff",
    ]
    # Only keep columns that actually exist after merge
    col_order = [c for c in col_order if c in merged.columns]

    return merged[col_order].sort_values(["sector", "indicator_short"]).reset_index(drop=True)