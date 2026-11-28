# NHL expected goals with a fairness audit

Build an xG model that estimates the probability any NHL shot becomes a goal, then test whether its errors are systematically different across arenas, shot types, or game situations.

## Scope

- **Shots:** unblocked shot attempts (shots on goal plus missed shots). Empty-net shots, shootouts, and penalty shots are excluded.
- **Seasons:** four to five recent NHL seasons.
- **Success criteria:** well-calibrated probabilities matter more than raw accuracy. Goals are rare (roughly 6–8% of shots), so log loss and calibration are the primary checks. ROC-AUC is secondary.

## Status

Phases 0–2 are done. Phase 3 is underway; raw data is loaded into DuckDB and initial SQL-derived tables are available for inspection.

| Phase | What | Status |
| --- | --- | --- |
| 0 | Problem statement and scope | Done |
| 1 | Repo, environment, README | Done |
| 2 | NHL play-by-play pull and MoneyPuck shots | Done |
| 3 | Cleaning, coordinate normalization, sanity checks | In progress |
| 4 | Features available at the moment of the shot | Not started |
| 5 | Time-based split, logistic regression, gradient boosting, calibration | Not started |
| 6 | Log loss, AUC, calibration, MoneyPuck comparison | Not started |
| 7 | Arena, shot-type, and situation bias audit | Not started |
| 8 | SHAP and hockey-sense checks | Not started |
| 9 | Write-up | Not started |

## Results

_None yet. Lead with the finding once the audit is done._

## Cleaning decisions

- The NHL play-by-play JSON output omits empty-net goal, shot-on-goal, and missed-shot events, determined from the defending team's goalie status in `situationCode`. It also omits a shot attempt immediately following a penalty event with `details.typeCode = 'PS'` when the attempt's `situationCode` records zero skaters for either team. The penalty event and other following events are retained.
- The NHL clean table includes goals, shots on goal, and missed shots, excludes shootouts and empty-net attempts, flags missing coordinates, and preserves raw coordinates alongside attacking-right normalized coordinates.
- NHL coordinates are rotated 180 degrees when the shooting team attacks left: both x and y are sign-flipped so every normalized shot attacks toward positive x. `homeTeamDefendingSide` and the shooting team's identity determine direction.
- The clean NHL table decodes `situationCode` into away goalie status, away skaters, home skaters, and home goalie status. For example, `1551` is 5v5, `1451` is a home power play, and `0651` indicates the away goalie is pulled.
- The initial MoneyPuck clean table is regular-season only, excludes empty-net shots and shootout period 5, and retains the published `xGoal` value.
- Penalty-shot attempts are identified from the immediately preceding PS penalty and zero-skater situation code. The same ordered-play rule is applied in SQL as a defensive filter. MoneyPuck shots are not filtered for penalty shots because the downloaded files do not provide the play-by-play sequence needed to apply this rule reliably; MoneyPuck comparisons may therefore include these attempts.
- Coordinate orientation is normalized and validated; the remaining data-quality checks are pending.

### Phase 3 data-quality checks

| Season | NHL shots | NHL missing x/y | MoneyPuck shots | MoneyPuck missing x/y |
| --- | ---: | ---: | ---: | ---: |
| 2023-24 | 114,014 | 0 | 114,003 | 0 |
| 2024-25 | 111,275 | 0 | 111,255 | 0 |
| 2025-26 | 111,067 | 0 | 111,054 | 0 |

No duplicate NHL `(game_id, event_id)` or `(game_id, sort_order)` keys were found. MoneyPuck `(game_id, id)` and `(game_id, shotID)` keys are unique within each season; `shotID` by itself repeats across games, so use a game-scoped key. NHL play arrays have strictly increasing `sortOrder`, with no period or within-period clock regressions. For NHL sequential processing, `sortOrder` is the chronology key and `event_id` is an identifier only; rebound and rush features must use `sort_order` when ordering plays within a game. MoneyPuck event IDs also have no period or clock regressions when ordered within each game.

Season totals are close but not identical. Shooting percentage is goals divided by goals plus saved shots on goal; missed shots are not in its denominator.

| Season | NHL attempts / goals | MoneyPuck attempts / goals | Attempts per game, NHL / MP | Shooting %, NHL / MP |
| --- | ---: | ---: | ---: | ---: |
| 2023-24 | 114,014 / 7,623 | 114,003 / 7,623 | 86.90 / 86.89 | 9.650 / 9.650 |
| 2024-25 | 111,275 / 7,370 | 111,255 / 7,399 | 84.81 / 84.80 | 10.004 / 10.052 |
| 2025-26 | 111,067 / 7,572 | 111,054 / 7,608 | 84.65 / 84.64 | 10.440 / 10.510 |

Each source has 1,312 games per season. Per-game attempt distributions are very similar (matching minima and maxima, and nearly matching medians and 95th percentiles). In offensive-zone shots, mean/median distances also align closely: 32.17/31.30 vs 32.09/31.24 feet in 2023-24; 32.77/32.02 vs 32.77/32.02 in 2024-25; and 31.73/30.87 vs 31.84/31.02 in 2025-26.

One distance discrepancy remains to investigate before treating all zones as directly comparable: calculated NHL distance to the attacking goal for defensive-zone shots averages about 155–156 feet, while MoneyPuck `shotDistance` for its corresponding defensive-zone group averages about 38–39 feet. Neutral-zone means are closer (NHL 87–88 feet, MoneyPuck about 84 feet). Offensive-zone distances agree closely, but the defensive/neutral-zone distance conventions need clarification.

The reproducible queries are in [`sql/03_sanity_checks.sql`](./sql/03_sanity_checks.sql).

## Layout

```
data/raw/         NHL API JSON and MoneyPuck downloads (not committed)
data/processed/   DuckDB database and derived tables (not committed)
sql/              SQL transformations from source tables to cleaned tables
notebooks/        Exploration and evaluation
src/nhl_xg/       Reusable pull, feature, and model code
reports/          Figures and the written summary
```

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Stack: pandas, scikit-learn, LightGBM, matplotlib, seaborn, SHAP, DuckDB, Jupyter.

## Reproducibility

Download regular-season play-by-play for selected seasons (each output is a pretty-printed JSON array of game responses with empty-net and penalty-shot attempts omitted):

```bash
PYTHONPATH=src python -m nhl_xg.collect_nhl --seasons 20232024 20242025 20252026
```

The collector uses the NHL schedule API to discover games, then saves each game's play-by-play response under `data/raw/nhl/<season>.json`, excluding empty-net shots and penalty-shot attempts from each `plays` array. The NHL season files are transformed outputs, not byte-for-byte copies of the API responses. They are ignored by Git. Add `--overwrite` to replace an existing season file.

MoneyPuck's official [shot-data download page](https://moneypuck.com/data.htm) provides the benchmark archives used here. The original ZIP files and extracted CSVs are in `data/raw/moneypuck/`:

- `shots_2023.zip` / `shots_2023.csv` (2023-24)
- `shots_2024.zip` / `shots_2024.csv` (2024-25)
- `shots_2025.zip` / `shots_2025.csv` (2025-26)

The benchmark probability column is named `xGoal`. These files include regular-season and playoff shots, identified by `isPlayoffGame`; filter to regular-season rows for comparison with the NHL files. MoneyPuck includes goals, shots on goal, and missed shots, but not blocked shots. The CSV schema varies by season, so preserve the source files and inspect headers before combining them. The downloaded row counts are 122,472, 119,870, and 119,271, respectively; the download page lists 119,871 for 2024-25, one more than the CSV contains.

MoneyPuck states that this data is free for non-commercial use and asks users to credit MoneyPuck.com when presenting results based on it. See its [shot-data dictionary](https://peter-tanner.com/moneypuck/downloads/MoneyPuck_Shot_Data_Dictionary.csv) for column definitions.

## Load and query with DuckDB

Create `data/processed/nhl_xg.duckdb`, import the source data into the `raw` schema, and build the SQL-derived tables in the `clean` schema:

```bash
PYTHONPATH=src python -m nhl_xg.load_data
```

The loader removes empty-net shots and penalty-shot attempts from the NHL season JSON files before importing them; rerunning it is safe because these filters are idempotent. `raw.nhl_games` contains one nested game response per row, and `raw.moneypuck_shots` contains one shot per row. `clean.nhl_shots` flattens NHL goals, shots on goal, and missed shots into event rows, excludes shootouts, empty-net attempts, and penalty-shot attempts, and adds `x_coord_attacking_right` / `y_coord_attacking_right` while retaining `x_coord` / `y_coord`. These normalized coordinates orient every shot toward positive x. `clean.moneypuck_shots` contains regular-season, non-empty-net shot rows, excludes shootout period 5, and maps MoneyPuck's already direction-adjusted `xCordAdjusted` / `yCordAdjusted` fields to the same normalized-coordinate column names.

These are first-pass analysis tables, not the final modeling sample. MoneyPuck rows are not filtered for penalty shots, so treat NHL-versus-MoneyPuck comparisons as having this limitation. Run the remaining planned sanity checks before modeling.
