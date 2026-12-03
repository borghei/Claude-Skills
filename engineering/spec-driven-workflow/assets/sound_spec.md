# Password Reset — Specification

## Request

- The auth service must email a single-use reset link to the registered address within 30 seconds of a valid request.
  - Given a registered email, when POST /reset is called, then a link is emailed within 30 seconds.
- The auth service must expire a reset link 60 minutes after issue.
  - Given a link issued 61 minutes ago, when it is opened, then status 410 is returned.

## Abuse limits

- The auth service must reject a fourth reset request for one address within 1 hour with status 429.
  - Given 3 requests in the last hour, when a 4th arrives, then status 429 is returned.
