# SQLite and transactions

[Interview guide](interview-guide.md) | [Documentation](../README.md)

## Database: SQLite

### Q: When to use SQLite vs PostgreSQL vs MySQL?

**A: Detailed Comparison**

| Scenario | SQLite | PostgreSQL | MySQL |
|----------|--------|-----------|-------|
| **Local Development** | ✅ Perfect | ✅ Good | ✅ Good |
| **Small Single-User App** | ✅ Perfect | Overkill | Overkill |
| **Multi-User Web App (< 1000 users)** | ⚠️ Borderline | ✅ Perfect | ✅ Good |
| **High-Traffic (> 10K req/sec)** | ❌ Poor | ✅ Excellent | ✅ Good |
| **Complex Queries** | ✅ OK | ✅ Excellent | ✅ Good |
| **Replication/HA** | ❌ No | ✅ Yes | ✅ Yes |
| **Transactions** | ✅ ACID | ✅ ACID | ✅ ACID |
| **Setup** | ✅ 0 seconds | 10 minutes | 10 minutes |
| **Cost** | Free | Free | Free |

**SQLite Perfect For:**
- ✅ Local development
- ✅ Embedded applications
- ✅ Single-user tools
- ✅ Prototyping
- ✅ Small-medium projects

**SQLite Not Good For:**
- ❌ High concurrency (multiple writers)
- ❌ Distributed systems
- ❌ Massive datasets (>100GB)
- ❌ Cloud-based multi-instance setup

**Production Upgrade Path:**
```
SQLite (Local Dev)
   ↓
PostgreSQL (Production)
   # Adapt SQLite-specific JSON/date SQL, placeholders, locking, and migrations
```

### Q: How does SQLite work without a server?

**A: SQLite Architecture**

```
Typical Database (PostgreSQL):
┌────────────────┐           ┌──────────────┐
│  Application   │  Network  │   Database   │
│  (Python)      │◄────────►│   Server     │
│                │  TCP Port │              │
│  Can't access  │           │  Manages     │
│  database file │           │  locks,      │
│  directly      │           │  concurrency │
└────────────────┘           └──────────────┘
                                    ↓
                              ┌──────────────┐
                              │  Hard Drive  │
                              │  File.db     │
                              └──────────────┘

SQLite Architecture:
┌────────────────────────────────────────┐
│          Application (Python)          │
│  ┌────────────────────────────────┐    │
│  │  SQLite Library (embedded)     │    │
│  │  - Parse SQL                   │    │
│  │  - Execute queries             │    │
│  │  - Manage locks & transactions │    │
│  │  - File I/O                    │    │
│  └────────────────────────────────┘    │
│           ↓                             │
│  ┌────────────────────────────────┐    │
│  │  Hard Drive                    │    │
│  │  instance/diamonds.sqlite      │    │
│  └────────────────────────────────┘    │
└────────────────────────────────────────┘
```

**Key Insight:** SQLite library runs IN your Python process

**Advantages:**
- No network overhead
- Zero configuration
- Perfect for single process

**Disadvantages:**
- Multiple processes can't write simultaneously (file locks)
- Not suitable for multi-server deployments

### Q: What are ACID properties and why do they matter?

**A: ACID Transactions**

**ACID = Atomicity, Consistency, Isolation, Durability**

```
Scenario: Transferring $100 from Account A to B

Without ACID (BROKEN):
1. Remove $100 from A        ✓ Success
2. Network dies
3. Add $100 to B             ✗ NEVER HAPPENS
Result: Money vanishes!

With ACID (SAFE):
1. Begin transaction
2. Remove $100 from A
3. Add $100 to B
4. Commit (all-or-nothing)
Result: Either both happen or neither
```

**ACID Components:**

**A - Atomicity** (All-or-Nothing)
```python
# Either both succeed or both fail
db.execute("UPDATE users SET balance = balance - 100 WHERE id = 1")
db.execute("UPDATE users SET balance = balance + 100 WHERE id = 2")
db.commit()  # Commits both together
# If commit fails, both are rolled back
```

**C - Consistency** (Valid State)
```python
# Database must go from one valid state to another
# Constraints enforced:
# - NOT NULL fields have values
# - Unique constraints respected
# Foreign key enforcement additionally requires PRAGMA foreign_keys=ON in SQLite;
# the current get_db() does not enable it.
```

**I - Isolation** (No Interference)
```
Transaction 1 reads: User balance = $500
Transaction 2 starts: Withdraw $100
Transaction 1 reads: User balance = $400 (or $500?)

Isolation level determines:
- Read Uncommitted: Sees changes before commit (dirty reads)
- Read Committed: Only sees committed changes
- Serializable: Completely isolated (slowest)
```

**D - Durability** (Data Persists)
```python
db.commit()  # Data written to disk
# Power loss or crash won't lose data
# Data remains even after restart
```

**In this project:**
```python
# The upload handler in app.py holds BEGIN IMMEDIATE while it trains.
# It publishes diamonds, active_model, and dataset_updates together.
# An error triggers rollback, leaving the previous committed state intact.
connection.commit()
```
