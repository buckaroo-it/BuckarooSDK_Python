# Changelog

All notable changes to this project will be documented in this file.

---

## [Released]

## [1.2.2]
- BTI-2401 Send a POST request only once after a timeout or server error. A timeout now raises `BuckarooTimeoutError`, a subclass of `BuckarooApiError`
- BTI-2402 Read the payment outcome from the response, so `is_successful()` is correct
- BTI-2468 Improve JSON reply validation handling
- BTI-2469 Validate form replies over the values as received. `HttpPost` no longer URL-decodes the values: pass them decoded exactly once, as web frameworks deliver them
- BTI-2470 Accept the pay link in Pay Per Email push messages and returns
- BTI-2537 Improve exception logging
- BTI-2535 Improve log masking setting. `BUCKAROO_LOG_MASK_SENSITIVE` turns masking off only with `false`, `0`, `no` or `off`
- BTI-2534 Improve retry fallback
- BTI-2533 Improve handling of incomplete gateway answers. They now raise `BuckarooTimeoutError`, with every HTTP strategy
- BTI-2525 Describe how to handle a push message that is sent again
- BTI-2524 Improve JSON reply validation. The nonce must have the format Buckaroo uses: 32 hexadecimal characters
- BTI-2526 Improve website key handling in form replies. Pass `store_key` to `HttpPost`: leaving it out now gives a warning, and it will be required in the next major version
- BTI-2523 Describe how to validate a form reply and confirm the status of the payment
- BTI-2527 Improve the logging observer
- BTI-2528 Improve culture parameter handling
- BTI-2529 Improve the payment outcome for partial payments: `is_successful()` is true only when the full amount is paid, and the new `is_partially_paid()` recognises a partial payment
- BTI-2522 Improve Marketplaces parameter handling
- BTI-2536 Improve parameter masking in the logging observer

## [1.2.1]
- BTI-2389 Improvements

## [1.2.0]
- BTI-1701 Security update
- BTI-1351 Remove GoSettle as payment method (deprecated)

## [1.1.0]
- BTI-16 Add solution: Split Payments
- BTI-17 Add solution: PayPerEmail
- BTI-20 Add verification method: iDIN
- BTI-21 Add solution: Instant Refunds
- BTI-22 Add solution: Credit Management
- BTI-23 Add solution: Emandate

## [0.2.0]
- BTI-977 Add Point of Sale (POS) payment method
- BTI-22 Add Credit Management solution
- BTI-16 Add Split Payments (Marketplaces) solution
- BTI-23 Add eMandate solution (B2C + B2B)
- BTI-21 Implement instant refunds for iDEAL and Payconiq
- BTI-20 Add iDIN verification method (identify, verify, login)
- BTI-17 Add PayPerEmail example and feature test
- BTI-584 Update Klarna MOR to DataRequestKey flow
- BTI-1077 Add In3 authorize/capture flow
- BTI-721 Add Banking service (PaymentOrder payout)
- BTI-978 Add In3 route param for ABN-AMRO Achteraf Betalen

## [0.1.1]
- BTI-1091 Send the culture code as the `Culture` request header
- Add PayPerEmail builder for PaymentInvitation
- Add pay_remainder action to the base builder
- Add giftcard redirect mode and Intersolve refund params

## [0.1.0]
- BA-510 Initial setup
- BTI-9 Core SDK setup
- BTI-10 Buckaroo API integration
- BTI-11 Specific payment model
- BTI-13 Documentation
- BTI-14 Webhook / PUSH handler
- BTI-15 Unit testing
- BTI-841 Add a test suite
- BA-992 Add payment method: Alipay
- BA-993 Add payment method: Apple Pay
- BA-994 Add payment method: Bancontact
- BA-995 Add payment method: Belfius
- BA-996 Add payment method: Billink
- BA-999 Add payment method: Bizum
- BA-1000 Add payment method: Blik
- BA-1001 Add payment method: Buckaroo Voucher
- BA-1002 Add payment method: Click to Pay
- BA-1003 Add payment method: Creditcards
- BA-1004 Add payment method: EPS
- BA-1005 Add payment method: Giftcards
- BA-1007 Add payment method: Google Pay
- BA-1008 Add payment method: External Payment
- BA-1009 Add payment method: iDEAL | Wero
- BA-1010 Add payment method: iDEAL | Wero QR
- BA-1011 Add payment method: In3
- BA-1012 Add payment method: KBC
- BA-1013 Add payment method: Klarna KP
- BA-1014 Add payment method: Klarna
- BA-1015 Add payment method: MB Way
- BA-1016 Add payment method: Multibanco
- BA-1017 Add payment method: Pay by Bank
- BA-1018 Add payment method: Payconiq
- BA-1019 Add payment method: PayPal
- BA-1020 Add payment method: Przelewy24
- BA-1021 Add payment method: Riverty
- BA-1022 Add payment method: Sepa Direct Debit
- BA-1023 Add payment method: Swish
- BA-1024 Add payment method: Transfer
- BA-1025 Add payment method: Trustly
- BA-1026 Add payment method: Twint
- BA-1027 Add payment method: Wero
- BA-1028 Add payment method: WeChat Pay
- BA-1029 Add payment method: Vouchers
