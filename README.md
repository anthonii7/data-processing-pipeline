# Data Processing Pipeline

Module 2 project for Coding Temple. A `DataPipeline` class that takes a messy employee survey CSV, cleans it, analyzes it, makes charts, and exports a clean CSV.

## How to run

```bash
pip install -r requirements.txt
python main.py
```

This creates:
- `output/clean_data.csv` - the cleaned data
- `output/charts.png` - 4 charts
- a cleaning summary and analysis results in the terminal

## Project structure

```
data/messy_employee_survey.csv   raw data (200 rows)
pipeline.py                      DataPipeline class
main.py                          runs the pipeline
requirements.txt                 pandas, matplotlib
output/                          created when you run it
```

## How the pipeline works

`run()` chains the steps in order: **clean -> analyze -> visualize -> export**. `clean()` returns `self`, so you can write `pipeline.clean().analyze()`.

Each step checks that there's data first. If the file is missing or empty, it prints a message and skips that step instead of crashing.

## Cleaning steps

| Problem | What I did |
|---|---|
| Duplicate `employee_id` (10 rows) | Kept the first row for each ID |
| Names like `" Rachel Jones"`, `RACHEL JOHNSON` | Stripped spaces, title case |
| Departments: `Eng`, `ENGINEERING`, `H.R.`, `Mktg`, `Fin`... | Mapped to 5 names: Engineering, Finance, HR, Marketing, Sales |
| Locations: `NYC`, `SEA`, `ATX`, `Austin, TX`, `Work From Home`... | Mapped to 5 names: New York, Seattle, Chicago, Austin, Remote |
| Salary like `"$87,122.30"` | Removed `$` and commas with regex, converted to a number |
| 3 date formats | Matched each format with regex (see below) |
| 10 negative salaries | Treated as missing |
| Experience over 50 years | Treated as missing |
| 13 satisfaction scores outside 1-10 (`-1`, `0`, `11`, `15`) | Treated as missing |

### Dates

The data had `2023-06-28`, `11/15/2024`, and `22-07-2024`. Before writing code I checked the raw data: dates with dashes always had the **day first** (40 of them have a day over 12, none have a month over 12), and dates with slashes always had the **month first**. So every date can be read without guessing.

### Missing values strategy

| Column | Strategy | Why |
|---|---|---|
| `salary` | Fill with the **department median** | Pay depends on department, and the median isn't thrown off by very high or low salaries |
| `years_experience` | Fill with the **overall median** | No strong pattern by department |
| `satisfaction_score` | **Leave it missing** | It's someone's opinion. Making one up would change the results. Averages skip missing values |
| `comments` | Fill with `"No comment"` | Blank just means they didn't write anything |

## Results

| | |
|---|---|
| Rows | 200 in, 190 out |
| Highest average salary | HR ($102,894) |
| Lowest average salary | Finance ($88,517) |
| Most satisfied | Marketing (6.23 / 10) |
| Least satisfied | Sales (4.91 / 10) |
| Biggest office | Austin (50 people) |
| Experience vs salary correlation | **0.03** |
| Remote vs office satisfaction | Remote 4.76, Office 5.84 |

**Most surprising:** years of experience has almost no connection to salary (0.03, where 1.0 would be a perfect match). Someone with 30 years of experience isn't paid more on average than someone with 2.

**Extra insight:** remote workers are about a full point **less** satisfied than people in an office, even though "Would appreciate more remote flexibility" is one of the most common comments.

## Error handling

- Missing file, empty file, or unreadable file: prints a clear message, nothing crashes
- Bad numbers like `"abc"`: become missing instead of crashing
- Blank text fields: become `"Unknown"`
- Unknown departments or locations: kept in title case instead of being dropped
- Charts and CSV export: wrapped in try/except, and the `output/` folder is created if it doesn't exist

I tested it on a missing file, an empty file, and a file where every value was bad. It finishes every time.

## Techniques from Module 2

- **OOP:** `DataPipeline` class, `run()` chains methods
- **Regex:** cleaning salaries, matching date formats
- **Functional:** `.map()` with lookup tables and a lambda for departments and locations
- **pandas:** `groupby`, `drop_duplicates`, `fillna`, `transform`, `corr`, `value_counts`
- **matplotlib:** 2x2 dashboard with bar charts and a histogram
