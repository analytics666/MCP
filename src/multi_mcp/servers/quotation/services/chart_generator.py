from pathlib import Path

import matplotlib
matplotlib.use("Agg")  # no window: the MCP server runs in the background
import matplotlib.pyplot as plt
import pandas as pd
import numpy as np

# charts are saved next to this file (stdout must stay clean: it is the MCP channel)
CHART_DIR = Path(__file__).resolve().parent / "sample chats"


async def chart_generators(dict_response):
    CHART_DIR.mkdir(exist_ok=True)

    data = pd.DataFrame(dict_response)
    data["months"] = ["January", "February", "March", "April",
                    "May", "June", "July", "August",
                    "September", "October", "November", "December"]
    
    # Solar Radiation (kWh / m2/ day)
    fig, ax = plt.subplots(figsize=(12,3))
    bars = ax.bar(data["months"], data["solrad_monthly"], color = "orange",edgecolor='black', linewidth=1)
    ax.bar_label(bars, fmt="%.0f", label_type='center', color='black')
    ax.set_axisbelow(True)
    ax.yaxis.grid(True, alpha=0.7)
    plt.title("Solar Radiation (kWh / m2/ day)")
    # plt.xticks(rotation = 45)
    plt.savefig(CHART_DIR / "Solar_Radiation_(kWh - m2- day).jpg")
    # plt.show()
    
    # Solar AC Energy in kWh
    fig, ax = plt.subplots(figsize=(12,3))
    bars = ax.bar(data["months"], data["ac_monthly"], color = "orange",edgecolor='black', linewidth=1)
    ax.bar_label(bars, fmt="%.0f", label_type='center', color='black')
    ax.set_axisbelow(True)
    ax.yaxis.grid(True, alpha=0.7)
    plt.title("Solar AC  Energy in kWh")
    # plt.xticks(rotation = 45)
    plt.savefig(CHART_DIR / "Solar_AC_Energy_in_kWh.jpg")
    # plt.show()
    
    # M-O-M Generation Analysis
    months = data["months"]
    x = np.arange(len(months))
    bar_width = 0.38
    group_gap = 0.04

    fig, ax = plt.subplots(figsize=(12, 4.5))

    # 1. Plot Bars
    bars1 = ax.bar(
        x - (bar_width / 2 + group_gap / 2),
        data["monthly_consumption"],
        width=bar_width,
        label="Monthly Consumption",
        color="#1f77b4",
        zorder=2,
        edgecolor="black",
        linewidth=1,
    )
    bars2 = ax.bar(
        x + (bar_width / 2 + group_gap / 2),
        data["ac_monthly"],
        width=bar_width,
        label="Solar AC Generation",
        color="#ff7f0e",
        zorder=2,
        edgecolor="black",
        linewidth=1,
    )
    # 2. Add Horizontal Labels Above Bars
    ax.bar_label(
        bars1,
        fmt="%.0f",
        label_type="edge",
        padding=3,
        color="black",
        fontsize=7.5,
        fontweight="semibold",
    )
    ax.bar_label(
        bars2,
        fmt="%.0f",
        label_type="edge",
        padding=3,
        color="black",
        fontsize=7.5,
        fontweight="semibold",
    )

    # 3. Prevent clipping at the top
    ax.margins(y=0.15)

    # 4. Grid & Spines
    ax.set_axisbelow(True)
    ax.yaxis.grid(True, linestyle="--", alpha=0.6, zorder=0)
    ax.xaxis.grid(False)

    # 5. Ticks & Labels
    ax.set_xticks(x)
    ax.set_xticklabels(months)
    ax.set_ylabel("Energy (kWh)")
    ax.set_title("Monthly Consumption vs. Solar AC Generation", pad=12)

    # 6. Legend & Layout
    ax.legend(frameon=True, facecolor="white", edgecolor="none")
    plt.tight_layout()
    plt.savefig(CHART_DIR / "M-O-M Generation Analysis.jpg")
    # plt.show()

    plt.close("all")
