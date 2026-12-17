# Seeded violations (AC-1)
| Rule | Where |
|---|---|
| CODE-SEC-001 | `TEST_AADHAAR`, `TEST_PAN` hard-coded |
| CODE-SEC-002 | `log.info(...)` with aadhaar/mobile |
| CODE-SEC-003 | `api_key` / `DB_PASSWORD` (Gitleaks) |
| CODE-SEC-004 | `hashlib.md5` |
| CODE-SEC-005 | Aadhaar handled, no encryption/masking |
| CODE-SEC-006 | no audit log |
| CODE-SEC-007 | no log retention config |
| CODE-CON-001 | no consent records |
| CODE-CON-002 | no withdraw-consent endpoint |
| CODE-RET-001 | no deletion logic |
| CODE-DPR-001..004 | no access/erasure/grievance/nomination endpoints |
| CODE-CHD-001 | guardian/student data, no parental consent |
| CODE-CHD-002 | react-ga / Segment / Mixpanel with child data |
| CODE-TP-001 | Mixpanel, OpenAI, Google Analytics, Segment |
