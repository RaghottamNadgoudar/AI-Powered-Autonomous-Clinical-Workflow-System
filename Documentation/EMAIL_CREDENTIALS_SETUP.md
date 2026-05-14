# Email Credentials Setup Guide

## Overview

The system now sends new user credentials via email instead of displaying them in the frontend. This improves security by:

- ✅ Preventing password exposure in chat logs
- ✅ Ensuring only the intended recipient receives credentials
- ✅ Generating secure random passwords (12+ characters with mixed case, digits, special chars)
- ✅ Forcing password change on first login

---

## Gmail SMTP Configuration

### Step 1: Enable 2-Factor Authentication

1. Go to your Google Account: https://myaccount.google.com/
2. Navigate to **Security** → **2-Step Verification**
3. Follow the prompts to enable 2FA

### Step 2: Generate App Password

1. Go to: https://myaccount.google.com/apppasswords
2. Select **App**: Mail
3. Select **Device**: Other (Custom name)
4. Enter name: "Clinical Workflow System"
5. Click **Generate**
6. Copy the 16-character app password (remove spaces)

### Step 3: Configure Environment Variables

Edit your `.env` file:

```bash
# Email Service (Gmail SMTP)
GMAIL_ADDRESS="your.email@gmail.com"
GMAIL_APP_PASSWORD="your-16-char-app-password"
FRONTEND_URL="http://localhost:3000"
```

**Important:**
- Use the **App Password**, NOT your regular Gmail password
- Remove all spaces from the app password
- Keep this password secure - it grants full email access

---

## How It Works

### When HR Creates a New User:

1. **Password Generation**
   - System generates a secure random password (12 characters)
   - Contains: uppercase, lowercase, digits, special characters
   - Example: `K7@mPx2$nQ9w`

2. **Email Delivery**
   - Credentials sent to user's email address
   - Professional HTML email with:
     - Full name, role, department
     - Employee ID
     - Temporary password
     - Login link
     - Security instructions

3. **Security Enforcement**
   - User MUST change password on first login
   - `must_change_password` flag set in database
   - Old password becomes invalid after change

4. **HR Response**
   - HR sees: "✅ Credentials sent via email"
   - Password is NOT shown in chat
   - Email delivery status confirmed

---

## Email Template

The system sends a professional HTML email with:

### Header
- 🏥 Clinical Workflow System branding
- Welcome message

### Account Details
- Name, Email, Employee ID
- Role and Department
- Temporary Password (highlighted)

### Security Notice
- ⚠️ Must change password on first login
- Never share password
- Contact admin if suspicious

### Action Button
- Direct link to login page

---

## Testing

### Test Email Delivery

```bash
# From backend directory
python3 -c "
from app.services.email_service import send_new_user_credentials
result = send_new_user_credentials(
    to_email='test@example.com',
    full_name='Test User',
    role='doctor',
    department='icu',
    employee_id='EMP-TEST01',
    temporary_password='Test@1234'
)
print('Email sent:', result)
"
```

### Expected Behavior

1. **Gmail Configured**: Email sent successfully
2. **Gmail Not Configured**: Warning logged, user creation succeeds but no email sent
3. **Invalid Credentials**: Error logged, HR notified

---

## Troubleshooting

### Email Not Sending

**Check 1: Gmail Configuration**
```bash
# Verify .env has Gmail settings
grep GMAIL .env
```

**Check 2: App Password**
- Must be 16 characters
- No spaces
- Generated from Google App Passwords page

**Check 3: 2FA Enabled**
- App passwords only work with 2FA enabled
- Check: https://myaccount.google.com/security

**Check 4: Backend Logs**
```bash
# Check for email errors
tail -f backend/logs/app.log | grep email
```

### Common Errors

**"Gmail not configured"**
- Solution: Add GMAIL_ADDRESS and GMAIL_APP_PASSWORD to .env

**"Authentication failed"**
- Solution: Regenerate app password, ensure 2FA is enabled

**"Connection refused"**
- Solution: Check firewall, ensure port 465 (SMTP SSL) is open

---

## Security Best Practices

### For Administrators

1. **Protect App Password**
   - Store in `.env` file (never commit to git)
   - Use different app passwords for dev/prod
   - Rotate passwords periodically

2. **Monitor Email Delivery**
   - Check backend logs for failed emails
   - Have backup process for manual credential delivery

3. **User Education**
   - Instruct users to check spam folder
   - Provide IT contact for email issues

### For Users

1. **First Login**
   - Check email for credentials
   - Change password immediately
   - Use strong, unique password

2. **Security**
   - Never share password
   - Report suspicious emails
   - Contact IT if email not received

---

## Migration from Old System

### Before (Insecure)
```
HR creates user → Password shown in chat → HR copies/shares manually
```

### After (Secure)
```
HR creates user → Random password generated → Email sent automatically → User changes password
```

### Migration Steps

1. **Update .env** with Gmail credentials
2. **Run migration**: `20260505_add_must_change_password.sql`
3. **Restart backend** to load new config
4. **Test** with a test user creation
5. **Notify HR** of new process

---

## Production Deployment

### Recommended Setup

1. **Dedicated Email Account**
   - Create: `noreply@yourhospital.com`
   - Enable 2FA
   - Generate app password

2. **Email Service Alternatives**
   - Gmail: Good for small deployments (<500 emails/day)
   - SendGrid: Better for production (higher limits, analytics)
   - AWS SES: Enterprise-grade, cost-effective

3. **Monitoring**
   - Log all email attempts
   - Alert on delivery failures
   - Track bounce rates

---

## Future Enhancements

- [ ] Support for SendGrid/AWS SES
- [ ] Email templates customization
- [ ] Delivery status tracking
- [ ] Resend credentials option
- [ ] Email verification before account activation
- [ ] Password reset via email

---

## Support

For issues or questions:
1. Check backend logs: `backend/logs/app.log`
2. Verify Gmail configuration
3. Test with a personal email first
4. Contact system administrator

---

**Last Updated**: May 5, 2026
**Version**: 1.0.0
