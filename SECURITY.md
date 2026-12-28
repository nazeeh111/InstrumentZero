# Security and physical boundaries

The Lab binds only to loopback. It is a local single-user application; do not expose it through a tunnel or public bind. Host/Origin checks protect requests. Non-browser POST clients need the per-process token from `/api/session`. No endpoint executes submitted code or accepts arbitrary file paths. Imports have size and numeric validation limits.

Sensors require deliberate browser permission and separate capture controls. Numeric observations go to the local engine. Stop controls, family changes and page exit stop tracks. Exports contain the submitted observations and source names. Keep originals and inspect what is visible/audible before enabling a device.

The engine does not actuate hardware. Proposed loads require human setup and supervision. The application's 10 N ceiling is not a safe-load certificate for a specimen. High voltage, hazardous chemistry, lasers, pressure systems and unsupervised robotics are unsupported.

Report ordinary defects through repository issues. Use GitHub private security reporting, when available, for exploitable boundaries involving private data. Never post private recordings or credentials publicly. Report scientific model failures with assumptions and reproducible data.

## Diagnostic policy service

The separate [policy service](docs/arena/CLIENT.md) accepts bounded JSON,
never code. A ticket is a bearer capability. Keep it out of Git, logs,
URLs and public reports. Protect the SQLite file, private setup and full
audit exports. Run only trusted local policies on a participant machine.
The service has a local single-slot design. Public hosting, physical
admission, supervisory oversight and independent review are separate tasks.
See [supervised controls](docs/arena/OPERATOR.md) and [recovery](docs/arena/QUEUE.md).
