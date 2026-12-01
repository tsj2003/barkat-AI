# Barkat — product knowledge

Use this when writing posts, ads, images, sales lines, or prompts.
Say only what is in this file. If a line is under **Do not say**, do not soften it into a slogan.

Internal engineering name: **BOL**.
Customer-facing name: **Barkat** / **बरकत** / **BARKAT**.
The name is never translated.

Live product: https://app-barkat-prod-93ef.azurewebsites.net/
Share page (LinkedIn unfurl): https://app-barkat-prod-93ef.azurewebsites.net/in

---

## One sentence

Barkat is a phone app for Indian shops: speak or type a sale, check the draft, press हाँ, and the bill, GST, stock, and khata come from that one confirmed sale.

## Who it is for

The person at the counter. Kirana, electronics, garments, hardware, and other small shops. They may prefer Hindi. They should not need a computer course.

A chartered accountant can trust the numbers. The shopkeeper should understand the draft in a few seconds.

Barkat is not a city-bus ticket machine, a card-swipe business, or a government portal.

## How a bill is made

1. Speak or type. Example: “राम को 3 स्विच, उधार।”
2. Barkat shows a draft: party, items, quantity, rate, total.
3. The shopkeeper presses **हाँ / HAAN**.
4. Only then is the bill saved. Stock and khata move with that save.
5. The bill can be shared (WhatsApp or PDF). On Android Chrome, a 58 mm counter slip can be sent to a Bluetooth printer. Other phones use the PDF.

Nothing is posted in silence. If the human has not confirmed, it is still a draft.

## Languages

Hindi, English, and Hinglish are all first-class. The shopper of the app picks one. It is stored on the phone.

Voice line, never rewritten:

- Hindi: बोलिए। काम हो जाएगा।
- English: Speak. It'll get done.
- Hinglish: Boliye. Kaam ho jayega.

Footer: आपके कारोबार की बरकत।

## What the shop can do

These are real product surfaces, not a roadmap slide.

- Sign in with Google, or with email OTP. Email OTP does not charge an SMS. Phone OTP exists only when that channel is configured.
- Create a business and pick a trade (kirana, electronics, and others).
- Make a GST bill by voice or by typing. Cash, UPI, bank, and udhaar (credit) are payment modes.
- Keep stock. Low stock is visible. Barcode scan exists. Batches, godowns, and serials exist for shops that use them.
- Keep khata: who owes how much, from the ledger, not from a guess.
- Send a bill on WhatsApp. Download a PDF.
- Reports show **rupees**. The books store paise so the money does not drift. Never label a screen “paise” for the shopkeeper.
- Night close: today’s bill count, cash, UPI, and udhaar, then the owner types the counted cash once for that day.
- A 58 mm slip prints the same GST totals as the stamped bill. It does not calculate tax a second time.
- A UPI link on the slip can carry the shop’s UPI id, the bill amount, and the bill number. Showing that link does **not** mean Barkat received the money. Paid is recorded only after a verified payment webhook. With no payment secret configured, the screen says the customer can pay, and Barkat has not received it.
- If the network or a government system is down, the local bill can still be saved. Barkat does not invent an IRN, a signed government QR, or an e-way bill number.

## Sign-up, in plain words

“Start free” means: open the app and create the shop with Google or email, with no SMS charge.

It does not mean the product is free forever, open source, or India’s first free voice software. Plans exist in the product (`shop`, and higher plans that add e-invoice and e-way). Public posts should not lead with plan names.

## Brand

| | |
|---|---|
| Cream | `#F6F0DF` |
| Green | `#15966E` |
| Saffron | `#FF7E1F` |
| Ink | `#20201E` |

Look: a shop counter, a phone, large type, one action. Not a dashboard screenshot, not neon, not a laptop ERP.

Words the shop already uses: सामान, पार्टी, खाता, उधार, रसीद, स्टॉक, बिल, बिक्री, खरीद, वापस.

## Safe public lines

- दुकान का हिसाब, बोलकर।
- बोलिए। ड्राफ्ट देखिए। हाँ दबाइए। तब बिल बनता है।
- GST, स्टॉक, खाता — एक फ़ोन पर।
- हिंदी, English, Hinglish।
- शुरू करना मुफ़्त है। Google या email। SMS का चार्ज नहीं।
- नेट चला गया तो भी लोकल बिल बच सकता है। सरकारी IRN हम गढ़ते नहीं।

## Do not say

| Do not say | Why |
|---|---|
| India’s first voice billing app | Other products already bill by voice. |
| Free forever / completely free software | Sign-up is free of SMS. A forever-free promise is not the product. |
| The bill is saved as soon as you speak | हाँ is required. |
| Barkat received the UPI money because a QR was shown | Paid only after a verified webhook. |
| IRN generated / government QR ready, unless that call really returned | Never fake a government success. |
| Works with no internet for the microphone | The default ear is the phone browser. A fully offline ear needs a local model that may not be installed. The **bill** can still be typed and saved locally. |
| We are a GSP / we file your GST return | Compliance exists in the platform. The shop post is about the counter, not portal jargon. |
| Bus POS, card machines, Pine Labs, MDR income | Out of scope. |

## Picture prompt, short form

Indian shop counter, shopkeeper speaking into a phone. Screen shows बरकत, one spoken line, and a green हाँ button. Cream, ink, green, saffron. One Hindi line at the bottom: बोलिए। काम हो जाएगा। No “first”, no “free forever”, no fake QR, no government logo.

## Names to keep straight

- **Barkat** — what the shopkeeper and LinkedIn see.
- **BOL** — the repository and the health payload (`"app": "bol"`). Do not put BOL on a poster.
- **Junia** — an old demo shop name inside tests. Not the brand.
