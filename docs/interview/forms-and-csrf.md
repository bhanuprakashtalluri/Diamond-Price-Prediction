# Forms and CSRF

[Interview guide](interview-guide.md) | [Documentation](../README.md)

## Web Forms: WTForms + CSRF

### Q: What is CSRF and why is it dangerous?

**A: Cross-Site Request Forgery Attack**

**Scenario: Without CSRF Protection**
```
1. You log into bank.com
   └─ Browser stores session cookie: session_id=abc123

2. Without closing bank tab, you visit attacker.com
   └─ Attacker's page contains:
      <img src="https://bank.com/transfer?to=attacker&amount=1000">

3. Browser sees image request to bank.com
   └─ Automatically includes your session cookie!
   └─ Bank thinks it's really you!

4. $1000 transferred from your account to attacker's!
```

**Root Cause:** Browser automatically includes cookies for same domain

**Solution: CSRF Tokens**
```html
<form method="POST" action="/transfer">
    <!-- Hidden CSRF token -->
    <input type="hidden" name="csrf_token" value="xY7kL9mN2p5..." />

    <input name="amount" value="1000" />
    <button>Transfer</button>
</form>
```

**Protection Mechanism:**
```
1. Server generates random token: xY7kL9mN2p5...
2. Server stores in session
3. Server puts in HTML form

4. User submits form
5. Browser sends token back

6. Server checks:
   - Is token in request?
   - Does it match stored token?
   - If NO: Reject request (400 Bad Request in this app)
```

**Why Attacker Can't Forge:**
```
Attacker can't:
1. Read token from another origin's page (the same-origin policy prevents this)
2. Guess token (randomly generated)
3. See your session (HttpOnly flag)

Attacker CAN:
1. Make request with image/script tag
2. But cannot normally read and include the victim's valid CSRF token.

Result: Attacker's request rejected!
```

**In this project:**
```python
from flask_wtf.csrf import CSRFProtect

CSRFProtect(app)  # Enable CSRF protection

# In templates/base.html
<form method="POST">
    {{ form.hidden_tag() }}  <!-- Adds CSRF token automatically -->
    ... form fields ...
</form>

# In view functions
@app.route('/predict', methods=['POST'])
def predict():
    # Flask-WTF automatically validates CSRF token
    # If invalid, raises 400 Bad Request
    pass
```
