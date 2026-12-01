UI_MASTER_SPEC_FOR_CURSOR.md


UI MASTER SPECIFICATION FOR CURSOR
Indian Voice-First Business App — Production UI / UX Implementation
PRIMARY VISUAL REFERENCE:
Attach the supplied generated reference image to Cursor alongside this document.

REFERENCE IMAGE FILE:
saaarthi_ui_reference.png

IMPORTANT:
The reference image is the visual target. Do not redesign it from scratch.

0. NON-NEGOTIABLE DECISIONS
Frontend:

Greenfield React

TypeScript

Vite

Production-quality component architecture

Backend:

Existing FastAPI APIs/domain/compliance engine

Reuse working business logic

Do not rewrite financial/compliance logic merely to suit the UI

Product architecture:

User → Business → Branch → Members/Roles → Customers/Products/Transactions

Release:

Full critical path

Time is NOT the constraint

Prefer correct architecture and visual fidelity over fast implementation

The UI is NOT a redesign of counter.html.
The UI is a new product shell.

1. PRIMARY GOAL
Build a premium Indian business application whose core interaction is:

SPEAK → UNDERSTAND → CONFIRM → ACT

The product should feel:

Indian

modern

warm

premium

trustworthy

extremely simple

business-first

voice-first

It must NOT feel:

cheap

childish

cluttered

generic SaaS

government software

overly patriotic

overly orange/green

accounting-software-heavy

Use Indian identity through language, interaction design, culturally familiar business contexts, and restrained visual cues.

Do not use:

छोटे कारोबारी

गरीब कारोबारी

अनपढ़

पिछड़े इलाके

बेचारा दुकानदार

Use respectful terms:

भारतीय कारोबार

कारोबार

उद्यमी

बढ़ता कारोबार

स्थानीय कारोबार

भारत के कारोबारों के लिए

2. VISUAL SOURCE OF TRUTH
The generated reference image is the PRIMARY visual reference.

When implementing a screen, match the reference for:

overall composition

element positioning

proportions

whitespace

card dimensions

typography hierarchy

button sizes

spacing rhythm

colors

border radii

shadows

information density

mobile proportions

desktop proportions

Do not interpret the image as a vague mood board.

The target is:

REFERENCE IMAGE
≈
IMPLEMENTED UI

Do not "modernize" the design into another aesthetic.

3. DESIGN TOKENS
Create a single centralized token system.

Colors
Background:

Warm ivory / cream

Primary direction: #F6F0DF

Surface:

White / warm white

Approx: #FFFDF8

Primary text:

Deep charcoal

Approx: #171816

Muted text:

Approx: #77776F

Primary action:

Indian green

Approx: #138B63

Primary action dark:

Approx: #0D6F50

Voice / attention:

Saffron-orange

Approx: #FF8A2A

Soft orange surface:

Approx: #FFF0E4

Border:

Warm light gray

Approx: #E7E0D1

Soft surface:

Approx: #F1EADB

Link/info:

Approx: #2F79C7

Danger:

Approx: #E74C3C

Do NOT use every color everywhere.
Green is for primary business actions.
Orange is for the voice interaction and selected/high-attention actions.

Typography
Use:

Noto Sans Devanagari

Inter

Hindi:

Noto Sans Devanagari

English / Latin:

Inter

Financial values:

tabular numerals

Avoid decorative serif typography in functional UI.

Radius
Use a restrained rounded system:

small controls: 7–8px

cards: 10–14px

prominent surfaces: 14–18px

Shadows
Very soft.
No floating "glassmorphism" look.
No huge drop shadows.

Touch targets
Minimum:
44 × 44px

4. GRID / SPACING
Create a consistent 4px / 8px-based spacing system.

Recommended:
4
8
12
16
20
24
32
40
48
64
80

Do not manually invent spacing for every screen.

Desktop:

use a centered max-width content area

comfortable horizontal gutters

proper two-column composition where shown

Mobile:

16–20px horizontal page padding

large breathing room

bottom navigation fixed within safe-area constraints

5. APPLICATION ROUTES
Create proper routes:

/ → Landing/Login
/auth/otp → OTP
/business/new → Business setup
/business/type → Business type
/onboarding/voice → Voice AHA
/home → Dashboard
/voice → Voice interaction
/invoice/new → Create invoice
/invoice/ → Invoice preview
/customers → Customers
/customers/ → Customer ledger
/stock → Stock
/more → More/settings

Use a real router.

Do not use one giant component with hidden states for the entire application.

6. SCREEN 01 — LANDING / LOGIN DESKTOP
REFERENCE COMPOSITION:

Two-column hero.

LEFT:

brand

major Hindi headline

English support line

business positioning line

four small trust/value indicators

large Indian business image area

RIGHT:

clean login card

"चलो, शुरू करें"

supporting copy

mobile input

green primary button

divider

Google button

first-time user CTA

Made-in-India footer

Headline:

आपका कारोबार।
आपकी आवाज़।

Supporting:

Your business, simply spoken.

Positioning:

बिल बनाएं · हिसाब रखें · कारोबार बढ़ाएं

Trust indicators:

GST Ready

WhatsApp पर भेजें

बहुभाषी समर्थन

सुरक्षित और भरोसेमंद

IMAGE AREA:
Leave a real image placeholder.
Do NOT invent final artwork.
Preserve exact approximate size and position.

LOGIN CARD:

white/warm-white surface

rounded corners

subtle border

no excessive shadow

comfortable interior padding

Primary:
आगे बढ़ें →

Secondary:
Google से जारी रखें

First-time:
पहली बार इस्तेमाल कर रहे हैं?
अपना कारोबार जोड़ें →

Footer:
भारत में बनाया गया
भारत के कारोबारों के लिए

7. SCREEN 02 — LOGIN MOBILE
Portrait mobile screen.

Order:

brand
↓
headline
↓
English subtitle
↓
mobile number
↓
primary CTA
↓
"या"
↓
Google CTA
↓
Made-in-India trust footer

Maintain generous whitespace.

Do not compress everything into a tiny vertical stack.

8. SCREEN 03 — OTP
Top:
back affordance

Heading:
OTP दर्ज करें

Support:
{masked/actual phone}
पर भेजा गया है

Six individual OTP boxes.

Below:
resend countdown

Example:
00:25 में फिर से भेजें

Lower trust card:
सुरक्षित लॉगिन
आपका डेटा हमारे लिए महत्वपूर्ण है।

States:

idle

typing

verifying

invalid

expired

resend

success

No fake verification.

9. SCREEN 04 — BUSINESS SETUP
Top:
progress indicator

Heading:
नमस्ते! 👋

Supporting:
आपके कारोबार का नाम क्या है?

Single prominent text field.

Primary CTA:
आगे बढ़ें →

Simple.
Minimal.
Large readable typography.

10. SCREEN 05 — BUSINESS TYPE
Heading:

आपका कारोबार
किस तरह का है?

Supporting line:
एक चुनें — आप बाद में बदल सकते हैं

Search field near top.

Use 2-column mobile card grid.

Categories:

किराना
इलेक्ट्रॉनिक्स
हार्डवेयर
कपड़े
मेडिकल
रेस्टोरेंट
मोबाइल
ऑटो / रिपेयर
फर्नीचर
स्टेशनरी
निर्माण / ट्रेड
सर्विस
अन्य

Selected card:
soft green surface + stronger outline / selected indicator

All categories come from configuration or API.

Never hardcode category business logic in the component.

Bottom CTA:
आगे बढ़ें →

11. SCREEN 06 — VOICE AHA
This is one of the MOST IMPORTANT screens.

Heading:

बस बोलिए

Supporting:

हिंदी, Hinglish या English में बोल सकते हैं

Large centered microphone interaction.

Visual hierarchy:

large orange core

soft surrounding ring

lots of empty space

no clutter

Example utterance:

"राम इलेक्ट्रॉनिक्स को दो LED बल्ब 250 के लगाओ"

Primary voice state:
🎙 बोलिए

Listening state:
मैं सुन रहा हूँ...

Processing:
समझ रहा हूँ...

The microphone is the hero.

Do not make the voice button look like an ordinary form button.

12. SCREEN 07 — VOICE CONFIRMATION
Heading:

मैंने समझा:

Supporting:
बिल बनाने से पहले जाँच लें

Large white confirmation card.

Rows:

ग्राहक
राम इलेक्ट्रॉनिक्स

सामान
LED Bulb

मात्रा
2

दर
₹250

कुल
₹500

Primary:
बिल बना दो

Secondary:
बदलना है

Tertiary:
रद्द करें

NEVER automatically create the invoice after speech.

User confirmation is mandatory.

13. VOICE FSM
Implement a real state machine.

States:

IDLE
LISTENING
TRANSCRIBING
UNDERSTANDING
CONFIRMATION
EDITING
SUBMITTING
SUCCESS
ERROR
CANCELLED

State transitions must be explicit.

For every state define:

visual

text

CTA

loading behavior

error behavior

Example:

IDLE
→ user taps voice
→ LISTENING

LISTENING
→ audio received
→ TRANSCRIBING

TRANSCRIBING
→ transcript
→ UNDERSTANDING

UNDERSTANDING
→ DraftOut
→ CONFIRMATION

CONFIRMATION
→ "बिल बना दो"
→ SUBMITTING

SUBMITTING
→ server success
→ SUCCESS

No fake SUCCESS state.

14. SCREEN 08 — HOME DASHBOARD
Header:

नमस्ते, {businessName} 👋

Optional branch selector if relevant.

Primary hero action:

🎙 बोलकर बिल बनाएं

This must visually dominate the dashboard.

Today card:

आज का कारोबार
₹24,580
12 बिल

BUT:
these values are examples for the visual reference only.

Production UI MUST fetch real API data.

Quick actions:

नया बिल
पैसा आया
स्टॉक देखें
ग्राहक
आज का हिसाब
रिपोर्ट

Bottom navigation mobile:

होम
बिल
स्टॉक
ग्राहक
और

Desktop:
sidebar.

15. SCREEN 09 — CREATE INVOICE
Header:
नया बिल

Customer section:
ग्राहक
राम इलेक्ट्रॉनिक्स

Items:
LED Bulb × 2

Rate:
₹250

Subtotal:
₹500

GST:
₹90

Total:
₹590

Payment methods:
नकद
UPI
उधार
अन्य

Primary:
बिल तैयार करें

Use clean financial hierarchy.

Every financial value must come from backend/deterministic business logic.

16. SCREEN 10 — INVOICE PREVIEW
Heading:

बिल तैयार है!

Main invoice paper/card:

business name/logo

invoice number

customer

item table

quantity

rate

amount

GST

total

thank-you message

Primary:
WhatsApp पर भेजें

Secondary actions:
PDF डाउनलोड
प्रिंट करें
शेयर करें

Important:
Do not claim WhatsApp delivery unless provider confirms delivery.

17. SCREEN 11 — CUSTOMER LEDGER
Heading:

ग्राहक का हिसाब

Customer identity card.

Example:

राम इलेक्ट्रॉनिक्स

Tabs:

सारांश
लेन-देन
बाकी
नोट्स

Summary:

कुल बिल
₹12,450

कुल भुगतान
₹8,000

बाकी
₹4,450

Primary:
₹ पैसा आया

Recent transactions below.

Use human language.
Avoid accounting jargon.

18. IMAGE PLACEHOLDER RULE
The generated reference contains visual areas where the final artwork will be supplied later.

For all such areas:

Create an actual reusable component:

<ImagePlaceholder name="landing-hero" aspectRatio="..." className="..." />

The placeholder should preserve:

dimensions

aspect ratio

radius

crop behavior

location in layout

Do not fill it with random stock imagery.

Later the image can be swapped without changing layout code.

Possible placeholders:

landing.hero

landing.businessIllustration

onboarding.illustration

future product/category imagery

19. BRAND CONFIGURATION
Final brand name is not permanently locked.

DO NOT hardcode BOL.

Create:

brand.name
brand.nameHindi
brand.shortName
brand.taglineHindi
brand.taglineEnglish
brand.missionHindi
brand.madeInIndiaText
brand.footerText
brand.logo
brand.favicon

All visible brand references use config.

This allows the product name to be changed globally.

20. I18N
All UI copy comes from i18n.

Launch:

English

Hindi

Hinglish

Do not inline strings inside React components.

Examples:

auth.continue
auth.googleContinue
auth.otpTitle
onboarding.businessName
onboarding.businessType
voice.idle
voice.listening
voice.processing
voice.confirm
billing.new
billing.create
invoice.ready
ledger.title
dashboard.todayBusiness
dashboard.speakToBill

Hinglish must feel native and manually authored.

21. CORE REUSABLE COMPONENTS
Build reusable components:

Button
ButtonGroup
Input
TextField
SearchField
Card
MetricCard
QuickAction
Chip
Badge
Modal
Drawer
Toast
EmptyState
LoadingState
ErrorState
ProgressIndicator
VoiceButton
VoiceStatus
VoiceTranscript
VoiceConfirmation
ConfirmationCard
CustomerSelector
ProductSelector
InvoiceItemRow
InvoiceSummary
InvoicePreview
LedgerSummary
TransactionList
BottomNav
Sidebar
ImagePlaceholder

Do not duplicate visual code screen-by-screen.

22. DATA / FUNCTIONALITY RULE
The visual reference does NOT authorize mock production behavior.

No:

fake totals

fake invoices

fake ledger balances

fake stock

fake payment success

fake OTP success

fake Google sign-in

fake "saved" messages

UI mock values can exist ONLY as development fixtures and must never ship as production defaults.

23. API BOUNDARY
Use a typed API client.

Suggested namespaces:

authApi
businessApi
dashboardApi
voiceApi
invoiceApi
customerApi
ledgerApi
paymentApi
productApi
stockApi
settingsApi

React components call the client/service layer.

Do not expose raw fetch calls throughout UI components.

24. VOICE / AI SAFETY
Speech and AI are helpers.

They may:

transcribe

classify

normalize

extract candidate entities

They may NOT invent:

price

quantity

GST

tax

totals

stock

payment

invoice number

All financial truth:
explicit user input
+
database
+
deterministic business logic
+
GST engine

25. RESPONSIVE DESIGN
Desktop:

wider content

side navigation

larger invoice workspace

multi-column layout where appropriate

Tablet:

intermediate grid

preserve hierarchy

Mobile:

single-column

16–20px side padding

bottom navigation

large voice CTA

thumb-friendly controls

Do not simply scale desktop down.

26. ACCESSIBILITY
Target WCAG AA.

Requirements:

keyboard navigation

visible focus state

semantic HTML

form labels

aria labels where necessary

minimum 44px touch targets

sufficient contrast

no information conveyed by color alone

reduced-motion support

Voice functionality must have a non-voice fallback.

27. ANIMATION / MOTION
Motion should be subtle and purposeful.

Voice interaction:

soft pulsing ring while listening

restrained transition into processing

clear confirmation transition

celebratory but small first-invoice success motion

Do not over-animate.

Provide reduced-motion behavior.

28. LOADING / ERROR / EMPTY STATES
Every screen must define:

Loading
Success
Error
Empty
Offline / reconnecting where relevant

Examples:

No customers:
अभी कोई ग्राहक नहीं है

ग्राहक जोड़ें

No stock:
अभी स्टॉक में कुछ नहीं है

सामान जोड़ें

Network failure:
हम जुड़ नहीं पाए।
फिर से कोशिश करें

Do not claim local persistence unless actual IndexedDB/local storage succeeded.

29. OFFLINE UX
Implement real offline architecture:

IndexedDB
+
operation queue
+
retry
+
idempotency
+
sync state
+
conflict handling

Display honest status:

सिंक हो रहा है...
सिंक हो गया
ऑफ़लाइन
फिर से जुड़ रहे हैं...

Never pretend an invoice was synced if it wasn't.

30. SECURITY UX
Authentication:

OTP rate limits

invalid OTP state

expired OTP

device/session display

logout

PIN

account linking

Business:

business switching

authorization

correct error state for inaccessible business

Never expose another business's data.

31. DESIGN FILE / REFERENCE MAP
The repository should contain:

webapp/
src/
components/
config/
i18n/
layouts/
pages/
routes/
services/
hooks/
styles/
types/

Recommended:

webapp/src/config/brand.ts
webapp/src/styles/tokens.css
webapp/src/styles/global.css

webapp/src/components/voice/*
webapp/src/components/invoice/*
webapp/src/components/ledger/*
webapp/src/components/navigation/*

webapp/src/pages/auth/*
webapp/src/pages/onboarding/*
webapp/src/pages/home/*
webapp/src/pages/billing/*
webapp/src/pages/customers/*
webapp/src/pages/stock/*
webapp/src/pages/settings/*

32. SCREEN-BY-SCREEN ACCEPTANCE TEST
For EACH screen:

Compare to the reference image.

Check alignment.

Check spacing.

Check text size.

Check card width.

Check button size.

Check visual hierarchy.

Check mobile behavior.

Check desktop behavior.

Check loading/error/empty states.

Do not mark "done" merely because React renders.

33. VISUAL QA PROCEDURE
After implementation:

Run the app.

Capture screenshots of every major screen.

Compare side-by-side against the supplied reference image.

Fix visual mismatches.

Repeat.

Prioritize mismatches in this order:

layout

proportions

typography

spacing

colors

card treatment

buttons

icons

animation

Do NOT change backend behavior just to make screenshots look correct.

34. IMPLEMENTATION ORDER
Do not code randomly.

STEP 1
Audit repository + CLAUDE.md

STEP 2
Establish API contracts

STEP 3
Create design tokens

STEP 4
Create brand config

STEP 5
Create i18n foundation

STEP 6
Create reusable primitives

STEP 7
Create route/layout architecture

STEP 8
Build Landing

STEP 9
Build Auth / OTP / Google

STEP 10
Build Business creation / selector

STEP 11
Build onboarding

STEP 12
Build Voice FSM

STEP 13
Build Home

STEP 14
Build Invoice flow

STEP 15
Build Invoice preview

STEP 16
Build Customers / Ledger

STEP 17
Build Stock / Payment surfaces

STEP 18
Build settings

STEP 19
Implement offline architecture

STEP 20
Add accessibility

STEP 21
Add automated tests

STEP 22
Visual QA

STEP 23
E2E critical-path test

STEP 24
Production cutover

35. CRITICAL E2E FLOW
The following must work for real:

New user
→ phone OTP
→ session
→ create business
→ choose business type
→ language
→ voice AHA
→ voice command
→ structured understanding
→ user confirmation
→ invoice
→ GST
→ customer ledger
→ stock update
→ payment state
→ PDF
→ WhatsApp share

Returning user:

login
→ session/PIN
→ business selector
→ home
→ voice billing
→ invoice

36. DESIGN LANGUAGE PRINCIPLE
The UI should consistently communicate:

"आपका कारोबार। आपकी आवाज़।"

Not:

"Here is an accounting system."

The user should feel:

"I can simply speak and my business understands me."

Voice should feel like the shortest path through the product.

37. DO NOT DO THESE THINGS
DO NOT:

rebuild the UI as generic Material UI

use default Tailwind styling without adapting the reference

use random stock photos

replace the design with glassmorphism

make everything green

make everything orange

fill every empty area

create overly dense dashboards

use tiny labels

use giant unnecessary illustrations

put icons everywhere

use fake financial data in production

make voice a small icon hidden in navigation

auto-create invoices from speech

hardcode BOL as the permanent brand

38. FINAL DELIVERABLE
The final result should be:

A visually polished, production-grade React application that matches the supplied reference closely while remaining fully functional and maintainable.

The generated image is the visual target.

This specification is the implementation contract.

The backend/domain logic is the functional source of truth.

Do not sacrifice any of the three:

VISUAL FIDELITY
FUNCTIONAL CORRECTNESS
ARCHITECTURAL QUALITY

All three are required.