# Security controls and boundaries

[Interview guide](interview-guide.md) | [Documentation](../README.md)

## SECURITY IMPLEMENTATION

### Password Security Deep Dive

#### Q: How should passwords be stored?

**A: Password Security Layers**

**NEVER DO THIS (Wrong):**
```python
# WRONG - Storing plaintext
users_db = {
    'john': 'password123',
    'jane': 'letmein'
}
# If database is hacked: All passwords exposed!
```

**WRONG:**
```python
# WRONG - Simple hash (MD5)
import hashlib
hashed = hashlib.md5('password123'.encode()).hexdigest()
# 482c811da5d5b4bc6d497ffa98491e38

# Problem: Rainbow tables (pre-computed hashes)
# Attacker has: password123 → 482c811da5d5b4bc6d497ffa98491e38
# Looks up hash in dictionary → finds password
```

**RIGHT:**
```python
from werkzeug.security import generate_password_hash, check_password_hash

# Hashing
plain_password = "example-password-123"
hashed = generate_password_hash(plain_password, method='pbkdf2:sha256')

# This includes:
# - Algorithm: PBKDF2 with SHA-256
# - Salt: Random value unique per password
# - Iteration count chosen by the installed Werkzeug version

# Verification
is_correct = check_password_hash(hashed, 'example-password-123')  # True
is_correct = check_password_hash(hashed, 'wrong_pwd')    # False

# The app stores this value in users.password_hash.
# login() retrieves candidate rows by username/email and verifies their hashes.
```

**Why PBKDF2 is Safe:**
```
1. SALT: Random value added to password
   password + salt1 → different hash than
   password + salt2

   Unique salts prevent reuse of a single precomputed hash table across accounts.

2. KEY STRETCHING: Repeated hashing increases password-guessing cost.
   The installed Werkzeug version selects the default iteration count.
   Do not infer fixed cracking times without measuring the implementation/hardware.

3. SHA-256: Secure hash algorithm
   Cryptographically designed
   Changes drastically with tiny input change
```

---

### File Upload Security

#### Q: How do we safely handle file uploads?

**A: File Upload Security Checklist**

**Attack 1: Large File DOS**
```
Attacker uploads: 1GB file → Server crashes
Solution:
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # 16 MiB request limit
# Vercel deployments instead limit the entire request to 4,000,000 bytes.
# Multipart form overhead counts toward this limit; over-limit requests return 413.
```

**Attack 2: Malicious Filename**
```
Attacker uploads: file.php (executable code!)
   OR: ../../etc/passwd (directory traversal)
   OR: file.csv<script>alert('hacked')</script>

Solution:
from werkzeug.utils import secure_filename
filename = secure_filename(uploaded_file.filename)
# Result: A sanitized name used for audit metadata, not a random identifier.
# Uploaded CSV bytes are parsed from the stream, not saved under that filename.
```

**Attack 3: Wrong File Type**
```
Attacker uploads: image.jpg but it's actually Python code
   - File extension can be faked
   - CSV is text; the app validates encoding, structure, columns, and values

Solution:
# The form checks the .csv extension; ml.read_csv checks the content.
from ml import read_csv
cleaned, report = read_csv(file_stream)
```

**Attack 4: Resource Exhaustion**
```
Attacker uploads: CSV with 10 million rows
   - Processing takes forever
   - Ties up server for all users

Solution:
if len(records) > MAX_ROWS:  # MAX_ROWS = 100,000
    raise DatasetValidationError(f"Max {MAX_ROWS:,} rows")
# Reject immediately if too large
```

**Attack 5: Encoding Issues**
```
Attacker uploads: UTF-16 encoded file (not UTF-8)
   - Parsing fails or produces garbage

Solution:
text = stream.read().decode("utf-8-sig", errors='strict')
# utf-8-sig = UTF-8 with BOM (Byte Order Mark)
# errors='strict' = reject if not valid UTF-8
```

**Current upload entry point (excerpt, after form validation):**
```python
uploaded, cleaning = read_csv(form.csv_file.data.stream)
filename = secure_filename(form.csv_file.data.filename)[:255]
```

This is not a standalone upload replacement. The surrounding admin-only handler
uses `BEGIN IMMEDIATE`, combines/deduplicates append data, trains the final
20-100,000-row dataset, and atomically publishes model/data/audit changes.
`DatasetValidationError` is shown to the user. Database/training publication
errors handled by the route are logged and return a 503 with the prior state
unchanged. No uploaded pickle models are accepted.

### Browser script policy

CSRF tokens authorize form submissions; CSP nonces separately authorize chart
initialization scripts. They are not interchangeable. The nonce is generated
before CSRF processing, exposed to templates, and included in `script-src`.
The policy permits same-origin scripts and the exact Chart.js 4.4.0 CDN path.
Existing inline styles remain allowed, so this is not a fully inline-style-free
policy. Chart data uses `tojson` in non-executable JSON blocks.
