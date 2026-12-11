# Interview answers: security, challenges, and trade-offs

[Interview guide](interview-guide.md) | [Documentation](../README.md)

## Q4: What security measures did you implement?

**A: Security Checklist**

"I implemented multiple layers:

**1. Password Security**
- PBKDF2 with SHA-256 (not plaintext)
- Iteration count supplied by the installed Werkzeug version
- Unique salt per password (rainbows table resistant)

**2. CSRF Protection**
- Flask-WTF CSRFProtect middleware
- Session-bound token submitted with each form
- Token validated on POST requests
- Prevents cross-site forgery attacks

**3. Session Security**
- SessionCookie flags:
  - HttpOnly: Prevent XSS JavaScript access
  - SameSite=Lax: Restrict cookie sending in cross-site contexts
- Signed client-side Flask sessions with Flask-Login authentication markers
- HTTPS-only cookies are enabled automatically on Vercel

**4. File Upload Security**
- Request size limit: 16 MiB locally, under 4 MB on Vercel, including multipart overhead
- Filename sanitization: secure_filename()
- CSV validation: Actual parsing test
- Source row limit: 100K; final cleaned/combined training dataset: 20-100K
- Encoding validation: UTF-8 only

**5. Input Validation**
- WTForms validates all input
- Email validation: email-validator library
- Type checking: Coerce to expected types
- Range validation: Numeric limits enforced

**6. Database Security**
- Parameterized queries: Prevent SQL injection
- Declared foreign keys are not enforced by the current connection configuration
- Role-based access: @admin_required decorator

**7. API Security**
- Authentication required: @login_required
- Authorization checks: User can only access own data
- Error messages: Generic (don't leak info)"

## Q5: Describe a challenge you faced and how you solved it

**A: Real Challenge Example**

"Challenge: **Different CSV formats from different users**

Problem:
- One user: 'Ideal' vs another: 'ideal' vs another: 'IDEAL'
- Same value, different representations
- Model training fails due to unrecognized values
- Or worse: Treats as different categories

Solution (Multi-layered):
1. **Normalization Function**
   ```python
   original = frame['cut']  # ['IDEAL', 'ideal', ...]

   canonical = {
       'ideal': 'Ideal',
       'very good': 'Very Good',
       ...
   }

   frame['cut'] = (original
                   .str.strip()
                   .str.lower()
                   .map(canonical))
   ```

2. **Whitespace Handling**
   - trim() removes leading/trailing spaces
   - regex replace handles multiple spaces
   - Handles 'Ideal', ' Ideal', 'Ideal '

3. **Canonical Matching**
   - Casefold() makes case-insensitive
   - Exact match against canonical values
   - Report any mismatches to admin

4. **Error Reporting**
   - Track how many values normalized
   - Track how many invalid
   - Return detailed report to admin

Result:
- 'IDEAL', 'ideal', 'Ideal' all become 'Ideal'
- Model trains correctly
- Quality control documented"

## Q6: If you had to scale this to 1 million users, what would you change?

**A: Scaling Strategy**

"Major changes needed:

**1. Database: SQLite → PostgreSQL**
- SQLite: Single-writer limitation
- PostgreSQL: Multi-user, multi-process, distributed
- Migration requires adapting SQLite JSON/date functions, placeholders, locking, and schema upgrades

**2. Architecture: Single server → Microservices**
```
Current:
One Flask app handles everything
  ├─ Auth
  ├─ Predictions
  ├─ Model training
  └─ File uploads

Scaled:
Auth Service
  └─ Handles login/registration

Prediction Service
  └─ Fast inference, can scale horizontally

Training Service
  └─ Async model training (doesn't block predictions)

Upload Service
  └─ Handles CSV processing independently
```

**3. Caching Layer: Redis**
- Current: Every prediction loads model from DB
- Scaled: Consider an in-process cache keyed by model version; benchmark before choosing a shared cache
- Cache frequent predictions

**4. Async Processing: Celery**
- Current: Model training blocks request
- Scaled: Queue training job, return immediately
- Process in background

**5. Load Balancing: Multiple Flask instances**
- Current: Single server
- Scaled: 10 servers behind load balancer
  - Requests distributed
  - If one fails, others handle traffic

**6. Static Files: CDN**
- Current: Flask serves CSS/JS
- Scaled: AWS CloudFront, Cloudflare
  - Serve from edge locations
  - Faster globally

**Code Changes Needed:**
- Adapt queries and migrations for the selected database
- Design job publication, failure handling, and model-version invalidation
- Update routes/UI to expose asynchronous training status
- Measure throughput, latency, memory, and lock contention before claiming improvement"

## Q7: What would you do differently if you rebuilt this?

**A: Retrospective Improvements**

"Improvements:

**1. Framework Choice**
- Current: Flask (lightweight)
- Alternative: FastAPI for a typed API with generated documentation
- Trade-off: Async routes alone do not make CPU-bound training asynchronous

**2. Database Modeling**
- Current: Lots of nullable columns
- Better: Use separate tables for related concepts
- Benefit: Better normalization

**3. API Design**
- Current: Traditional forms + redirects
- Better: REST API + SPA frontend
- Benefit: Mobile-friendly, decoupled

**4. Error Handling**
- Current: Generic error messages
- Better: Structured error responses
  ```python
  {
    'status': 'error',
    'code': 'INVALID_CARAT',
    'message': 'Carat must be 0.01-10',
    'field': 'carat'
  }
  ```

**5. Logging**
- Current: Limited logging
- Better: Structured logging (JSON)
  ```python
  logger.info('prediction_made', {
      'user_id': 123,
      'carat': 1.5,
      'predicted_price': 5000,
      'duration_ms': 45
  })
  ```

**6. Testing**
- Current: 69 pytest tests plus manual browser checks; no coverage percentage is claimed
- Next step: Add a persistent browser suite for behavior not covered by pytest
  - Unit tests for each function
  - Integration tests for flows
  - E2E tests in browser

**7. CI/CD**
- Current: Documented local test commands and manual browser checks
- Better: GitHub Actions
  - Run tests automatically on push
  - Deploy to staging
  - Prod deployment requires approval"
