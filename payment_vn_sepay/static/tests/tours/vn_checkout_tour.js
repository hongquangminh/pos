// Browser tour of the website checkout, shared by the payment_vn_* providers (every provider ships this same file:
// `check_utils_sync.py` fails on drift). The Python side (`tests/website_checkout.py` and the provider's test file)
// mocks the gateway: the redirect of the payment form leads to a page of the shop whose URL fragment holds what the
// gateway does, i.e. the signed callbacks it sends to the shop and where it sends the customer back. This tour
// plays the customer and, on that page, the gateway. The payment method and the outcome to expect come as cookies.

import { registry } from "@web/core/registry";

const cookie = (name) =>
    decodeURIComponent(
        document.cookie
            .split("; ")
            .find((c) => c.startsWith(`${name}=`))
            ?.slice(name.length + 1) || ""
    );

registry.category("web_tour.tours").add(
    "vn_checkout",
    {
        steps: () => [
            {
                content: "add the product to the cart",
                trigger: "#add_to_cart, .js_product button[name='add_to_cart']",
                run: "click",
            },
            {
                content: "go to the cart",
                trigger: "a sup.my_cart_quantity:text(1)",
                run: "click",
                expectUnloadPage: true,
            },
            {
                content: "go to the checkout",
                trigger: 'a[href^="/shop/checkout"]',
                run: "click",
                expectUnloadPage: true,
            },
            {
                content: "confirm the address (Odoo 19 skips this page when the address is complete)",
                isActive: ['a[href^="/shop/payment"]'],
                trigger: 'a[href^="/shop/payment"]',
                run: "click",
                expectUnloadPage: true,
            },
            {
                content: "choose the payment method (no radio when it is the only one)",
                trigger: 'button[name="o_payment_submit_button"]',
                run() {
                    document
                        .querySelector(`input[name="o_payment_radio"][data-payment-method-code="${cookie("vn_method")}"]`)
                        ?.click();
                },
            },
            {
                content: "pay",
                trigger: 'button[name="o_payment_submit_button"]:not([disabled])',
                run: "click",
                expectUnloadPage: true,
            },
            {
                content: "on the gateway page: the gateway calls the shop back, then the customer goes back",
                trigger: "#wrapwrap",
                expectUnloadPage: true,
                async run() {
                    const spec = JSON.parse(decodeURIComponent(window.location.hash.slice(1)));
                    for (const call of spec.calls || []) {
                        const response = await fetch(call.path, {
                            method: call.method,
                            headers: call.headers,
                            body: call.body,
                        });
                        if (response.status >= 500) {
                            throw new Error(`The callback ${call.path} failed: ${response.status}`);
                        }
                    }
                    if (spec.click) {
                        document.querySelector(spec.click).click();
                    } else if (spec.back) {
                        // `back` is relative to /payment/: the customer cannot be sent out of the shop
                        window.location.href = `/payment/${spec.back}`;
                    } // else the page leaves by itself (the QR page of SePay and Casso polls the shop)
                },
            },
            {
                // Odoo 19 shows the refusal on the confirmation page, Odoo 20 as a notification on the payment page.
                content: "the customer sees the outcome",
                trigger: cookie("vn_outcome") === "paid" ? ".alert-success" : ".alert-danger, .o_notification_bar.bg-danger",
            },
        ],
    },
    { force: true } // each provider ships a copy of this tour: with several installed, the last one wins
);
