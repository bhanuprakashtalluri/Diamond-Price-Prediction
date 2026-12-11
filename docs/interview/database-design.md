# Database design and SQL examples

[Interview guide](interview-guide.md) | [Documentation](../README.md)

## DATABASE DESIGN & SQL

### Normalization & Relationships

#### Q: What is database normalization and why do we need it?

**A: Detailed Normalization Explanation**

**Problem Without Normalization:**
```
Single Table (Denormalized):

user_id | username | email           | prediction_id | carat | price | uploaded_dataset_id | dataset_name
1       | john     | john@email.com  | 101          | 1.5   | 5000  | 50                 | Dataset_v1
1       | john     | john@email.com  | 102          | 2.0   | 7000  | 50                 | Dataset_v1
2       | jane     | jane@email.com  | 103          | 1.0   | 4000  | 51                 | Dataset_v2

Problems:
1. Data Redundancy: "john" & "john@email.com" repeated
2. Update Anomaly: If john changes email, must update multiple rows
3. Delete Anomaly: Deleting prediction 102 loses john's data?
4. Insert Anomaly: Can't add dataset without a prediction
5. Wasted Space: Storing same info multiple times
```

**Solution: Normalization (Breaking into Tables)**
```
users:
user_id | username | email
1       | john     | john@email.com
2       | jane     | jane@email.com

predictions:
pred_id | user_id | carat | price
101     | 1       | 1.5   | 5000
102     | 1       | 2.0   | 7000
103     | 2       | 1.0   | 4000

datasets:
dataset_id | user_id | dataset_name
50         | 1       | Dataset_v1
51         | 2       | Dataset_v2

Benefits:
✓ No redundancy (store once)
✓ Easy updates (change email once)
✓ No anomalies
✓ Referential integrity (user_id must exist)
```

**Normalization Levels (1NF to 3NF):**

| Level | Requirement | Example |
|-------|-------------|---------|
| **1NF** | Atomic values (no repeating groups) | Each cell has single value |
| **2NF** | 1NF + No partial dependencies | Non-key columns depend on entire key |
| **3NF** | 2NF + No transitive dependencies | No non-key column depends on another non-key |

**This Project's Current Storage:**
```
users (Primary Key: id)
  ├─ id (PK)
  ├─ username
  ├─ email
  └─ is_admin

predictions (Primary Key: id, Foreign Key: user_id)
  ├─ id (PK)
  ├─ user_id (FK → users.id)
  ├─ specifications (JSON input snapshot)
  ├─ price (USD)
  ├─ model_version
  └─ created_at

Scalar prediction columns also remain for legacy compatibility. This is not a
strictly normalized schema: immutable JSON snapshots simplify history/export.
Foreign keys are declared, but get_db() does not enable SQLite's foreign_keys
pragma, so do not claim database-enforced referential integrity.
```

---

### SQL Query Types

#### Q: What are the most common SQL operations?

**A: SQL CRUD Operations**

**CREATE (INSERT)**
```sql
-- Simple insert
INSERT INTO users (username, email, password_hash, is_admin)
VALUES ('john', 'john@email.com', 'hashed_pwd', 0);

-- Multiple inserts
INSERT INTO users (username, email, password_hash, is_admin) VALUES
('john', 'john@email.com', 'pwd1', 0),
('jane', 'jane@email.com', 'pwd2', 1),
('bob', 'bob@email.com', 'pwd3', 0);
```

**READ (SELECT)**
```sql
-- Simple select
SELECT username, email FROM users;
-- Returns: (john, john@email.com), (jane, jane@email.com), ...

-- With filter
SELECT * FROM users WHERE is_admin = 1;
-- Returns: Only admin users

-- With join (combine multiple tables)
SELECT users.username, json_extract(predictions.specifications, '$.carat'), predictions.price
FROM users
JOIN predictions ON users.id = predictions.user_id
WHERE users.id = 1;

-- With aggregation
SELECT COUNT(*) as total_users FROM users;
-- Returns: 25

SELECT user_id, COUNT(*) as prediction_count
FROM predictions
GROUP BY user_id
ORDER BY prediction_count DESC;
```

**UPDATE**
```sql
-- Update single row
UPDATE users SET email = 'newemail@example.com'
WHERE id = 1;

-- Update multiple columns
UPDATE users SET email = 'john@new.com', is_admin = 1
WHERE username = 'john';

-- Update with calculation
UPDATE predictions SET price = price * 0.9
WHERE json_extract(specifications, '$.carat') > 2.0;
```

**DELETE**
```sql
-- Delete single row
DELETE FROM predictions WHERE id = 101;

-- Delete multiple rows
DELETE FROM predictions WHERE user_id = 1;

-- Delete ALL (careful!)
DELETE FROM predictions;
```

These CRUD examples are educational, not supported account-management or history
editing APIs. Create accounts through the UI/CLI so identifier checks and hashing
run; normal dataset updates never rewrite saved prediction prices.

**Parameterized query pattern used by the app:**
```python
db.execute("INSERT INTO users (username, email, password_hash, is_admin) VALUES (?, ?, ?, ?)",
           (username, email, hashed_pwd, 0))

# READ
db.execute("SELECT * FROM users WHERE username = ?", (username,))

# UPDATE
db.execute("UPDATE predictions SET price = ? WHERE id = ?",
           (new_price, pred_id))

# DELETE
db.execute("DELETE FROM login_events WHERE user_id = ?", (user_id,))
```
