# Shared Service Contract

`openapi.json` is the gateway's generated OpenAPI schema - the single contract
all six sub-projects code against (BATISSE, WYA, TryOn, VELARIS, Luna Stylist,
frontend).

## Regenerate

From `ar-vr/`:

```bash
python3 scripts/export_openapi.py
```

CI re-runs the export and fails if the committed file is stale, so route
changes must regenerate the contract in the same commit.

## Generate a typed client

```bash
npx openapi-typescript contracts/openapi.json -o src/lib/gateway-types.ts
```

The schema is generated from the FastAPI app, so it always matches the routes
that actually ship.
