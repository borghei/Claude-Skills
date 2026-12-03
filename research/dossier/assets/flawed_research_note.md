# Research note: how long do tokens last?

## Question

How long do access tokens remain valid before refresh is required?

## Answer

Tokens last seven days according to a popular blog post about the service [1].

## Findings

- Refresh tokens are rotated on every use so the old token stops working immediately.
- The token endpoint returns an error when the client secret is wrong or missing entirely.
- Access tokens are signed with an asymmetric key that the service rotates regularly [2].

## Sources

[1] https://medium.com/@someone/token-lifetimes-explained
[2] https://stackoverflow.com/questions/12345/token-signing
[3] https://reddit.com/r/devops/comments/abc
