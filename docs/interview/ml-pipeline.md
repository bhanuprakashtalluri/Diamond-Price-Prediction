# Machine learning pipeline walkthrough

[Interview guide](interview-guide.md) | [Documentation](../README.md)

## MACHINE LEARNING PIPELINE

### Complete ML Workflow

#### Q: Walk me through the entire ML workflow from CSV to prediction

**A: Step-by-Step ML Pipeline**

**STEP 1: CSV Upload & Parsing**
```python
from ml import read_csv

uploaded, cleaning = read_csv(form.csv_file.data.stream)
```

The actual helper decodes UTF-8 with optional BOM, uses strict `csv.reader`,
normalizes header whitespace/case, checks all ten required names and duplicate
headers, rejects malformed row widths, and limits source records to 100,000.
It returns a cleaned DataFrame and a report, not raw records. Empty uploads or
uploads with no valid rows are rejected.

**Why These Checks?**
```
20 valid unique rows minimum in the final dataset passed to train_model
Single-row appends are allowed if the combined dataset meets that minimum
100K rows maximum: Processing time, memory limit
UTF-8 encoding: Standard text format
Column validation: Ensure needed data exists
Type checking: Convert to right data type
```

**STEP 2: Data Normalization & Cleaning**
```python
# After parsing, normalize categories
frame = pd.DataFrame(records, columns=header)[COLUMNS]

# Normalize 'cut' column
original_cuts = frame['cut']  # ['IDEAL', 'ideal', 'Ideal', 'Very Good', ...]

# Problem: Different cases, spaces
# Solution: Standardize

canonical = {
    'ideal': 'Ideal',
    'very good': 'Very Good',
    'premium': 'Premium',
    'good': 'Good',
    'fair': 'Fair'
}

frame['cut'] = (original_cuts
                .str.strip()           # Remove spaces
                .str.lower()           # Lowercase
                .map(canonical))       # Map to standard

# After: frame['cut'] = ['Ideal', 'Ideal', 'Ideal', 'Very Good', ...]

# Check for invalid values
invalid_cuts = frame[~frame['cut'].isin(['Fair', 'Good', 'Very Good', 'Premium', 'Ideal'])]
print(f"Found {len(invalid_cuts)} invalid cuts")

# Mark rows with invalid data
invalid_rows = invalid_rows | invalid_mask
```

**STEP 3: Type Conversion & Range Validation**
```python
# Convert string columns to numeric
frame['carat'] = pd.to_numeric(frame['carat'], errors='coerce')
# errors='coerce' converts non-numeric to NaN

# Validate ranges
NUMERIC_LIMITS = {
    'carat': (0.01, 10),      # Must be between 0.01 and 10
    'depth': (1, 100),
    'table': (1, 100),
    'x': (0.01, 30),
    'y': (0.01, 30),
    'z': (0.01, 30),
    'price': (1, 10_000_000),  # Must be between $1 and $10M
}

for name, (minimum, maximum) in NUMERIC_LIMITS.items():
    frame[name] = pd.to_numeric(frame[name], errors='coerce')

    # Find out-of-range values
    invalid = ~frame[name].between(minimum, maximum)

    # Mark row as invalid
    invalid_rows |= invalid

# After: frame = only rows with valid values
frame = frame[~invalid_rows]
```

**STEP 4: Deduplication**
```python
# Remove exact duplicates
frame_before = len(frame)  # 400 rows

frame = frame.drop_duplicates()
frame_after = len(frame)

duplicates_removed = frame_before - frame_after  # 15 duplicates found

print(f"Removed {duplicates_removed} duplicate rows")
# A perfect duplicate wastes training time
```

**STEP 5: Train/Test Split**
```python
from sklearn.model_selection import train_test_split

X = frame[FEATURES]  # Input (carat, cut, color, ...)
y = frame['price']   # Output (price)

# Split: 80% training, 20% testing
X_train, X_test, y_train, y_test = train_test_split(
    X, y,
    test_size=0.2,      # 20% for testing
    random_state=42     # Reproducible split
)

print(f"Training: {len(X_train)} rows")  # 320 rows
print(f"Testing: {len(X_test)} rows")    # 80 rows

# Why split?
# - Train data: Learn patterns
# - Test data: Evaluate on unseen data
```

**STEP 6: Preprocessing (Feature Engineering)**
```python
preprocessing = ColumnTransformer([
    ('categories',
     OneHotEncoder(categories=list(CATEGORIES.values()), handle_unknown='error'),
     ['cut', 'color', 'clarity']),

    ('numbers',
     'passthrough',
     ['carat', 'depth', 'table', 'x', 'y', 'z'])
])

# Input shape: (320, 9)
X_train_processed = preprocessing.fit_transform(X_train)
# Output shape: (320, 26)
# 5 cuts + 7 colors + 8 clarities + 6 numeric inputs = 26
# OneHotEncoder creates binary columns:
# cut_Fair: [1,0,0,0,0]
# color_D: [1,0,0,0,0,0,0]
# clarity_IF: [1,0,0,0,0,0,0,0]
# carat: [1.5]
# depth: [60.5]
# Total: 26 features
```

This illustrates the preprocessing step. The application stores it inside a
scikit-learn `Pipeline`, not as an independently managed prediction preprocessor.
Numeric features pass through without standardization.

**STEP 7: Model Training**
```python
from ml import make_pipeline

model = make_pipeline()
model.fit(X_train, y_train)

# Pipeline: fixed-category encoder + numeric passthrough -> RandomForestRegressor.
# The regressor uses 80 trees, max_depth=18, min_samples_leaf=2,
# random_state=42, and n_jobs=2.
```

**STEP 8: Evaluation**
```python
# Predict on test data (unseen by model)
y_pred = model.predict(X_test)  # Pipeline applies the same preprocessing

# Calculate metrics
mae = mean_absolute_error(y_test, y_pred)
rmse = math.sqrt(mean_squared_error(y_test, y_pred))
r2 = r2_score(y_test, y_pred)

print(f"MAE:  ${mae:,.0f}")     # Average error
print(f"RMSE: ${rmse:,.0f}")    # Penalizes large errors
print(f"R²:   {r2:.3f}")        # % variance explained

# Example output:
# MAE:  $543                 # Average off by $543
# RMSE: $1,254               # Accounts for outliers
# R²:   0.892                # Explains 89.2% of price variation
```

**What These Metrics Mean:**

| Metric | Meaning | Acceptable |
|--------|---------|------------|
| **MAE** | Average absolute prediction error | Lower is better |
| **RMSE** | Penalizes large errors more | Lower is better |
| **R²** | Fit relative to the mean baseline; can be negative | Context-dependent; 1 is perfect |

The implementation records `None` for undefined/non-finite R², including constant
holdout targets. The database metrics view displays raw R²; MAE/RMSE percentages
are relative to the holdout mean price, not the full training dataset's mean.

**STEP 9: Save Model**
```python
from ml import train_model

model_bytes, metrics = train_model(frame)
```

`train_model` evaluates the holdout split, then refits the pipeline on all cleaned
rows and serializes that fitted pipeline. The upload handler increments the
integer model version and publishes `diamonds`, `active_model` (blob + metrics +
UTC timestamp), and `dataset_updates` in one transaction. Validation, training, or
publication failures roll back to the previous committed state.

**STEP 10: Prediction on New Data**
```python
# User enters: carat=1.5, cut=Ideal, color=E, etc.
# This goes through same preprocessing

new_data = pd.DataFrame([{
    'carat': 1.5,
    'cut': 'Ideal',
    'color': 'E',
    'clarity': 'VS1',
    'depth': 61.5,
    'table': 54.0,
    'x': 7.4,
    'y': 7.4,
    'z': 4.6
}])

# The loaded pipeline applies preprocessing and averages all 80 trees.
predicted_price = model.predict(new_data[FEATURES])[0]

# Returns: $5,432
```

---

### Why Model Metrics Matter

#### Q: Why do we report MAE, RMSE, and R²? Can't we just use one?

**A: Different Metrics Tell Different Stories**

**Scenario: Two models**
```
Model A predictions: [100, 100, 100, 100, 100]  (always guess $100)
Actual values:       [100, 100, 100, 100, 100]

MAE = 0            ✓ Perfect
RMSE = 0           ✓ Perfect
R² = undefined     ✗ No variance to explain!

This result only demonstrates accuracy on a constant target set; it does not
establish that the model generalizes to diamonds with other prices.
```

**Scenario: Outlier prediction**
```
Model A: [100, 100, 100, 100, 100] vs Actual: [100, 100, 100, 100, 1000]
MAE = 180           # Average error $180

Model B: [100, 100, 100, 100, 1000] vs Actual: [100, 100, 100, 100, 1000]
MAE = 0             # Average error $0

On this illustrative set, Model B is right for every record, while Model A misses
the high-price record. Neither example establishes performance on future data.

MAE alone is misleading!
RMSE would catch this:
Model A RMSE = 404 (penalizes the big error)
Model B RMSE = 0
```

**R² Metric (R-squared)**
```
R² = 1 - (SS_res / SS_tot)

Where:
SS_res = Σ(y_actual - y_predicted)²
SS_tot = Σ(y_actual - y_mean)²

Meaning:
R² < 0.00 = Worse squared error than the mean-prediction baseline
R² = 0.00 = Same squared error as the mean-prediction baseline
R² = 0.50 = Model explains 50% of variance
R² = 0.89 = Model explains 89% of variance
R² = 1.00 = Perfect predictions
```

**Why Report All Three?**
```
MAE:  What's the typical error? (dollars)
RMSE: How bad are worst predictions? (penalizes outliers)
R²:   How much variance does it explain? (overall fit)

Together: Complete picture of model quality
```
