# Random forests and feature encoding

[Interview guide](interview-guide.md) | [Documentation](../README.md)

## ML Framework: scikit-learn

### Q: Why scikit-learn over TensorFlow/PyTorch?

**A: When to use each ML library**

| Framework | Best For | Complexity | Speed | Learning |
|-----------|----------|-----------|-------|----------|
| **scikit-learn** | Traditional ML (Trees, SVM, KNN) | Low | Very Fast | Easy |
| **TensorFlow** | Deep Neural Networks | Very High | Slower (but GPU) | Hard |
| **PyTorch** | Research & Complex NNs | Very High | Slower (but GPU) | Moderate |
| **XGBoost** | Competitive ML (Kaggle) | Medium | Very Fast | Medium |

**scikit-learn Perfect For This Project:**
- ✅ Tabular data (diamond specs) - not images/text
- ✅ Medium dataset (1-50K rows)
- ✅ No GPU needed
- ✅ Interpretable results
- ✅ Fast training (< 1 minute)
- ✅ Simple deployment

**When You'd Need TensorFlow:**
- ❌ Image recognition (millions of pixels)
- ❌ NLP/text (sequences of tokens)
- ❌ Massive datasets (millions of rows)
- ❌ Need distributed training

### Q: How does RandomForest work?

**A: RandomForest Algorithm Explained**

**Single Decision Tree** (Simpler version):
```
               Is carat > 1.0?
              /             \
            YES              NO
            /                 \
      Is color D-H?        Is depth > 60?
      /         \          /         \
    YES         NO       YES         NO
    /            \        /           \
  $5000      $3000   $2000        $800

Prediction: Follow the path based on inputs
Problem: Can overfit (memorizes training data)
```

**RandomForest** (Multiple trees + voting):
```
Input: carat=1.5, cut=Ideal, color=E, etc.

Tree 1 → $5100
Tree 2 → $4950
Tree 3 → $5200
Tree 4 → $5050
Tree 5 → $4900
   ...
Tree 80 → $5150

Average: ($5100 + $4950 + ... + $5150) / 80 = $5050

Why Multiple Trees?
- Each tree trained on random subset of data
- Trees learn from different bootstrap samples; feature subsampling is not configured in this project
- Averaging reduces overfitting
- More robust predictions
```

**How Training Works:**
```python
from sklearn.ensemble import RandomForestRegressor

model = RandomForestRegressor(
    n_estimators=80,      # 80 trees
    max_depth=18,         # Max depth per tree
    min_samples_leaf=2,   # Min samples at leaf node
    random_state=42,      # Reproducible randomness
    n_jobs=2              # Use 2 CPU cores
)

# Training data: X_train (features), y_train (target prices)
model.fit(X_train, y_train)  # Fit all 80 trees

# Prediction
predictions = model.predict(X_test)  # Average of 80 trees
```

**Hyperparameters Explained:**

| Parameter | Value | Why This? |
|-----------|-------|----------|
| **n_estimators** | 80 | Balances accuracy vs time (more = better but slower) |
| **max_depth** | 18 | Prevents overfitting (limits tree growth) |
| **min_samples_leaf** | 2 | Requires ≥2 samples at leaf node (prevents single-sample leaves) |
| **random_state** | 42 | Same results every run (reproducible) |
| **n_jobs** | 2 | Parallel on 2 cores (faster training) |

### Q: What is OneHotEncoding and why do we need it?

**A: Categorical to Numeric Conversion**

**Problem:** Decision trees work with numbers, not text
```
Cut: "Ideal"       ← Can't put this in math equation
Color: "D"         ← Trees don't understand text
Clarity: "VS1"     ← Need numbers instead
```

**Solution: OneHotEncoding**

```
Original:
Cut = "Ideal"
Color = "D"
Clarity = "VS1"

After OneHotEncoding (creates binary columns):
cut_Fair:0, cut_Good:0, cut_Very Good:0, cut_Premium:0, cut_Ideal:1
color_D:1, color_E:0, color_F:0, color_G:0, color_H:0, color_I:0, color_J:0
clarity_I1:0, clarity_SI2:0, clarity_SI1:0, clarity_VS2:0, clarity_VS1:1, ...

Now: All numbers! Trees can process this.
```

**Why Not Ordinal Encoding?**
```
Bad:
cut_rank = 1  (Fair)
cut_rank = 2  (Good)
cut_rank = 3  (Very Good)
cut_rank = 4  (Premium)
cut_rank = 5  (Ideal)

Ordinal encoding imposes threshold ordering on categories. Trees do not assume
that Ideal costs five times Fair, but their splits depend on that chosen ordering.

Good (OneHot):
Ideal = [0,0,0,0,1]
Fair = [1,0,0,0,0]

One-hot encoding lets the tree split on individual categories instead.
```

**In this project:**
```python
# From ml.py
preprocessing = ColumnTransformer([
    ('categories', OneHotEncoder(...), ['cut', 'color', 'clarity']),
    ('numbers', 'passthrough', ['carat', 'depth', 'table', 'x', 'y', 'z'])
])

# Input: 9 columns (3 categorical + 6 numeric)
# After OneHot: 26 columns (5+7+8 for categories + 6 numeric)
# RandomForest receives 26 features, not 9
```
