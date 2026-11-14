/* global posmodel */
// Browser tours of pos_payment_vn_base (QR dialog, customer display data, cancel and retry). They live in the
// PayOS adapter because the base ships no provider and no tests; the provider is mocked on the server side
// (see tests/test_base_tour.py), so these run offline.

import * as Chrome from "@point_of_sale/../tests/pos/tours/utils/chrome_util";
import * as Dialog from "@point_of_sale/../tests/generic_helpers/dialog_util";
import * as ProductScreen from "@point_of_sale/../tests/pos/tours/utils/product_screen_util";
import * as PaymentScreen from "@point_of_sale/../tests/pos/tours/utils/payment_screen_util";
import * as ReceiptScreen from "@point_of_sale/../tests/pos/tours/utils/receipt_screen_util";
import { registry } from "@web/core/registry";

const METHOD = "QR Pay";
const QR_DIALOG = ".o_vn_qr_dialog";

const startOrder = () => [
    Chrome.startPoS(),
    Dialog.confirm("Open Register"),
    ProductScreen.clickDisplayedProduct("QR Coffee", true),
    ProductScreen.clickPayButton(),
];

const qrIsShown = () => [
    { content: "the QR code is shown", trigger: `${QR_DIALOG} img[alt='QR Code']` },
    { content: "the amount is shown", trigger: `${QR_DIALOG} strong:contains("2,000")` },
];

const qrIsGone = () => ({
    content: "the QR dialog is closed",
    trigger: `body:not(:has(${QR_DIALOG}))`,
});

/**
 * What the customer display reads: the selected payment line carries the same QR as the cashier's dialog.
 * (Core already tests that the display draws it; this checks that our code feeds it and takes it back.)
 */
const customerDisplayShowsQr = (shown) => ({
    content: shown ? "the customer display gets the QR" : "the customer display is back to normal",
    trigger: shown ? QR_DIALOG : "body", // a tour only sees the open dialog while there is one
    run() {
        const lines = posmodel.models["pos.payment"].getAll().filter((line) => line.qrPaymentData);
        if (!shown) {
            if (lines.length) {
                throw new Error(`The customer display still shows a QR: ${JSON.stringify(lines[0].qrPaymentData)}`);
            }
            return;
        }
        const data = lines[0]?.qrPaymentData;
        if (data?.name !== METHOD || !data.qrCode?.startsWith("data:image/svg+xml") || !data.amount.includes("2,000")) {
            throw new Error(`Unexpected customer display QR data: ${JSON.stringify(data)}`);
        }
    },
});

const clickDialog = (label) => ({
    content: `click "${label}"`,
    trigger: `${QR_DIALOG} .modal-footer button:contains("${label}")`,
    run: "click",
});

const lineStatusIs = (text) => ({
    content: `the payment line says "${text}"`,
    trigger: `.paymentline.electronic_payment .electronic_status:contains("${text}")`,
});

const clickRetry = () => ({
    content: "click Retry on the payment line",
    trigger: ".paymentline.electronic_payment .send_payment_request:contains(Retry)",
    run: "click",
});

// A fully paid electronic payment validates the order by itself. A late alert or a stray dialog would show up
// a moment after the receipt screen, so wait a little before checking that none is open.
const finish = () => [
    ReceiptScreen.isShown(),
    {
        content: "give a late dialog time to show",
        trigger: "body",
        run: async () => await new Promise((resolve) => setTimeout(resolve, 2000)),
    },
    { content: "no dialog is open", trigger: "body:not(:has(.modal-dialog))" },
];

async function hmacHex(key, text) {
    const encoder = new TextEncoder();
    const cryptoKey = await crypto.subtle.importKey(
        "raw", encoder.encode(key), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
    const signature = await crypto.subtle.sign("HMAC", cryptoKey, encoder.encode(text));
    return [...new Uint8Array(signature)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

/** The PayOS webhook, signed like PayOS does it (keys sorted, `key=value` pairs, HMAC-SHA256). */
async function postPayosWebhook() {
    const account = document.cookie.match(/vn_account=(\d+)/)[1]; // set by the Python test
    const data = { orderCode: 1762000000000, amount: 2000, reference: "TXN-TOUR", code: "00", desc: "ok" };
    const text = Object.keys(data).sort().map((k) => `${k}=${data[k]}`).join("&");
    const response = await fetch(`/vn_pay/payos/${account}/webhook`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
            code: "00", desc: "success", success: true, data, signature: await hmacHex("checksum-key", text),
        }),
    });
    if (!response.ok) {
        throw new Error(`The webhook answered ${response.status}`);
    }
}

registry.category("web_tour.tours").add("vn_qr_paid_by_webhook", {
    steps: () =>
        [
            startOrder(),
            PaymentScreen.clickPaymentMethod(METHOD),
            qrIsShown(),
            customerDisplayShowsQr(true),
            {
                content: "the provider calls the webhook: the open dialog notices it",
                trigger: QR_DIALOG,
                run: postPayosWebhook,
            },
            { ...qrIsGone(), timeout: 20000 }, // bus message, or the 3 s poll
            customerDisplayShowsQr(false),
            finish(),
        ].flat(Infinity),
});

registry.category("web_tour.tours").add("vn_qr_check_status", {
    steps: () =>
        [
            startOrder(),
            PaymentScreen.clickPaymentMethod(METHOD),
            qrIsShown(),
            clickDialog("Check payment status"),
            qrIsGone(),
            customerDisplayShowsQr(false),
            finish(),
        ].flat(Infinity),
});

registry.category("web_tour.tours").add("vn_qr_cancel_and_retry", {
    steps: () =>
        [
            startOrder(),
            PaymentScreen.clickPaymentMethod(METHOD),
            qrIsShown(),
            clickDialog("Cancel payment"),
            qrIsGone(),
            customerDisplayShowsQr(false),
            lineStatusIs("Transaction cancelled"),
            clickRetry(),
            qrIsShown(),
            customerDisplayShowsQr(true),
            // Closing the dialog another way must not leave a live QR behind either.
            Dialog.cancel(),
            qrIsGone(),
            lineStatusIs("Transaction cancelled"),
            clickRetry(),
            qrIsShown(),
            clickDialog("Check payment status"),
            qrIsGone(),
            finish(),
        ].flat(Infinity),
});

registry.category("web_tour.tours").add("vn_qr_cancel_after_customer_paid", {
    steps: () =>
        [
            startOrder(),
            PaymentScreen.clickPaymentMethod(METHOD),
            qrIsShown(),
            // The provider refuses the cancel and says "paid": the cashier must keep the payment.
            clickDialog("Cancel payment"),
            qrIsGone(),
            finish(),
        ].flat(Infinity),
});

registry.category("web_tour.tours").add("vn_qr_amount_mismatch", {
    steps: () =>
        [
            startOrder(),
            PaymentScreen.clickPaymentMethod(METHOD),
            qrIsShown(),
            clickDialog("Check payment status"),
            qrIsGone(),
            Dialog.bodyIs("does not match this payment"),
            Dialog.confirm(),
            lineStatusIs("Transaction cancelled"),
        ].flat(Infinity),
});
