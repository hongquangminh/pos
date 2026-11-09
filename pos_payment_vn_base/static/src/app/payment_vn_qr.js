import { AlertDialog, ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { _t } from "@web/core/l10n/translation";
import { PaymentInterface } from "@point_of_sale/app/utils/payment/payment_interface";
import { register_payment_method } from "@point_of_sale/app/services/pos_store";
import { VnQrDialog } from "./vn_qr_dialog";

const POLL_MS = 3000;
const GIVE_UP_MS = 20 * 60 * 1000;
const FAILED = ["cancelled", "expired", "mismatch"];
const MODEL = "vn.payment.intent";

export class PaymentVnQr extends PaymentInterface {
    setup() {
        super.setup(...arguments);
        this.active = new Map(); // line uuid -> { intentId, apply }
        this.known = new Set(); // intents this terminal created: only these get a "payment arrived" alert
        this.alerted = new Set(); // mismatch intents already shown to the cashier
        // The bus only says "something changed": the state itself is read through an RPC.
        // A POS can have several QR methods: only react to this one's intents.
        this.pos.data.connectWebSocket("VN_PAYMENT_UPDATE", ({ id, pm_id }) => {
            if (pm_id === this.payment_method_id.id) {
                this._refresh(id);
            }
        });
    }

    async sendPaymentRequest(uuid) {
        const order = this.pos.getOrder();
        const line = order.payment_ids.find((l) => l.uuid === uuid);
        if (line.amount < 0) {
            // Phase 1: refunds are a manual bank transfer, the cashier confirms it was sent.
            return new Promise((resolve) =>
                this.env.services.dialog.add(
                    ConfirmationDialog,
                    {
                        title: this.payment_method_id.name,
                        body: _t("Transfer %s back to the customer by hand, then confirm.", this.env.utils.formatCurrency(-line.amount)),
                        confirmLabel: _t("Transfer done"),
                        confirm: () => resolve(true),
                        cancel: () => resolve(false),
                    },
                    { onClose: () => resolve(false) }
                )
            );
        }
        let intent;
        try {
            intent = await this.pos.data.call(MODEL, "pos_create", [
                this.payment_method_id.id,
                this.pos.config.id,
                uuid,
                order.uuid,
                order.name,
                line.amount,
            ]);
        } catch (error) {
            this._alert(error);
            return false;
        }
        this.known.add(intent.id);
        if (intent.state === "paid") {
            // Reload after the customer already paid: do not show a QR again.
            return true;
        }
        return this._wait(uuid, intent, line);
    }

    async sendPaymentCancel(order, uuid) {
        const entry = this.active.get(uuid);
        if (!entry) {
            // The browser was reloaded: the intent id is lost, the line uuid is not.
            return this.pos.data.call(MODEL, "pos_cancel_line", [this.pos.config.id, uuid]);
        }
        const intent = await this.pos.data.call(MODEL, "pos_cancel", [entry.intentId]);
        entry.apply(intent);
        return intent.state !== "paid";
    }

    _wait(uuid, intent, line) {
        return new Promise((resolve) => {
            let timer;
            let closeDialog;
            let done = false;
            const startedAt = Date.now();
            const finish = (ok) => {
                if (done) {
                    return;
                }
                done = true;
                clearInterval(timer);
                this.active.delete(uuid);
                if (ok) {
                    this.known.delete(intent.id); // the late bus message must not alert
                }
                line.qrPaymentData = undefined; // customer display back to normal
                closeDialog?.();
                resolve(ok);
            };
            const apply = (state) => {
                if (state.state === "paid") {
                    finish(true);
                } else if (FAILED.includes(state.state)) {
                    if (state.state === "mismatch") {
                        this._alertMismatch(state);
                    }
                    finish(false);
                }
            };
            this.active.set(uuid, { intentId: intent.id, apply });
            timer = setInterval(async () => {
                if (Date.now() - startedAt > GIVE_UP_MS) {
                    return finish(false);
                }
                await this._refresh(intent.id);
            }, POLL_MS);
            const amount = this.env.utils.formatCurrency(line.amount);
            // Same QR on the customer display (it reads the selected payment line).
            line.qrPaymentData = { name: this.payment_method_id.name, amount, qrCode: intent.qr_image };
            closeDialog = this.env.services.dialog.add(
                VnQrDialog,
                {
                    title: this.payment_method_id.name,
                    qrImage: intent.qr_image,
                    amount,
                    message: _t("Waiting for the customer's payment"),
                    cancelLabel: _t("Cancel payment"),
                    checkLabel: _t("Check payment status"),
                    onCancel: async () => {
                        try {
                            apply(await this.pos.data.call(MODEL, "pos_cancel", [intent.id]));
                        } catch (error) {
                            this._alert(error);
                        }
                    },
                    // Customer says "I paid" and the webhook is late: ask the provider now.
                    onCheck: async () => {
                        try {
                            apply(await this.pos.data.call(MODEL, "pos_check", [intent.id]));
                        } catch (error) {
                            this._alert(error);
                        }
                    },
                },
                // Closing the dialog any other way (Esc) must not leave a live QR behind, and the
                // payment line must not wait forever if the cancel call fails.
                {
                    onClose: () =>
                        !done &&
                        this.pos.data.call(MODEL, "pos_cancel", [intent.id]).then(
                            (state) => {
                                apply(state);
                                finish(false);
                            },
                            () => finish(false)
                        ),
                }
            );
        });
    }

    async _refresh(intentId) {
        const entry = [...this.active.values()].find((e) => e.intentId === intentId);
        let state;
        try {
            state = await this.pos.data.call(MODEL, "pos_get_state", [intentId]);
        } catch {
            return; // Offline blip: the next poll or bus message retries.
        }
        if (entry) {
            return entry.apply(state);
        }
        // No line is waiting for it: money arrived after cancel/expiry, after a reload, or twice.
        if (state.state === "mismatch") {
            this._alertMismatch(state);
        } else if (state.state === "paid" && this.known.has(intentId)) {
            this.known.delete(intentId);
            this._alert(
                _t("Order %(order)s: the customer's payment of %(amount)s arrived. Press the payment line again to complete it.", {
                    order: state.order_ref,
                    amount: this.env.utils.formatCurrency(state.amount),
                })
            );
        }
    }

    _alertMismatch(state) {
        if (this.alerted.has(state.id)) {
            return;
        }
        this.alerted.add(state.id);
        this._alert(
            _t("Order %(order)s: money was received (%(amount)s expected) but it does not match this payment. Check the QR payments report and refund manually if needed.", {
                order: state.order_ref,
                amount: this.env.utils.formatCurrency(state.amount),
            })
        );
    }

    _alert(error) {
        this.env.services.dialog.add(AlertDialog, {
            title: _t("Vietnam QR payment"),
            body: typeof error === "string" ? error : error?.data?.message || _t("An error occurred."),
        });
    }
}

register_payment_method("vn_qr", PaymentVnQr);
