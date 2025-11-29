# app.py
import io
import pandas as pd
import numpy as np
import streamlit as st
import altair as alt

st.set_page_config(
    page_title="Serverless FinOps Dashboard",
    layout="wide"
)

st.title("Serverless Computing Cost Analysis – RetailNova")
st.caption("INFO49971 – FinOps at Scale for Serverless Applications")

@st.cache_data
def load_data(file):
    # Accept either a filepath (string) or an uploaded file (Streamlit)
    if isinstance(file, str):
        with open(file, encoding="utf-8") as f:
            text = f.read()
    else:
        # Streamlit UploadedFile or similar
        content = file.read()
        try:
            text = content.decode("utf-8")
        except AttributeError:
            text = str(content)

    # Clean up lines
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not lines:
        raise ValueError("CSV file is empty.")

    first = lines[0]

    # Special case: each entire row is quoted like "a,b,c"
    if first.startswith('"') and first.endswith('"') and first.count('"') == 2:
        # Strip outer quotes from each line and split by comma
        rows = [ln.strip().strip('"') for ln in lines]
        header = rows[0].split(",")
        data_rows = [r.split(",") for r in rows[1:]]
        df = pd.DataFrame(data_rows, columns=header)
    else:
        # Normal CSV
        df = pd.read_csv(io.StringIO(text))

    # Convert numeric columns
    numeric_cols = [
        "InvocationsPerMonth",
        "AvgDurationMs",
        "MemoryMB",
        "ColdStartRate",
        "ProvisionedConcurrency",
        "GBSeconds",
        "DataTransferGB",
        "CostUSD",
    ]
    for col in numeric_cols:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    # Derived columns (same as before)
    if "AvgDurationMs" in df.columns:
        df["DurationSeconds"] = df["AvgDurationMs"] / 1000.0
    if "InvocationsPerMonth" in df.columns and "CostUSD" in df.columns:
        df["CostPerInvocation"] = df["CostUSD"] / df["InvocationsPerMonth"].replace(0, np.nan)
    if "GBSeconds" in df.columns and "CostUSD" in df.columns:
        df["CostPerGBSecond"] = df["CostUSD"] / df["GBSeconds"].replace(0, np.nan)

    return df

# --- Data loading ---
uploaded = st.sidebar.file_uploader("Upload Serverless_Data.csv", type=["csv"])
if uploaded is not None:
    df = load_data(uploaded)
else:
    try:
        df = load_data("Serverless_Data.csv")
    except FileNotFoundError:
        st.error(
            "Could not find `Serverless_Data.csv`. Upload the file using the sidebar."
        )
        st.stop()

# --- Sidebar filters ---
st.sidebar.header("Filters")

envs = sorted(df["Environment"].dropna().unique().tolist())
selected_env = st.sidebar.multiselect(
    "Environment",
    options=envs,
    default=envs,
)

min_mem = int(df["MemoryMB"].min())
max_mem = int(df["MemoryMB"].max())
memory_range = st.sidebar.slider(
    "Memory (MB)",
    min_value=min_mem,
    max_value=max_mem,
    value=(min_mem, max_mem),
)

min_cost = float(df["CostUSD"].min())
max_cost = float(df["CostUSD"].max())
cost_range = st.sidebar.slider(
    "Monthly Cost (USD)",
    min_value=float(round(min_cost, 2)),
    max_value=float(round(max_cost, 2)),
    value=(float(round(min_cost, 2)), float(round(max_cost, 2))),
)

name_search = st.sidebar.text_input(
    "Search by Function Name (contains)",
    value="",
)

# apply filters
filtered = df.copy()
if selected_env:
    filtered = filtered[filtered["Environment"].isin(selected_env)]

filtered = filtered[
    (filtered["MemoryMB"].between(memory_range[0], memory_range[1]))
    & (filtered["CostUSD"].between(cost_range[0], cost_range[1]))
]

if name_search.strip():
    mask = filtered["FunctionName"].str.contains(name_search.strip(), case=False, na=False)
    filtered = filtered[mask]

if filtered.empty:
    st.warning("No data after applying filters. Relax the filters in the sidebar.")
    st.stop()

# --- Overview tab ---
tab_overview, tab_ex1, tab_ex2, tab_ex3, tab_ex4, tab_ex5, tab_ex6 = st.tabs(
    [
        "Overview",
        "Ex 1 – Top Cost Contributors",
        "Ex 2 – Memory Right-Sizing",
        "Ex 3 – Provisioned Concurrency",
        "Ex 4 – Low-Value Workloads",
        "Ex 5 – Cost Forecasting",
        "Ex 6 – Containerization Candidates",
    ]
)

with tab_overview:
    st.subheader("Filtered Dataset Overview")

    c1, c2, c3, c4 = st.columns(4)
    total_cost = filtered["CostUSD"].sum()
    total_invocations = filtered["InvocationsPerMonth"].sum()
    total_data = filtered["DataTransferGB"].sum()
    avg_cost_per_inv = (
        total_cost / total_invocations if total_invocations > 0 else np.nan
    )

    c1.metric("Total Monthly Cost (USD)", f"${total_cost:,.2f}")
    c2.metric("Total Invocations / Month", f"{int(total_invocations):,}")
    c3.metric("Total Data Transfer (GB)", f"{total_data:,.2f}")
    c4.metric(
        "Avg Cost per Invocation",
        "N/A" if pd.isna(avg_cost_per_inv) else f"${avg_cost_per_inv:.6f}",
    )

    st.markdown("### Cost by Environment (filtered)")
    cost_by_env = (
        filtered.groupby("Environment", as_index=False)["CostUSD"].sum()
    )
    chart_env = (
        alt.Chart(cost_by_env)
        .mark_bar()
        .encode(
            x="Environment:N",
            y="CostUSD:Q",
            tooltip=["Environment", alt.Tooltip("CostUSD:Q", format="$.2f")],
        )
        .properties(height=300)
    )
    st.altair_chart(chart_env, use_container_width=True)

    st.markdown("### Raw Data (after filters)")
    st.dataframe(filtered.sort_values("CostUSD", ascending=False))

# --- Exercise 1: Top cost contributors & cost vs invocations ---
with tab_ex1:
    st.subheader("Exercise 1 – Identify Top Cost Contributors")

    work = filtered.sort_values("CostUSD", ascending=False).copy()
    total_cost = work["CostUSD"].sum()
    if total_cost > 0:
        work["CostSharePct"] = work["CostUSD"].cumsum() / total_cost * 100
    else:
        work["CostSharePct"] = 0

    threshold = st.slider(
        "Cost coverage threshold (Pareto)",
        min_value=50,
        max_value=100,
        value=80,
        step=5,
        help="Which percentage of cost you want to cover (e.g., 80% for top contributors).",
    )
    top_contributors = work[work["CostSharePct"] <= threshold]

    st.markdown(f"**Functions contributing to ~{threshold}% of total spend:**")
    st.dataframe(
        top_contributors[
            [
                "FunctionName",
                "Environment",
                "CostUSD",
                "CostSharePct",
                "InvocationsPerMonth",
            ]
        ]
    )

    st.markdown("### Cost vs Invocations Scatter")
    cost_inv_chart = (
        alt.Chart(filtered)
        .mark_circle(size=80, opacity=0.8)
        .encode(
            x=alt.X("InvocationsPerMonth:Q", title="Invocations per Month"),
            y=alt.Y("CostUSD:Q", title="Monthly Cost (USD)"),
            tooltip=[
                "FunctionName",
                "Environment",
                alt.Tooltip("InvocationsPerMonth:Q", format=","),
                alt.Tooltip("CostUSD:Q", format="$.2f"),
            ],
            color="Environment:N",
        )
        .interactive()
    )
    st.altair_chart(cost_inv_chart, use_container_width=True)

# --- Exercise 2: Memory right-sizing ---
with tab_ex2:
    st.subheader("Exercise 2 – Memory Right-Sizing")

    st.write(
        "Look for functions with short duration but high memory. "
        "Assume cost scales roughly linearly with allocated memory."
    )

    max_short_ms = st.slider(
        "Max duration for 'short' function (ms)",
        min_value=100,
        max_value=int(filtered["AvgDurationMs"].max()),
        value=800,
        step=100,
    )
    min_high_mem = st.slider(
        "Minimum memory considered 'high' (MB)",
        min_value=min_mem,
        max_value=max_mem,
        value=1024,
        step=128,
    )
    reduction_pct = st.slider(
        "Hypothetical memory reduction (%)",
        min_value=10,
        max_value=75,
        value=50,
        step=5,
    )

    mem_candidates = filtered[
        (filtered["AvgDurationMs"] <= max_short_ms)
        & (filtered["MemoryMB"] >= min_high_mem)
    ].copy()

    if not mem_candidates.empty:
        mem_candidates["RecommendedMemoryMB"] = (
            mem_candidates["MemoryMB"] * (1 - reduction_pct / 100.0)
        ).astype(int)
        # simple proportional cost estimate
        mem_candidates["NewCostEstimateUSD"] = (
            mem_candidates["CostUSD"]
            * (mem_candidates["RecommendedMemoryMB"] / mem_candidates["MemoryMB"])
        )
        mem_candidates["MonthlySavingsUSD"] = (
            mem_candidates["CostUSD"] - mem_candidates["NewCostEstimateUSD"]
        )

        st.markdown("**Right-sizing candidates (short duration, high memory):**")
        st.dataframe(
            mem_candidates[
                [
                    "FunctionName",
                    "Environment",
                    "AvgDurationMs",
                    "MemoryMB",
                    "CostUSD",
                    "RecommendedMemoryMB",
                    "NewCostEstimateUSD",
                    "MonthlySavingsUSD",
                ]
            ].sort_values("MonthlySavingsUSD", ascending=False)
        )

        st.markdown("### Potential Monthly Savings by Function")
        savings_chart = (
            alt.Chart(mem_candidates)
            .mark_bar()
            .encode(
                x=alt.X("FunctionName:N", sort="-y"),
                y=alt.Y("MonthlySavingsUSD:Q", title="Estimated Savings (USD)"),
                tooltip=[
                    "FunctionName",
                    alt.Tooltip("MonthlySavingsUSD:Q", format="$.2f"),
                ],
            )
            .properties(height=300)
        )
        st.altair_chart(savings_chart, use_container_width=True)
    else:
        st.info("No functions matched the right-sizing criteria with current filters.")

# --- Exercise 3: Provisioned Concurrency optimization ---
with tab_ex3:
    st.subheader("Exercise 3 – Provisioned Concurrency Optimization")

    st.write(
        "Goal: Compare cold start rate vs provisioned concurrency and "
        "flag functions where provisioned concurrency might be unnecessary."
    )

    min_pc = st.slider(
        "Minimum Provisioned Concurrency to flag",
        min_value=int(filtered["ProvisionedConcurrency"].min()),
        max_value=int(filtered["ProvisionedConcurrency"].max()),
        value=int(filtered["ProvisionedConcurrency"].min()),
    )
    max_cold_rate = st.slider(
        "Max cold start rate (%) for 'over-provisioned' functions",
        min_value=0,
        max_value=100,
        value=10,
        step=1,
    )

    pc_candidates = filtered[
        (filtered["ProvisionedConcurrency"] >= min_pc)
        & (filtered["ColdStartRate"] <= max_cold_rate)
    ].copy()

    st.markdown("### Cold Start Rate vs Provisioned Concurrency")
    pc_chart = (
        alt.Chart(filtered)
        .mark_circle(size=80, opacity=0.8)
        .encode(
            x=alt.X("ProvisionedConcurrency:Q", title="Provisioned Concurrency Units"),
            y=alt.Y("ColdStartRate:Q", title="Cold Start Rate (%)"),
            color="Environment:N",
            tooltip=[
                "FunctionName",
                "Environment",
                "ProvisionedConcurrency",
                "ColdStartRate",
                alt.Tooltip("CostUSD:Q", format="$.2f"),
            ],
        )
        .interactive()
    )
    st.altair_chart(pc_chart, use_container_width=True)

    if not pc_candidates.empty:
        st.markdown("**Possible over-provisioned functions (PC high, cold starts low):**")
        st.dataframe(
            pc_candidates[
                [
                    "FunctionName",
                    "Environment",
                    "ProvisionedConcurrency",
                    "ColdStartRate",
                    "CostUSD",
                    "InvocationsPerMonth",
                ]
            ].sort_values("ProvisionedConcurrency", ascending=False)
        )
    else:
        st.info(
            "No obvious over-provisioned functions with current PC and cold start thresholds."
        )

# --- Exercise 4: Detect unused / low-value workloads ---
with tab_ex4:
    st.subheader("Exercise 4 – Detect Unused or Low-Value Workloads")

    work = filtered.copy()
    total_inv = work["InvocationsPerMonth"].sum()
    if total_inv > 0:
        work["InvocationSharePct"] = (
            work["InvocationsPerMonth"] / total_inv * 100
        )
    else:
        work["InvocationSharePct"] = 0

    share_threshold = st.slider(
        "Max share of invocations (%)",
        min_value=0.1,
        max_value=5.0,
        value=1.0,
        step=0.1,
        help="Functions below this share but still expensive are low-value candidates.",
    )
    min_cost_low_value = st.slider(
        "Minimum monthly cost (USD) to treat as 'expensive'",
        min_value=0.0,
        max_value=float(max_cost),
        value=float(max_cost * 0.1),
    )

    low_value = work[
        (work["InvocationSharePct"] < share_threshold)
        & (work["CostUSD"] >= min_cost_low_value)
    ].copy()

    if not low_value.empty:
        st.markdown("**Low-invocation but high-cost functions:**")
        st.dataframe(
            low_value[
                [
                    "FunctionName",
                    "Environment",
                    "InvocationsPerMonth",
                    "InvocationSharePct",
                    "CostUSD",
                ]
            ].sort_values("CostUSD", ascending=False)
        )
    else:
        st.info(
            "No obvious low-value functions under the current thresholds."
        )

# --- Exercise 5: Cost forecasting model ---
with tab_ex5:
    st.subheader("Exercise 5 – Cost Forecasting")

    st.write(
        "Simple linear model: Cost ≈ Invocations × Duration × Memory × coefficients "
        "+ Data Transfer component. We fit a regression on the dataset."
    )

    feature_cols = ["InvocationsPerMonth", "AvgDurationMs", "MemoryMB", "DataTransferGB"]
    missing_cols = [c for c in feature_cols if c not in filtered.columns]
    if missing_cols:
        st.error(f"Missing columns for forecasting model: {missing_cols}")
    else:
        X = filtered[feature_cols].values.astype(float)
        y = filtered["CostUSD"].values.astype(float)

        # add intercept term
        X_design = np.column_stack([np.ones(len(X)), X])
        # solve least squares: beta = (X^T X)^-1 X^T y
        beta, *_ = np.linalg.lstsq(X_design, y, rcond=None)

        coeff_df = pd.DataFrame(
            {
                "Term": ["Intercept"] + feature_cols,
                "Coefficient": beta,
            }
        )
        st.markdown("### Learned Coefficients")
        st.dataframe(coeff_df)

        st.markdown("### Try Your Own Scenario")
        c1, c2 = st.columns(2)

        with c1:
            inv_input = st.number_input(
                "Invocations per Month",
                min_value=0.0,
                value=float(filtered["InvocationsPerMonth"].median()),
                step=1000.0,
            )
            dur_input = st.number_input(
                "Average Duration (ms)",
                min_value=0.0,
                value=float(filtered["AvgDurationMs"].median()),
                step=50.0,
            )
        with c2:
            mem_input = st.number_input(
                "Memory (MB)",
                min_value=float(min_mem),
                max_value=float(max_mem),
                value=float(filtered["MemoryMB"].median()),
                step=64.0,
            )
            data_input = st.number_input(
                "Data Transfer (GB)",
                min_value=0.0,
                value=float(filtered["DataTransferGB"].median()),
                step=1.0,
            )

        x_new = np.array([1.0, inv_input, dur_input, mem_input, data_input])
        predicted_cost = float(x_new @ beta)
        st.metric("Predicted Monthly Cost (USD)", f"${predicted_cost:,.2f}")

        st.markdown("### Actual vs Predicted Cost (for filtered functions)")
        y_pred_all = X_design @ beta
        pred_df = pd.DataFrame(
            {
                "FunctionName": filtered["FunctionName"],
                "ActualCost": y,
                "PredictedCost": y_pred_all,
            }
        )
        chart_pred = (
            alt.Chart(pred_df)
            .mark_circle(size=70, opacity=0.8)
            .encode(
                x=alt.X("ActualCost:Q", title="Actual Cost (USD)"),
                y=alt.Y("PredictedCost:Q", title="Predicted Cost (USD)"),
                tooltip=["FunctionName", alt.Tooltip("ActualCost:Q", format="$.2f"),
                         alt.Tooltip("PredictedCost:Q", format="$.2f")],
            )
        )
        st.altair_chart(chart_pred, use_container_width=True)

# --- Exercise 6: Containerization candidates ---
with tab_ex6:
    st.subheader("Exercise 6 – Containerization Candidates")

    st.write(
        "Look for long-running, high-memory, low-frequency workloads that might "
        "be better in containers (e.g., Fargate/ECS)."
    )

    dur_threshold = st.slider(
        "Min duration for 'long-running' (seconds)",
        min_value=1.0,
        max_value=float(filtered["DurationSeconds"].max()),
        value=3.0,
        step=0.5,
    )
    mem_threshold = st.slider(
        "Min memory for 'high-memory' (MB)",
        min_value=min_mem,
        max_value=max_mem,
        value=2048 if max_mem >= 2048 else max_mem,
        step=128,
    )
    max_inv_threshold = st.slider(
        "Max invocations per month for 'low-frequency'",
        min_value=0,
        max_value=int(filtered["InvocationsPerMonth"].max()),
        value=int(filtered["InvocationsPerMonth"].median()),
        step=1000,
    )

    container_candidates = filtered[
        (filtered["DurationSeconds"] >= dur_threshold)
        & (filtered["MemoryMB"] >= mem_threshold)
        & (filtered["InvocationsPerMonth"] <= max_inv_threshold)
    ].copy()

    if not container_candidates.empty:
        st.markdown("**Potential containerization candidates:**")
        st.dataframe(
            container_candidates[
                [
                    "FunctionName",
                    "Environment",
                    "DurationSeconds",
                    "MemoryMB",
                    "InvocationsPerMonth",
                    "CostUSD",
                ]
            ].sort_values("CostUSD", ascending=False)
        )

        st.markdown("### Duration vs Cost for Candidates")
        cont_chart = (
            alt.Chart(container_candidates)
            .mark_circle(size=80, opacity=0.8)
            .encode(
                x=alt.X("DurationSeconds:Q", title="Duration (s)"),
                y=alt.Y("CostUSD:Q", title="Monthly Cost (USD)"),
                color="Environment:N",
                tooltip=[
                    "FunctionName",
                    "Environment",
                    alt.Tooltip("DurationSeconds:Q", format=".2f"),
                    alt.Tooltip("CostUSD:Q", format="$.2f"),
                ],
            )
            .interactive()
        )
        st.altair_chart(cont_chart, use_container_width=True)
    else:
        st.info("No strong containerization candidates with current thresholds.")
