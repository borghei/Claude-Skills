# Authentication flow

The auth middleware validates the session token on every request.
Tokens expire after thirty minutes of inactivity.

## Refresh

The refresh endpoint issues a new token when the old one is close to expiry.
