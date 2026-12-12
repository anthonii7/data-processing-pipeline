"""
Data processing pipeline for the messy employee survey dataset.

Loads a CSV, cleans it, analyzes it, makes charts, and exports a clean CSV.
"""

import os
import re

import matplotlib
import pandas as pd

matplotlib.use("Agg")  # save charts to a file without needing a display window
import matplotlib.pyplot as plt  # noqa: E402


# Every spelling we found in the data, mapped to one standard name.
# Keys are lowercase with periods removed so "H.R." and "hr" both match "hr".
DEPARTMENT_MAP = {
    "engineering": "Engineering",
    "eng": "Engineering",
    "finance": "Finance",
    "fin": "Finance",
    "marketing": "Marketing",
    "mktg": "Marketing",
    "sales": "Sales",
    "human resources": "HR",
    "hr": "HR",
}

LOCATION_MAP = {
    "new york": "New York",
    "nyc": "New York",
    "seattle": "Seattle",
    "sea": "Seattle",
    "chicago": "Chicago",
    "chi": "Chicago",
    "austin": "Austin",
    "austin, tx": "Austin",
    "atx": "Austin",
    "remote": "Remote",
    "work from home": "Remote",
}

# The three date formats in the data. I checked the raw data first:
# dashes are always day-month-year (some days are over 12, no months are),
# and slashes are always month/day/year.
DATE_FORMATS = [
    (r"^\d{4}-\d{2}-\d{2}$", "%Y-%m-%d"),   # 2023-06-28
    (r"^\d{2}/\d{2}/\d{4}$", "%m/%d/%Y"),   # 11/15/2024
    (r"^\d{2}-\d{2}-\d{4}$", "%d-%m-%Y"),   # 22-07-2024
]

MAX_EXPERIENCE = 50
SATISFACTION_RANGE = (1, 10)


def parse_date(value):
    """Match a date string to one of the known formats and convert it."""
    if pd.isna(value):
        return pd.NaT
    text = str(value).strip()
    for pattern, date_format in DATE_FORMATS:
        if re.match(pattern, text):
            return pd.to_datetime(text, format=date_format, errors="coerce")
    return pd.NaT


def clean_salary(value):
    """Turn '$87,122.30' or '83869.0' into a number. Bad values become NaN."""
    if pd.isna(value):
        return float("nan")
    digits = re.sub(r"[$,\s]", "", str(value))
    try:
        return float(digits)
    except ValueError:
        return float("nan")


def map_values(series, mapping):
    """Standardize a text column using a lookup table. Unknown values become title case."""
    keys = series.str.strip().str.lower().str.replace(".", "", regex=False)
    return keys.map(lambda key: mapping.get(key, key.title() if isinstance(key, str) else key))


class DataPipeline:
    """A reusable data processing pipeline."""

    def __init__(self, filepath):
        """Load the raw data from a CSV file."""
        self.filepath = filepath
        self.raw = pd.DataFrame()
        self.df = pd.DataFrame()
        self.summary = {}
        self.cleaning_log = []

        try:
            self.raw = pd.read_csv(filepath)
            self.df = self.raw.copy()
            print(f"Loaded {len(self.raw)} rows and {len(self.raw.columns)} columns from {filepath}")
        except FileNotFoundError:
            print(f"Error: could not find '{filepath}'. Check the path and try again.")
        except pd.errors.EmptyDataError:
            print(f"Error: '{filepath}' is empty.")
        except Exception as error:
            print(f"Error: could not read '{filepath}': {error}")

    def _has_data(self, step):
        """Check there's data to work with before running a step."""
        if self.df.empty:
            print(f"Skipping {step}: no data loaded.")
            return False
        return True

    def clean(self):
        """Run all cleaning steps. Returns self for chaining."""
        if not self._has_data("clean"):
            return self

        df = self.df
        start_rows = len(df)

        # 1. Duplicates - the same employee_id should only appear once, keep the first
        df = df.drop_duplicates(subset=["employee_id"], keep="first")
        duplicates = start_rows - len(df)
        self.cleaning_log.append(f"Removed {duplicates} duplicate employee_id rows")

        # 2. Text columns - strip whitespace, consistent casing.
        # astype(str) first so a blank or numeric cell can't break the string methods.
        for column in ["name", "department", "office_location"]:
            df[column] = df[column].fillna("Unknown").astype(str).str.strip().replace("", "Unknown")
        df["name"] = df["name"].str.title()
        df["comments"] = df["comments"].fillna("").astype(str).str.strip()

        # numeric columns: anything that isn't a number becomes NaN instead of crashing
        for column in ["years_experience", "satisfaction_score"]:
            df[column] = pd.to_numeric(df[column], errors="coerce")

        # 3. Departments - "Eng", "ENGINEERING", "engineering" all become "Engineering"
        df["department"] = map_values(df["department"], DEPARTMENT_MAP)
        self.cleaning_log.append(f"Standardized departments to {sorted(df['department'].unique())}")

        # 4. Locations - "NYC", " New York ", "new york" all become "New York"
        df["office_location"] = map_values(df["office_location"], LOCATION_MAP)
        self.cleaning_log.append(f"Standardized locations to {sorted(df['office_location'].unique())}")

        # 5. Salary - strip "$" and commas with regex, then convert to a number
        df["salary"] = df["salary"].map(clean_salary)

        # 6. Dates - three different formats, matched with regex
        df["survey_date"] = df["survey_date"].map(parse_date)
        bad_dates = df["survey_date"].isna().sum()
        self.cleaning_log.append(f"Converted survey_date to datetime ({bad_dates} could not be read)")

        # 7. Invalid values - mark them as missing so they get handled in step 8
        negative_salaries = (df["salary"] < 0).sum()
        df.loc[df["salary"] < 0, "salary"] = float("nan")

        bad_experience = (df["years_experience"] > MAX_EXPERIENCE).sum()
        df.loc[df["years_experience"] > MAX_EXPERIENCE, "years_experience"] = float("nan")

        low, high = SATISFACTION_RANGE
        out_of_range = ~df["satisfaction_score"].between(low, high) & df["satisfaction_score"].notna()
        bad_scores = out_of_range.sum()
        df.loc[out_of_range, "satisfaction_score"] = float("nan")

        self.cleaning_log.append(
            f"Fixed invalid values: {negative_salaries} negative salaries, "
            f"{bad_experience} experience values over {MAX_EXPERIENCE}, "
            f"{bad_scores} satisfaction scores outside {low}-{high}"
        )

        # 8. Missing values - a different strategy for each column
        missing_salary = df["salary"].isna().sum()
        missing_experience = df["years_experience"].isna().sum()
        missing_comments = (df["comments"] == "").sum()

        # salary: fill with the department median, since pay depends a lot on department
        # and the median isn't thrown off by very high or low salaries
        df["salary"] = df["salary"].fillna(df.groupby("department")["salary"].transform("median"))

        # years_experience: fill with the overall median, there's no strong pattern by department
        df["years_experience"] = df["years_experience"].fillna(df["years_experience"].median())

        # satisfaction_score: leave it missing on purpose. It's someone's opinion, so making
        # one up would change the results. Averages skip missing values automatically.
        missing_scores = df["satisfaction_score"].isna().sum()

        # comments: empty just means they didn't write anything
        df["comments"] = df["comments"].replace("", "No comment")

        filled = missing_salary + missing_experience + missing_comments
        self.cleaning_log.append(
            f"Fixed {filled} missing values ({missing_salary} salary, "
            f"{missing_experience} experience, {missing_comments} comments); "
            f"left {missing_scores} satisfaction scores empty on purpose"
        )

        # whole numbers read better in the export (Int64 still allows a blank if a column was all bad)
        df["years_experience"] = df["years_experience"].round().astype("Int64")
        df["salary"] = df["salary"].round(2)

        self.df = df.reset_index(drop=True)

        print("\n=== Cleaning Summary ===")
        for line in self.cleaning_log:
            print(f"- {line}")
        print(f"- {start_rows} rows in, {len(self.df)} rows out")

        return self

    def analyze(self):
        """Perform analysis and return a summary dictionary."""
        if not self._has_data("analyze"):
            return {}

        df = self.df
        remote = df["office_location"] == "Remote"

        self.summary = {
            "avg_salary_by_department": df.groupby("department")["salary"].mean().round(2)
            .sort_values(ascending=False).to_dict(),
            "avg_satisfaction_by_department": df.groupby("department")["satisfaction_score"].mean()
            .round(2).sort_values(ascending=False).to_dict(),
            "headcount_by_location": df["office_location"].value_counts().to_dict(),
            "experience_salary_correlation": round(float(df["years_experience"].corr(df["salary"])), 3),
            # extra insight: are remote workers happier than people in an office?
            "avg_satisfaction_remote_vs_office": {
                "Remote": round(float(df.loc[remote, "satisfaction_score"].mean()), 2),
                "Office": round(float(df.loc[~remote, "satisfaction_score"].mean()), 2),
            },
            # extra insight: what are people saying most?
            "most_common_comments": df.loc[df["comments"] != "No comment", "comments"]
            .value_counts().head(3).to_dict(),
        }
        return self.summary

    def visualize(self, output_path="output/charts.png"):
        """Generate and save visualizations."""
        if not self._has_data("visualize"):
            return

        df = self.df
        fig, axes = plt.subplots(2, 2, figsize=(14, 10))

        salary_by_dept = df.groupby("department")["salary"].mean().sort_values(ascending=False)
        axes[0, 0].bar(salary_by_dept.index, salary_by_dept.values, color="steelblue")
        axes[0, 0].set_title("Average Salary by Department")
        axes[0, 0].set_ylabel("Salary ($)")

        salaries = df["salary"].dropna()
        if salaries.empty:
            axes[0, 1].text(0.5, 0.5, "No valid salary data", ha="center", va="center")
        else:
            axes[0, 1].hist(salaries, bins=15, color="seagreen", edgecolor="black")
        axes[0, 1].set_title("Salary Distribution")
        axes[0, 1].set_xlabel("Salary ($)")
        axes[0, 1].set_ylabel("Employees")

        headcount = df["office_location"].value_counts()
        axes[1, 0].bar(headcount.index, headcount.values, color="coral")
        axes[1, 0].set_title("Headcount by Office Location")
        axes[1, 0].set_ylabel("Employees")

        satisfaction = df.groupby("department")["satisfaction_score"].mean().sort_values(ascending=False)
        axes[1, 1].bar(satisfaction.index, satisfaction.values, color="mediumpurple")
        axes[1, 1].set_title("Average Satisfaction by Department (1-10)")
        axes[1, 1].set_ylim(0, 10)

        plt.tight_layout()

        try:
            os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
            plt.savefig(output_path, dpi=150)
            print(f"\nSaved charts to {output_path}")
        except OSError as error:
            print(f"Error: could not save charts to '{output_path}': {error}")
        finally:
            plt.close(fig)

    def export(self, output_path="output/clean_data.csv"):
        """Export the cleaned data to a new CSV file."""
        if not self._has_data("export"):
            return

        try:
            os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
            export_df = self.df.copy()
            export_df["survey_date"] = export_df["survey_date"].dt.strftime("%Y-%m-%d")
            export_df.to_csv(output_path, index=False)
            print(f"Saved clean data to {output_path}")
        except OSError as error:
            print(f"Error: could not save CSV to '{output_path}': {error}")

    def run(self):
        """Execute the full pipeline: clean -> analyze -> visualize -> export."""
        results = self.clean().analyze()
        self.visualize()
        self.export()
        return results
