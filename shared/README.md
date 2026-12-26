# orvyne_common

The small shared core for ORVYNE's six Python services (gateway, BATISSE,
WYA, TryOn, VELARIS, Luna Stylist). Each service re-implemented the same
primitives; this package is the single home for the ones with no
service-specific behaviour.

| Module | Replaces per-project copies of |
|---|---|
| `service_tokens` | HS256 JWT sign/verify (gateway identity tokens for downstream calls) |
| `env` | ad-hoc `os.getenv(...)` parsing for bool/int/list settings |
| `rate_limit` | fixed-window counters (slowapi stays for the gateway's HTTP routes) |
| `logging_setup` | per-service logging formatter setup |

Deliberately **stdlib only**: a service can vendor the package or install it
as a path dependency without pulling in another service's requirements.

## Usage

```python
from orvyne_common import sign_service_token, verify_service_token

token = sign_service_token(user_id, "tryon", secret)
user_id = verify_service_token(token, secret, "tryon")  # raises TokenError
```

## Adoption

In a monorepo checkout, add `shared/` to `PYTHONPATH` (or `pip install -e
shared/`). Each service migrates incrementally: downstream token verification
already follows this contract, and other primitives move over as their
in-place copies are touched.

## Tests

```
cd shared && python -m pytest tests -q
```
