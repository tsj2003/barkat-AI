# BOL — CLAUDE.md
## AUTHORITATIVE ENGINEERING CONTRACT
## Shop OS + SaaS + GSP / Solution Provider + Live IRP/E-Invoice/E-Way

> **This file is the source of truth for this repository.**
>
> **BOL is one product and one repository.**
>
> BOL includes:
> 1. the shop-side business operating system,
> 2. the multi-tenant SaaS platform,
> 3. the GSP / solution-provider layer,
> 4. live IRP/e-Invoice integration,
> 5. live E-Way Bill integration.
>
> Do NOT split these into another repository.
> Do NOT remove any of these responsibilities.
> Do NOT reinterpret this scope as “shop-only”.

---

# 1. PRODUCT DEFINITION

BOL is a production-grade Indian business platform for shops and SMBs.

It combines:

```text
SHOP OPERATING SYSTEM
    +
MULTI-TENANT SAAS
    +
GSP / SOLUTION PROVIDER
    +
LIVE IRP / E-INVOICE
    +
LIVE E-WAY BILL
```

The product must support the complete business lifecycle:

```text
Speak / Type
    ↓
Interpret
    ↓
Draft
    ↓
Human confirmation: HAAN
    ↓
Canonical transaction
    ↓
GST / Tax
    ↓
Inventory
    ↓
Khata / Payments
    ↓
Accounting
    ↓
PDF / Print / Share
    ↓
Compliance orchestration
    ↓
IRP / GSP
    ↓
IRN + Signed QR
    ↓
E-Way Bill where required
    ↓
Final customer document
```

The local business transaction must remain correct even if a government/provider service is temporarily unavailable.

External compliance operations are asynchronous and separately stateful.

---

# 2. NON-NEGOTIABLE RULES

## 2.1 BOL MUST NOT BE REDUCED TO A LOCAL-ONLY SHOP APP

The following are in scope:

- multi-tenancy
- tenant isolation
- users
- businesses
- branches
- RBAC
- subscriptions/plans
- provider management
- GSTIN onboarding
- taxpayer onboarding
- provider credentials
- secure secret storage
- encryption
- IRP authentication
- Generate IRN
- Cancel IRN
- Get IRN
- document lookup
- GSTIN details
- signed invoice response
- signed QR
- E-Way Bill generation
- E-Way Bill lookup
- E-Way Bill cancellation
- supported Part-B operations
- retry
- queue
- idempotency
- reconciliation
- audit
- observability
- production operations

## 2.2 BOL MUST NOT BE JUST A GSP

The business application remains first-class.

Do not let provider/compliance complexity leak into ordinary counter workflows.

## 2.3 NEVER FAKE GOVERNMENT SUCCESS

Never fabricate:

- IRN
- acknowledgement number
- acknowledgement date
- signed government QR
- EWB number
- government validity
- government response
- government status

Mocks are allowed only in explicitly named test/mock fixtures and must never be used by production code paths.

---

# 3. CORE PRODUCT PRINCIPLE

The business transaction is the center.

```text
                        CANONICAL TRANSACTION
                                  │
             ┌────────────────────┼────────────────────┐
             ▼                    ▼                    ▼
           TAX                INVENTORY            ACCOUNTING
             │                    │                    │
             └────────────────────┼────────────────────┘
                                  ▼
                         COMPLIANCE ORCHESTRATOR
                                  │
                    ┌─────────────┴─────────────┐
                    ▼                           ▼
                 E-INVOICE                    E-WAY
                    │                           │
                    ▼                           ▼
                IRP / GSP                   EWB API
                    │                           │
                    └─────────────┬─────────────┘
                                  ▼
                             FINAL DOCUMENT
```

Never build separate financial truth for:

- invoice
- PDF
- GST export
- e-Invoice JSON
- inventory
- khata
- accounting

All must derive from canonical domain data.

---

# 4. REPOSITORY AUDIT — FIRST ACTION

Before large modifications:

1. inspect the entire repository;
2. identify frontend/backend/runtime;
3. identify local and server databases;
4. identify authentication;
5. identify current shop/account model;
6. inspect existing invoice flow;
7. inspect stock;
8. inspect khata;
9. inspect GST;
10. inspect PDF;
11. inspect UPI;
12. inspect WhatsApp;
13. inspect offline/sync;
14. inspect AI/voice;
15. inspect existing e-Invoice/e-Way features;
16. inspect existing tests;
17. inspect migrations;
18. inspect deployment/configuration;
19. search for TODO/FIXME/stub/mock/fake code;
20. search for security-sensitive code.

Create:

```text
docs/ARCHITECTURE_AUDIT.md
```

But do NOT stop after the audit.

The audit is an intermediate artifact.

After the audit, continue implementation.

---

# 5. TARGET ARCHITECTURE

Use a modular architecture.

Preferred conceptual structure:

```text
app/
  accounts/
  auth/
  tenants/
  businesses/
  branches/
  godowns/
  users/
  roles/
  permissions/

  parties/
  catalog/
  sales/
  purchases/
  returns/
  payments/
  khata/
  accounting/
  inventory/
  gst/
  documents/
  reports/
  exports/
  notifications/
  ai/
  voice/

  compliance/
    onboarding/
    einvoice/
    ewaybill/
    providers/
    crypto/
    credentials/
    reconciliation/
    jobs/

  subscriptions/
  platform_admin/
  audit/
  observability/
```

Adapt to the existing codebase rather than blindly replacing it.

Prefer incremental refactoring over unnecessary rewrites.

---

# 6. MULTI-TENANCY

BOL is a true multi-tenant SaaS.

Core hierarchy:

```text
Tenant
  └── Business
        ├── Branch
        ├── Godown
        ├── GST Registration
        ├── Users
        ├── Customers
        ├── Suppliers
        ├── Products
        ├── Invoices
        ├── Purchases
        ├── Inventory
        ├── Khata
        └── Accounting
```

Every tenant-owned record must be isolated.

Use appropriate:

```text
tenant_id
business_id
```

where logically required.

Tenant context must come from authenticated server-side context.

Never trust a tenant/business ID supplied by the browser.

Enforce isolation in:

1. authentication context,
2. authorization,
3. services,
4. repositories,
5. database constraints,
6. database row-level security where practical.

Test tenant isolation explicitly.

---

# 7. AUTHENTICATION

Support secure:

- account creation
- login
- logout
- session management
- password/PIN/OTP mechanisms appropriate to the existing product
- refresh/session rotation where applicable
- account recovery
- device/session management

Never place secrets in frontend bundles.

Never store passwords or sensitive credentials in plaintext.

---

# 8. RBAC

Implement structured roles.

Minimum roles:

```text
OWNER
ADMIN
ACCOUNTANT
MUNIM
SALES
PURCHASE
INVENTORY
VIEWER
CA
```

Permissions should be granular.

Examples:

```text
invoice.create
invoice.edit
invoice.finalize
invoice.cancel
invoice.export

purchase.create
purchase.edit

payment.create
receipt.create

khata.view
khata.edit

inventory.view
inventory.adjust
inventory.transfer

gst.view
gst.manage

einvoice.view
einvoice.generate
einvoice.cancel

eway.view
eway.generate
eway.cancel

gstin.manage
provider.manage
credentials.manage

users.manage
roles.manage
audit.view
```

Provider credentials must never be visible to ordinary business users.

---

# 9. SUBSCRIPTIONS / PLANS

BOL is a SaaS product.

Implement a feature-entitlement system rather than scattering hardcoded plan checks throughout the UI.

Support concepts such as:

```text
Plan
Subscription
Feature
Entitlement
Usage Limit
Trial
Renewal
Suspension
```

Examples of feature flags:

```text
basic_billing
inventory
advanced_inventory
gst
einvoice
eway
multi_user
advanced_reports
ai
whatsapp
sms
online_store
```

A plan change must not require changing application business logic.

---

# 10. BUSINESS MASTER DATA

Support:

```text
Business
GST Registration
Branch
Godown
Bank Account
UPI Account
Invoice Series
Invoice Settings
Tax Settings
Document Templates
```

A business can have multiple GST registrations where applicable.

GST registrations must be separate entities from the generic business record.

---

# 11. PARTIES

Customers:

```text
id
business_id
name
phone
email
gstin
pan
address
state
state_code
pincode
billing_address
shipping_address
credit_limit
opening_balance
payment_terms
price_policy
status
```

Suppliers should have the analogous structure.

Never silently combine two distinct parties.

Ambiguous matches must be displayed for confirmation.

---

# 12. PRODUCTS / CATALOG

Product must support:

- name
- SKU
- category
- brand
- HSN/SAC
- GST rate
- unit
- purchase price
- sale price
- MRP
- barcode
- aliases
- reorder level
- tax-inclusive/exclusive pricing
- variants
- batch tracking
- expiry tracking
- serial tracking
- IMEI tracking
- OCR-assistance metadata where required

For variants, prefer structured attributes.

Example:

```text
Product: Plywood
Thickness: 18mm
Length: 8ft
Width: 4ft
```

Do not encode all attributes into an opaque text label when structured fields are appropriate.

---

# 13. SPEECH / NATURAL LANGUAGE

BOL is voice-first/phone-first.

The flow is:

```text
Owner speaks/types
    ↓
Rules
    ↓
Local model when enabled
    ↓
Optional rented model when enabled
    ↓
Catalog/party matching
    ↓
Structured sale draft
    ↓
Human reads draft
    ↓
HAAN
```

Rules execute first:

```text
app/rule_parser.py
```

Confident rules should require:

- zero network
- zero cloud model
- deterministic extraction

Extractor drivers:

```text
none
local
openai
openrouter
```

Default:

```text
none
```

Voice drivers:

```text
browser
local
sarvam
```

Default:

```text
browser
```

Missing local model files must degrade gracefully to `none`.

The counter must never crash because an AI/STT dependency is unavailable.

---

# 14. AI PRIVACY

Cloud models may receive only explicitly permitted non-sensitive context.

Allowed examples:

- raw user utterance
- catalog aliases
- safe parsing context

Never send to cloud models:

- khata
- ledger
- customer balances
- supplier balances
- GSTIN lists
- financial statements
- private transaction history
- payment history
- bank account details
- IRP credentials

The AI must not be the source of truth for:

- GST
- invoice totals
- stock
- balances
- payments
- accounting

AI calls deterministic internal services for those values.

---

# 15. HUMAN CONFIRMATION

Every bill is:

```text
DRAFT
```

until the human explicitly confirms:

```text
HAAN
```

Silent auto-posting is a bug.

Typical workflow:

```text
Ramesh
3 × Switch
₹1,770
Udhaar

[HAAN — BILL BANAO]
[CANCEL]
```

Only after HAAN should the fiscal/business transaction be committed.

---

# 16. SHOP COUNTER UX

The counter is phone-first.

Use:

- large touch targets
- minimal typing
- big totals
- quick item search
- barcode scan
- voice input
- simple payment selection
- Hinglish/Hindi/English
- bottom navigation

Typical counter flow:

```text
Search / Speak
→ Item
→ Quantity
→ Rate
→ Discount
→ Party if needed
→ Payment
→ HAAN
```

Do not turn normal shop billing into ERP data entry.

---

# 17. CASH VS CREDIT / KHATA

Do not create a ledger for every casual cash transaction.

Example:

> “Raj ko 30 ka switch cash”

should mean:

```text
bill = Raj
payment = cash
no automatic permanent khata creation
```

Credit/udhaar requires party/ledger semantics.

Example:

> “Ramesh ko 40 bag udhaar”

should use or create the appropriate party ledger with explicit intent.

---

# 18. SALES

Support:

- GST invoice
- non-GST invoice where applicable
- retail sale
- wholesale sale
- B2B
- B2C
- cash
- UPI
- bank
- credit
- partial payment
- multiple payment modes
- discounts
- quotations
- estimates
- proforma invoices
- delivery challans
- credit notes
- debit notes
- sales returns
- sales orders where included in the current product scope

---

# 19. PURCHASES

Support:

- purchase bill
- supplier
- items
- GST
- discount
- payment
- credit/payable
- stock inward
- purchase returns

Purchases must update the appropriate:

```text
inventory
supplier balance
input tax data
accounting effects
```

---

# 20. PAYMENTS / RECEIPTS

Support:

```text
cash
UPI
bank
cheque where applicable
credit
part payment
advance
invoice payment
party-level payment
```

Payments are transactions.

Never model payment only as:

```text
paid = true
```

Maintain transaction history.

---

# 21. KHATA / LEDGER

Khata must be transaction-driven.

Examples:

```text
Opening Balance
Credit Sale
Receipt
Debit Adjustment
Credit Adjustment
Return
Other supported transaction
```

Balance invariant:

```text
closing
=
opening
+ debit/credit activity
- receipts/payments
± adjustments
```

Use the application's canonical direction conventions consistently.

A Munim query such as:

> “Ramesh ka kitna udhaar?”

must return the exact local balance from the ledger.

---

# 22. AGING

Support aging buckets such as:

```text
0–30
31–60
61–90
90+
```

Make buckets configurable if the product requires.

Distinguish:

```text
total outstanding
overdue
not yet due
```

---

# 23. MONEY AND FINANCIAL PRECISION

Never use binary floating point as the financial source of truth.

Use:

```text
integer paise
```

or exact decimal types.

For example:

```text
₹1,250.50
=
125050 paise
```

Quantities should use exact decimal precision appropriate to the item.

All authoritative calculations must be deterministic.

---

# 24. TAX ENGINE

Create a canonical:

```text
TaxCalculationService
GSTCalculationService
GSTValidationService
```

Support configured/current applicable rates, including:

```text
0%
5%
18%
40%
```

and:

- CGST
- SGST
- IGST
- CESS
- taxable value
- tax-inclusive price
- tax-exclusive price
- line discount
- invoice discount
- rounding
- reverse charge where supported
- B2B
- B2C
- exports/SEZ where supported
- credit notes
- debit notes
- returns

Do not duplicate GST formulas in separate modules.

---

# 25. FINANCIAL INVARIANTS

Invoice:

```text
invoice_total
=
sum(line amounts)
+ charges
- discounts
+ taxes
± rounding
```

Accounting:

```text
total_debit = total_credit
```

Inventory:

```text
opening
+ inward
- outward
= closing
```

These invariants must have automated tests.

---

# 26. ACCOUNTING

BOL need not be a full ERP, but financial effects must be internally consistent.

Example:

Cash sale:

```text
Dr Cash
    Cr Sales
    Cr Output GST
```

Credit sale:

```text
Dr Customer
    Cr Sales
    Cr Output GST
```

Customer receipt:

```text
Dr Cash/Bank
    Cr Customer
```

Purchase:

```text
Dr Inventory/Expense
Dr Input GST
    Cr Supplier/Cash
```

Do not duplicate journal-generation logic throughout the application.

---

# 27. INVENTORY

Use a stock ledger.

Movement types may include:

```text
OPENING
PURCHASE
SALE
SALE_RETURN
PURCHASE_RETURN
TRANSFER_IN
TRANSFER_OUT
ADJUSTMENT_IN
ADJUSTMENT_OUT
WASTAGE
```

Do not silently mutate stock quantities.

Stock adjustments must be explainable and auditable.

---

# 28. STOCK OVERRIDE

When stock is insufficient, warn the user.

Example:

> Stock mein itna available nahi hai. Phir bhi sale karna hai?

If policy allows and user confirms:

```text
controlled negative-stock override
```

Record it.

Never silently allow negative stock.

---

# 29. SERIAL / IMEI

For configured serial/IMEI products:

```text
purchase
→ capture serial/IMEI
→ unit enters stock
→ sale
→ exact unit leaves stock
```

Do not allow duplicate active serial/IMEI records where uniqueness is required.

---

# 30. BATCH / EXPIRY

Support:

```text
Batch
Expiry
Quantity
Purchase rate
```

where configured.

Do not reduce batch information to free-form text.

---

# 31. BARCODE

Support:

- barcode storage
- barcode lookup
- barcode scanning
- barcode generation
- multiple barcodes where required

Barcode resolution should be fast enough for counter use.

---

# 32. OCR

OCR is untrusted input.

It may extract:

- product
- quantity
- price
- invoice number
- GSTIN
- HSN
- supplier

But extracted values MUST pass ordinary application validation.

OCR must never bypass:

- tax validation
- stock validation
- accounting validation
- authorization

---

# 33. INVOICE NUMBERING

Invoice numbering must be database-safe.

Sequence must understand:

```text
business
financial year
series
```

Never implement:

```text
read last number
+ 1
```

without transactional locking/atomicity.

Enforce uniqueness at database level.

---

# 34. IMMUTABLE DOCUMENT SNAPSHOT

Once finalized, preserve historical facts.

Store snapshots as required for:

- business details
- customer details
- supplier details
- item details
- tax details
- addresses
- prices
- totals
- transport data
- compliance results

Changing a customer's address tomorrow must not rewrite yesterday's invoice.

---

# 35. MULTI-GSTIN BUSINESS MODEL

A business may have separate GST registrations.

Model:

```text
Business
   ├── GST Registration A
   ├── GST Registration B
   └── Non-GST context where applicable
```

Each GST registration should carry its own:

- GSTIN
- legal/trade identity
- address
- state
- state code
- registration metadata
- compliance configuration
- e-Invoice configuration
- EWB configuration

---

# 36. LIVE E-INVOICE PLATFORM

BOL MUST implement live solution-provider/GSP/IRP functionality in this repository.

Provider abstraction:

```text
EInvoiceProvider
```

Operations:

```text
onboardTaxpayer()
sendOtp()
verifyOtp()
configureCredentials()
authorize()
authenticate()
generateIRN()
cancelIRN()
getIRN()
getInvoiceByDocument()
getGSTINDetails()
healthCheck()
```

Provider adapters must be isolated from core business logic.

Example:

```text
IRISProvider
```

and future supported providers may implement the same interface.

Never hard-code provider endpoints into invoice controllers.

---

# 37. TAXPAYER / GSTIN ONBOARDING

Build a resumable onboarding state machine.

Example:

```text
DRAFT
GSTIN_SUBMITTED
GSTIN_VERIFIED
OTP_SENT
OTP_VERIFIED
CREDENTIALS_PENDING
CREDENTIALS_CONFIGURED
AUTHORIZATION_PENDING
AUTHORIZED
READY
FAILED
SUSPENDED
REVOKED
```

OTP must never be persisted as plaintext.

Use expiration and attempt limits.

Onboarding progress must survive the user leaving the screen.

---

# 38. PROVIDER CREDENTIAL VAULT

Sensitive provider data must be securely stored.

Examples:

- provider client credentials
- IRP credentials
- tokens where persistence is required
- encryption keys/material
- provider secrets

Never expose these to:

- frontend
- ordinary API responses
- browser localStorage
- logs
- analytics
- audit payloads
- Git

Use a production-grade secret-management architecture.

Prefer:

```text
KMS / Secrets Manager / Vault
+
envelope encryption
+
key versioning
+
rotation
```

Application-level encryption must use authenticated encryption.

---

# 39. CRYPTOGRAPHY

Create centralized:

```text
CryptoService
```

Possible responsibilities:

```text
encryptRequest()
decryptResponse()
verifySignature()
```

Use the CURRENT official provider contract.

Do not invent cryptography.

Do not duplicate cryptographic code.

Crypto tests must include:

- valid payload
- corrupted payload
- wrong key
- malformed ciphertext
- replay/nonce conditions where applicable

---

# 40. E-INVOICE GENERATION FLOW

Correct production sequence:

```text
User requests e-Invoice
        ↓
Check eligibility
        ↓
Server-side invoice validation
        ↓
Freeze invoice snapshot
        ↓
Build canonical IRP payload
        ↓
Validate against current provider schema
        ↓
Generate idempotency key
        ↓
Create compliance job
        ↓
Worker authenticates
        ↓
Encrypt according to provider contract
        ↓
Call provider/IRP
        ↓
Receive response
        ↓
Decrypt/verify
        ↓
Persist IRN
        ↓
Persist acknowledgement
        ↓
Persist signed QR
        ↓
Update compliance status
        ↓
Regenerate/finalize compliance-aware PDF
```

Never mark success before actual provider confirmation.

---

# 41. E-INVOICE STATUS

Use explicit states:

```text
NOT_APPLICABLE
PENDING
PROCESSING
GENERATED
FAILED
UNKNOWN
CANCELLED
```

Separate invoice status from e-Invoice status.

Example:

```text
invoice_status = FINALIZED
einvoice_status = PROCESSING
```

This is valid and expected.

---

# 42. TIMEOUT / UNKNOWN RESULT

Critical rule:

A network timeout after a provider request does NOT prove that IRN generation failed.

Correct:

```text
TIMEOUT
↓
UNKNOWN
↓
lookup/reconciliation
↓
FOUND → SUCCESS
NOT_FOUND → retry when safe
```

Never blindly send another Generate IRN request after an ambiguous timeout.

---

# 43. IDEMPOTENCY

Protect fiscal operations against duplicate submission.

Document identity must account for the provider's current document rules.

Build:

```text
ComplianceRequest
ComplianceAttempt
IdempotencyKey
PayloadHash
```

Before retrying, inspect previous attempt state.

Use provider lookup/reconciliation where supported.

---

# 44. RETRY POLICY

Classify provider errors:

```text
TRANSIENT
PERMANENT
UNKNOWN
```

Transient:

- timeout
- network error
- 5xx
- temporary unavailable
- rate limit

Use:

```text
exponential backoff
jitter
bounded attempts
```

Permanent:

- invalid credentials
- invalid GST data
- validation error
- duplicate
- unauthorized

Do not retry forever.

Unknown:

- reconcile first.

---

# 45. COMPLIANCE JOB QUEUE

Use a real job queue for external compliance operations.

Jobs:

```text
EINVOICE_GENERATE
EINVOICE_CANCEL
EINVOICE_RECONCILE

EWB_GENERATE
EWB_CANCEL
EWB_RECONCILE

GSTIN_SYNC
PROVIDER_HEALTHCHECK

PDF_GENERATE
NOTIFICATION_SEND
```

Every job needs:

```text
job_id
tenant_id
business_id
entity_id
correlation_id
attempt_count
status
timestamps
error_class
```

The job must be idempotent.

---

# 46. E-WAY BILL

Implement live supported EWB functionality through configured provider APIs.

Support where applicable:

- generate EWB
- generate by IRN
- get EWB
- cancel EWB
- update Part-B
- transport mode
- transporter
- vehicle
- distance
- dispatch
- ship-to
- other required transport data

Do not fabricate EWB numbers.

---

# 47. EWB STATUS

Use explicit states:

```text
NOT_APPLICABLE
PENDING
PROCESSING
GENERATED
FAILED
UNKNOWN
CANCELLED
EXPIRED
```

Never overwrite an official result with guessed local state.

---

# 48. RECONCILIATION

Build explicit reconciliation.

Examples:

```text
Local invoice exists
+
External IRN exists
```

```text
Local invoice exists
+
Provider result unknown
```

```text
Local status says processing
+
Provider says generated
```

```text
Local status says generated
+
Provider lookup disagrees
```

Resolution must be deterministic and auditable.

---

# 49. FINAL PDF

The final invoice PDF may contain:

- invoice details
- GST details
- business details
- customer details
- line items
- tax breakup
- totals
- payment information
- UPI QR
- IRN
- acknowledgement
- signed government QR where legitimately returned
- EWB number
- transport details

The PDF must never invent government compliance values.

UPI payment QR is NOT the same thing as signed government e-Invoice QR.

---

# 50. WHATSAPP / SMS / EMAIL

Create provider abstractions:

```text
WhatsAppProvider
SMSProvider
EmailProvider
PushProvider
```

Messaging is asynchronous.

A failed WhatsApp delivery must not roll back a successfully finalized invoice.

Track:

```text
queued
sent
delivered
failed
```

---

# 51. REPORTS

Minimum product reports:

### Sales

- daily
- monthly
- item-wise
- party-wise
- GST-wise
- payment-wise

### Purchase

- supplier-wise
- item-wise
- tax-wise
- outstanding

### Inventory

- stock summary
- stock movement
- low stock
- stock valuation
- batch
- expiry
- serial
- godown

### Khata

- customer outstanding
- supplier outstanding
- ledger
- aging
- receipts
- payments

### GST / Compliance

- B2B
- B2C
- HSN summary
- tax summary
- credit notes
- debit notes
- e-Invoice status
- EWB status

### Accounting

- day book
- cash book
- bank book
- trial balance
- P&L
- balance sheet

ERP-depth is allowed as architecture permits, but must not compromise the fast shop loop.

---

# 52. EXPORTS

Support appropriate:

```text
CSV
Excel
JSON
PDF
```

and accounting/CA-compatible exports.

Large exports should run as background jobs.

---

# 53. OFFLINE-FIRST SHOP OPERATION

The shop counter should continue working when external services are unavailable.

Local path:

```text
create draft
→ calculate
→ HAAN
→ finalize locally
→ update stock
→ update khata
→ print
```

Then external compliance can happen when online.

But because BOL is also a live GSP/IRP platform:

```text
local invoice
→ compliance queue
→ provider
```

must be clearly separated.

Offline must NEVER fabricate a government success.

---

# 54. SYNC / OUTBOX

For offline or distributed client operation, use an outbox pattern where appropriate:

```text
local transaction
↓
local outbox event
↓
sync
↓
server transaction
↓
ack
```

Fiscal operations require conflict-safe handling.

Never blindly merge two competing finalized fiscal documents.

---

# 55. DATABASE TRANSACTIONS

Critical business operations must be atomic.

A sale finalization may include:

```text
invoice
invoice items
tax lines
stock movement
payment
khata
accounting
audit
outbox/compliance event
```

Commit as one logical transaction where appropriate.

Do not allow partial financial state.

---

# 56. AUDIT LOG

Audit at minimum:

```text
login
GSTIN onboarding
authorization
credential configuration
IRN generation
IRN cancellation
EWB generation
EWB cancellation
invoice finalization
invoice cancellation
payment
stock adjustment
party changes
product changes
role changes
subscription changes
```

Audit records need:

```text
actor
tenant
business
timestamp
action
entity
entity_id
correlation_id
sanitized metadata
```

Never store secrets in audit logs.

---

# 57. OBSERVABILITY

Use structured logs.

Every request should carry:

```text
request_id
correlation_id
tenant_id
business_id
user_id
```

Provider telemetry:

```text
provider
operation
duration
status
error_class
```

Metrics:

```text
invoice_created_total
einvoice_success_total
einvoice_failure_total
eway_success_total
eway_failure_total
provider_latency
provider_error_rate
queue_depth
retry_count
reconciliation_count
```

Health endpoints:

```text
/health
/ready
/metrics
```

Do not expose secrets.

---

# 58. SECURITY

Implement:

- TLS
- secure headers
- CORS allowlist
- authentication
- authorization
- RBAC
- object-level access control
- rate limiting
- request validation
- payload limits
- secure cookies/tokens
- password hashing
- encrypted secrets
- key rotation strategy
- audit logging
- backups
- restore procedures

Protect against:

```text
IDOR
tenant breakout
privilege escalation
SQL injection
XSS
CSRF where applicable
secret leakage
replay
duplicate fiscal operations
mass assignment
```

---

# 59. PROVIDER ABSTRACTION

Business logic must never directly depend on one provider.

Correct:

```text
InvoiceService
    ↓
ComplianceOrchestrator
    ↓
EInvoiceProvider
    ↓
Provider Adapter
```

and:

```text
EWBService
    ↓
EWayBillProvider
    ↓
Provider Adapter
```

This allows provider replacement without rewriting the business layer.

---

# 60. CURRENT OFFICIAL API CONTRACT

Government/provider contracts can change.

Do not rely on stale examples.

At implementation time:

1. use the latest official documentation for the selected IRP/GSP provider;
2. implement the exact endpoint/payload/encryption rules;
3. pin schema versions when appropriate;
4. maintain fixture tests;
5. record contract version/source;
6. update adapters when the external contract changes.

Never invent endpoints.

Never infer undocumented government behavior and treat it as fact.

---

# 61. COMPLIANCE RULE ENGINE

Government business rules may change.

Do not scatter changing rules through random controllers.

Use versioned compliance rules with concepts such as:

```text
rule_id
version
effective_from
effective_to
scope
condition
source
```

Examples:

- invoice reporting deadlines
- document eligibility
- validation rules
- tax master changes
- EWB rules

Rules must be testable and updateable.

---

# 62. TESTING STRATEGY

The test suite must cover all critical layers.

## Unit

- tax
- rounding
- discount
- invoice totals
- inventory
- khata
- accounting
- invoice numbering
- eligibility
- idempotency
- permissions

## Integration

- database
- queue
- provider adapters
- cryptography
- storage
- PDF
- notifications

## E2E

```text
create tenant
→ create business
→ configure GSTIN
→ onboard provider
→ authorize taxpayer
→ create product
→ create customer
→ create invoice
→ HAAN
→ stock
→ khata
→ payment
→ Generate IRN
→ signed QR
→ Generate EWB
→ final PDF
```

## Security

- tenant breakout
- IDOR
- RBAC bypass
- secret leakage
- auth bypass
- malformed payloads
- rate abuse

---

# 63. PROVIDER TESTING

Use:

```text
development
test
sandbox
production
```

with completely separated configuration.

Sandbox tests may use controlled mock/fake fixtures only inside test infrastructure.

Production code must use actual provider responses.

---

# 64. PRODUCTION CONFIGURATION

Separate environment values:

```text
APP_ENV
DATABASE_URL
REDIS_URL

AUTH_SECRET

ENCRYPTION_MASTER_KEY
KMS_CONFIGURATION

PROVIDER_NAME

IRP_SANDBOX_URL
IRP_PRODUCTION_URL

IRP_PORTAL_ID
IRP_CLIENT_ID
IRP_CLIENT_SECRET

EWB_PROVIDER_CONFIG
QUEUE_CONFIG

STORAGE_CONFIG
NOTIFICATION_CONFIG
```

Do not commit real secrets.

Provide:

```text
.env.example
```

without real credentials.

---

# 65. BACKUP / DISASTER RECOVERY

Provide:

- automated DB backups
- backup encryption
- restore verification
- migration safety
- documented recovery procedure
- disaster recovery runbook

Test restore, not just backup creation.

---

# 66. DATA RETENTION

Fiscal/compliance records must not be casually hard-deleted.

Prefer:

```text
cancel
void
return
credit note
debit note
adjustment
```

depending on transaction type.

Use soft deletion for master data where appropriate.

Follow applicable retention/compliance requirements.

---

# 67. ADMIN / OPERATIONS CONSOLE

Provide platform operations for authorized administrators.

Views:

```text
Tenants
Businesses
GSTINs
Providers
Provider health
E-Invoice jobs
EWB jobs
Failed jobs
Unknown jobs
Retry queue
Audit logs
Subscriptions
Usage
```

Actions where authorized:

```text
retry
reconcile
inspect sanitized payload
inspect provider metadata
suspend
resume
switch permitted configuration
```

Never display raw secrets.

---

# 68. DASHBOARD

Business dashboard should prioritize shop utility:

```text
Today's Sale
Today's Collection
Outstanding
Low Stock
Recent Bills
Recent Payments
Pending E-Invoices
Pending EWBs
```

Platform admin dashboard is separate from the shop dashboard.

Do not overload the shopkeeper's home screen with GSP infrastructure.

---

# 69. AI / MUNIM TOOL CONTRACT

AI tool calls should use typed deterministic tools.

Examples:

```text
get_customer_outstanding()
get_customer_ledger()
get_stock()
find_product()
find_party()
create_sale_draft()
calculate_invoice_preview()
get_today_sales()
```

Financial reads come from authoritative services.

Financial writes require confirmation and authorization.

---

# 70. VOICE TRAINING SIGNAL

Confirmed sale data:

```text
raw utterance
→ confirmed sauda
```

is valuable gold data.

Voided/unconfirmed drafts are not gold.

Store training data safely and avoid leaking private business data to external services.

---

# 71. PRODUCT LANGUAGE

Hinglish, Hindi and English are first-class.

Examples:

```text
Saaman
Party
Khata
Udhaar
Receipt
Payment
Stock
Kam Stock
Bill
Invoice
Sale
Purchase
Wapas
```

The product may use formal GST/compliance terminology where required.

Normal shop flow should remain natural.

---

# 72. WHAT “WORLD CLASS” MEANS

World class does NOT mean maximum number of screens.

It means:

```text
fast matching
+
clear draft
+
correct GST
+
correct money
+
correct stock
+
correct khata
+
safe confirmation
+
reliable compliance
+
clear failures
+
strong recovery
```

A shopkeeper should understand the draft in seconds.

A CA should trust the resulting numbers.

An operations engineer should be able to diagnose provider failures.

---

# 73. SMALL-DIFF RULE

Prefer:

- small diffs
- existing style
- existing modules
- incremental migrations
- focused refactors
- explicit tests

Do not rewrite the whole codebase because a cleaner architecture seems attractive.

Do not duplicate existing business logic.

---

# 74. NO PARALLEL IMPLEMENTATION

Before creating a new module:

1. search the repository;
2. find the existing implementation;
3. understand it;
4. extend it where practical;
5. remove duplication only when safe.

There must not be two competing:

```text
TaxService
InvoiceCalculator
StockEngine
KhataEngine
```

inside the project.

---

# 75. CHANGE PROCESS

For every feature:

```text
inspect
↓
design
↓
implement
↓
test
↓
integrate
↓
run full suite
↓
fix failures
↓
verify manually
```

Never stop at “code written”.

---

# 76. PHASES

Use these phases as an execution order, not as documentation-only tasks.

## Phase 0
Repository audit and target architecture.

## Phase 1
Foundation, auth, database and migrations.

## Phase 2
Multi-tenancy, users, roles, permissions.

## Phase 3
Business/GST masters.

## Phase 4
Sales, purchases, payments, khata.

## Phase 5
Inventory, barcode, batch, expiry, serial/IMEI.

## Phase 6
Canonical tax/accounting engine.

## Phase 7
PDF, print, UPI, notifications, reports.

## Phase 8
Offline/sync/outbox.

## Phase 9
Provider abstraction, credential vault, crypto.

## Phase 10
GSTIN/taxpayer onboarding.

## Phase 11
IRP sandbox integration.

## Phase 12
Live e-Invoice.

## Phase 13
Live EWB.

## Phase 14
Retries, reconciliation, observability.

## Phase 15
Subscriptions and platform admin.

## Phase 16
AI/voice/automation improvements.

## Phase 17
Security hardening.

## Phase 18
Production readiness.

After every phase:

```text
implement
→ migrate
→ test
→ typecheck
→ lint
→ verify
```

Do not advance with critical failures.

---

# 77. EXTERNAL DEPENDENCIES

External credentials/approvals may be required.

Examples:

- provider account
- sandbox credentials
- production credentials
- IP allowlisting
- taxpayer authorization
- provider agreement
- API subscription
- production activation

These are deployment dependencies.

They are NOT reasons to leave the software implementation as a stub.

When credentials are unavailable:

- build the actual integration architecture;
- implement the provider adapter;
- implement real request/response models;
- implement crypto;
- implement queue/retry/reconciliation;
- build sandbox configuration;
- add fixtures;
- document the exact external dependency;
- never fake production success.

---

# 78. DEFINITION OF DONE — SHOP

A shop user can:

```text
login
↓
open business
↓
add product
↓
add party
↓
speak/type sale
↓
review draft
↓
HAAN
↓
invoice created
↓
stock updated
↓
khata/payment updated
↓
PDF generated
↓
UPI QR available
↓
share via WhatsApp
```

without needing the government systems to be online.

---

# 79. DEFINITION OF DONE — GSP / IRP

An authorized business/provider flow can:

```text
create tenant/business
↓
configure GSTIN
↓
taxpayer onboarding
↓
OTP flow
↓
provider authorization
↓
credentials configured securely
↓
IRP authentication
↓
Generate IRN
↓
persist official response
↓
persist signed QR
↓
Cancel/Get/Reconcile
↓
Generate EWB
↓
Get/Cancel/Update supported EWB operations
↓
PDF updated with official compliance values
```

with:

```text
idempotency
retry
UNKNOWN handling
reconciliation
audit
monitoring
```

---

# 80. FAILURE PRINCIPLE

Failures must degrade safely.

Example:

```text
Shop invoice
    ↓
COMMITTED
    ↓
IRP unavailable
    ↓
einvoice_status = FAILED/PENDING
    ↓
invoice remains intact
    ↓
retry/reconcile later
```

Never:

```text
IRP unavailable
→ delete invoice
```

Never:

```text
timeout
→ assume success
```

Never:

```text
timeout
→ blindly submit duplicate
```

---

# 81. FINAL ARCHITECTURE

```text
                              BOL PLATFORM
                                   │
              ┌────────────────────┼────────────────────┐
              │                    │                    │
              ▼                    ▼                    ▼
          SHOP APP            SAAS PLATFORM        PLATFORM ADMIN
              │                    │                    │
      ┌───────┼───────┐      ┌─────┼─────┐       ┌────┼─────┐
      ▼       ▼       ▼      ▼     ▼     ▼       ▼    ▼     ▼
   Billing  Stock   Khata  Tenant Users Plans   Audit Queue Health
      │       │       │
      └───────┼───────┘
              ▼
      CANONICAL TRANSACTION
              │
      ┌───────┼────────┐
      ▼       ▼        ▼
     GST   Inventory  Accounting
      │       │        │
      └───────┼────────┘
              ▼
       COMPLIANCE LAYER
              │
        ┌─────┴─────┐
        ▼           ▼
    E-INVOICE      EWB
        │           │
        ▼           ▼
     GSP / IRP    EWB API
        │           │
        └─────┬─────┘
              ▼
         GOVERNMENT
```

This is one BOL product.

There is no separate GSP repository in this project.

---

# 82. ABSOLUTE COMMANDMENT

> **Build the complete BOL platform in this repository.**
>
> **BOL is simultaneously the shop OS, SaaS platform, GSP/solution provider and live compliance integration layer.**
>
> **Never remove the shop-first UX.**
>
> **Never fake government success.**
>
> **Never put provider secrets in the frontend.**
>
> **Never let AI become financial truth.**
>
> **Never bypass HAAN.**
>
> **Never split GSP/IRP into a different repository.**
>
> **Implement the actual system, not just the documentation.**
