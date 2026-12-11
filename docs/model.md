# Machine learning model

[Documentation index](README.md) | [Project README](../README.md)

## Machine Learning Model

### Algorithm Details

The application uses a **Random Forest Regression** model with the following configuration:

- **Algorithm**: Random Forest (Decision Tree Ensemble)
- **Number of Trees**: 80
- **Feature Encoding**: One-hot categorical encoding
- **Training Workers**: 2 (parallel processing)
- **Random State**: Fixed seed (reproducible results)
- **Depth Limits**: Applied for regularization
- **Categorical Features**: cut, color, clarity → binary features
- **Numeric Features**: carat, depth, table, x, y, z → passed through without scaling
- **Encoded feature count**: 26 (5 cuts + 7 colors + 8 clarities + 6 numeric inputs)

### Training Process

1. **Data Preparation**
   - [Clean and validate CSV data](datasets.md#data-processing)
   - Apply one-hot encoding to categorical columns
   - Deduplicate before train/test split

2. **Train/Test Split**
   - 80% of data for training
   - 20% for validation metrics (holdout set)
   - Random seed for reproducibility

3. **Model Training**
   - Fit random forest on training data
   - Parallel training with 2 workers

4. **Model Evaluation**
   - Calculate MAE (Mean Absolute Error) on holdout set
   - Calculate RMSE (Root Mean Squared Error) on holdout set
   - Calculate R² (Coefficient of Determination) on holdout set
   - Store metrics in database

5. **Model Persistence**
   - Refit the entire preprocessing/regression pipeline on all cleaned rows after holdout evaluation
   - Serialize the fitted pipeline using pickle
   - Store in database as binary blob
   - Increment the integer model version and record a UTC update timestamp
   - Publish the dataset, model, metrics, and audit record in one transaction

### Performance Metrics

**MAE (Mean Absolute Error)**
- Average prediction error in USD
- Example: MAE of 1,500 = average prediction off by $1,500
- Displayed in the database metrics view as a percentage of the holdout set's mean price

**RMSE (Root Mean Squared Error)**
- Penalizes larger errors more heavily
- Displayed in the database metrics view as a percentage of the holdout set's mean price
- More sensitive to outliers than MAE

**R² (Coefficient of Determination)**
- Proportion of variance explained by model
- Can be negative; 1.0 is a perfect fit and 0 matches the mean-prediction baseline
- Example: R² = 0.85 = model explains 85% of price variance
- Undefined/non-finite scores, including constant holdout targets, are displayed as `N/A`

### Limitations & Considerations

- **Holdout metrics are indicative only** - especially with small datasets
- **Identical specifications, different prices** are retained as separate records
- **Predictions outside training range** may be unreliable
- **Model updates are destructive** - previous models are overwritten
- **Model versioning** uses an incrementing integer; timestamps record when publication occurred
- **Re-train after scikit-learn upgrades** - serialized models are version-sensitive
- **No hyperparameter tuning** applied
- **No grouped cross-validation** implemented
- **No uncertainty estimation** provided
