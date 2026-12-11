# CSV datasets and cleaning

[Documentation index](README.md) | [Project README](../README.md)

## CSV Data Format

### Required Schema

The application requires the following column names. Header whitespace is trimmed
and names are lowercased before validation; duplicates after normalization are rejected.

```csv
carat,cut,color,clarity,depth,table,price,x,y,z
0.30,Ideal,D,IF,61.5,56,850,4.30,4.32,2.65
```

### Field Specifications

| Column | Type | Accepted Values | Range |
|--------|------|-----------------|-------|
| **carat** | Float | 0.01-10 | Diamond weight |
| **cut** | Category | Fair, Good, Very Good, Premium, Ideal | Quality rating |
| **color** | Category | D, E, F, G, H, I, J | Colorless to Light |
| **clarity** | Category | I1, SI2, SI1, VS2, VS1, VVS2, VVS1, IF | Included to Flawless |
| **depth** | Float | 1-100 | Percentage |
| **table** | Float | 1-100 | Percentage |
| **price** | Float | 1-10,000,000 | USD |
| **x** | Float | 0.01-30 | Millimeters |
| **y** | Float | 0.01-30 | Millimeters |
| **z** | Float | 0.01-30 | Millimeters |

### Upload Requirements

- **File format**: UTF-8 CSV, with or without a byte-order mark
- **Request size**: Maximum 16 MiB locally; on Vercel, below 4 MB, including multipart form overhead
- **Vercel training**: The request can time out even when the file is within the size limit
- **Row limit**: Up to 100,000 source rows
- **Column order**: Any order (header names determine mapping)
- **Final dataset size**: 20-100,000 valid unique rows required for training
- **Extra columns** are safely ignored
- **Row IDs** (if present) are excluded from training
- **Malformed rows** with too many or too few fields reject the upload
- **Small appends** can contain a single valid row if the final combined dataset meets the training minimum

## Data Processing

### Automatic Cleaning Pipeline

The system runs automatic data validation and cleaning on every upload:

#### 1. **Category Normalization**
   - Trims whitespace from category values
   - Collapses multiple spaces to single spaces
   - Normalizes capitalization to match accepted values
   - Examples: "IDEAL" → "Ideal", "d " → "D"

#### 2. **Numeric Conversion**
   - Converts string numbers to float values
   - Validates numeric formatting
   - Rejects non-numeric values in numeric columns

#### 3. **Missing Value Detection**
   - Identifies missing, empty, or null values
   - Removes rows with missing data
   - No imputation or guessing of values

#### 4. **Range Validation**
   - Validates all numeric values fall within accepted ranges
   - Rejects out-of-range values
   - Zero-dimension detection (x, y, z must be > 0)
   - Rejects values outside specification limits

#### 5. **Unknown Category Detection**
   - Validates category values against accepted list
   - Rejects unknown or misspelled categories
   - Case-insensitive matching after normalization

#### 6. **Duplicate Removal**
   - Identifies exact duplicates across all 10 columns
   - Removes duplicates from new upload
   - Removes duplicates when compared to existing dataset
   - Exact matching (price must also match for duplication)

#### 7. **Column Filtering**
   - Keeps only the 10 required columns
   - Safely ignores extra columns (e.g., row IDs)
   - Does not modify original source file

### Cleaning Report

After upload, the system displays a detailed report:
- **Original rows**: Count before processing
- **Valid rows**: Count after all cleaning
- **Rows removed**: Total invalid rows excluded
- **Duplicates**: Number of duplicate records removed
- **Per-column invalid counts**: Detailed invalid row counts for each column
- **Categories normalized**: Count of category value corrections

### Dataset Modes

**Append Mode**
- Combines new CSV rows with existing training data
- Deduplicates against existing dataset
- Retrains model with combined dataset
- Preserves user accounts and prediction history

**Replace Mode**
- Discards existing training data completely
- Trains model on new dataset only
- Preserves user accounts and prediction history
- Useful for retraining with new data sources

Both modes are **transactional** - if validation fails, the previous dataset and model remain unchanged.
