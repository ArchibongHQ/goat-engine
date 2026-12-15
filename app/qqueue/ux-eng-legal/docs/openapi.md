# Q109 OpenAPI internal API docs
openapi.json (OpenAPI 3.1) describes the local placeholder API surface for this slice and the
admin screens. At integration it is generated from the shared schemas, rendered behind admin
auth, and validated in CI against the running API. It also enables API security scanning and a
future partner contract. Hand-written drift is the failure mode this prevents.
