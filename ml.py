import csv
import io
import math
import pickle

import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestRegressor
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder


CATEGORIES = {
    "cut": ("Fair", "Good", "Very Good", "Premium", "Ideal"),
    "color": ("D", "E", "F", "G", "H", "I", "J"),
    "clarity": ("I1", "SI2", "SI1", "VS2", "VS1", "VVS2", "VVS1", "IF"),
}
NUMERIC_LIMITS = {
    "carat": (0.01, 10),
    "depth": (1, 100),
    "table": (1, 100),
    "x": (0.01, 30),
    "y": (0.01, 30),
    "z": (0.01, 30),
}
FEATURES = ["carat", "cut", "color", "clarity", "depth", "table", "x", "y", "z"]
COLUMNS = FEATURES[:6] + ["price"] + FEATURES[6:]
MIN_ROWS = 20
MAX_ROWS = 100_000


class DatasetValidationError(ValueError):
    pass


def read_csv(stream):
    try:
        reader = csv.reader(io.StringIO(stream.read().decode("utf-8-sig")), strict=True)
        header = [name.strip().lower() for name in next(reader, [])]
        if len(header) != len(set(header)):
            raise DatasetValidationError("CSV column names must be unique.")
        missing = set(COLUMNS) - set(header)
        if missing:
            raise DatasetValidationError("Missing CSV columns: " + ", ".join(sorted(missing)))
        records = []
        for record in reader:
            if not record:
                continue
            if len(record) != len(header):
                raise DatasetValidationError(
                    f"CSV row {reader.line_num} must have {len(header)} columns."
                )
            records.append(record)
            if len(records) > MAX_ROWS:
                raise DatasetValidationError(f"Upload between 1 and {MAX_ROWS:,} rows.")
    except (csv.Error, UnicodeDecodeError) as error:
        raise DatasetValidationError("Upload a valid UTF-8 CSV with a header row.") from error
    if not records:
        raise DatasetValidationError(f"Upload between 1 and {MAX_ROWS:,} rows.")

    # Only diamond attributes are features; exported indices must never reach the model.
    frame = pd.DataFrame(records, columns=header)[COLUMNS].copy()
    invalid_rows = pd.Series(False, index=frame.index)
    invalid_counts = {}
    normalized_values = 0
    for name, choices in CATEGORIES.items():
        original = frame[name].astype("string")
        canonical = {choice.casefold(): choice for choice in choices}
        frame[name] = original.str.strip().str.replace(
            r"\s+", " ", regex=True
        ).str.casefold().map(canonical)
        normalized_values += int((original.ne(frame[name]) & frame[name].notna()).sum())
        invalid = ~frame[name].isin(choices)
        invalid_rows |= invalid
        invalid_counts[name] = int(invalid.sum())

    for name, (minimum, maximum) in {**NUMERIC_LIMITS, "price": (1, 10_000_000)}.items():
        frame[name] = pd.to_numeric(frame[name], errors="coerce")
        invalid = ~frame[name].between(minimum, maximum)
        invalid_rows |= invalid
        invalid_counts[name] = int(invalid.sum())
    valid = frame.loc[~invalid_rows]
    cleaned = valid.drop_duplicates().reset_index(drop=True)
    report = {
        "uploaded_rows": len(frame),
        "valid_rows": len(cleaned),
        "invalid_rows": int(invalid_rows.sum()),
        "duplicate_rows": len(valid) - len(cleaned),
        "normalized_values": normalized_values,
        "invalid_counts": invalid_counts,
        "ignored_columns": [name for name in header if name not in COLUMNS],
        "existing_duplicates": 0,
    }
    if cleaned.empty:
        raise DatasetValidationError(
            f"No valid diamonds remain after cleaning {len(frame):,} uploaded rows. "
            "Check categories, missing values, numeric ranges and nonzero dimensions."
        )
    return cleaned, report


def make_pipeline():
    preprocessing = ColumnTransformer(
        [
            (
                "categories",
                OneHotEncoder(categories=list(CATEGORIES.values()), handle_unknown="error"),
                list(CATEGORIES),
            ),
            ("numbers", "passthrough", list(NUMERIC_LIMITS)),
        ]
    )
    return Pipeline(
        [
            ("preprocessing", preprocessing),
            (
                "regressor",
                RandomForestRegressor(
                    n_estimators=80,
                    max_depth=18,
                    min_samples_leaf=2,
                    random_state=42,
                    n_jobs=2,
                ),
            ),
        ]
    )


def train_model(frame):
    if not MIN_ROWS <= len(frame) <= MAX_ROWS:
        raise DatasetValidationError(
            f"After cleaning, the resulting dataset must contain "
            f"{MIN_ROWS} to {MAX_ROWS:,} rows; {len(frame):,} remain."
        )
    features, target = frame[FEATURES], frame["price"]
    train_x, test_x, train_y, test_y = train_test_split(
        features, target, test_size=0.2, random_state=42
    )
    model = make_pipeline()
    model.fit(train_x, train_y)
    predicted = model.predict(test_x)
    score = float(r2_score(test_y, predicted)) if test_y.nunique() > 1 else None
    
    # Calculate average price for percentage calculation
    avg_price = float(test_y.mean())
    
    metrics = {
        "mae": float(mean_absolute_error(test_y, predicted)),
        "rmse": math.sqrt(float(mean_squared_error(test_y, predicted))),
        "r2": score if score is not None and math.isfinite(score) else None,
        "test_rows": len(test_y),
        "avg_price": avg_price,
    }
    model.fit(features, target)
    buffer = io.BytesIO()
    pickle.dump(model, buffer, protocol=pickle.HIGHEST_PROTOCOL)
    return buffer.getvalue(), metrics
