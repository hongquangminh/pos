import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { _t } from "@web/core/l10n/translation";
import { PaymentInterface } from "@point_of_sale/app/utils/payment/payment_interface";
import { register_payment_method } from "@point_of_sale/app/services/pos_store";
import { VnQrDialog } from "./vn_qr_dialog";

const POLL_MS = 3000;
const GIVE_UP_MS = 20 * 60 * 1000;
const FAILED = ["cancelled", "expired", "mismatch"];

export class PaymentVnQr extends PaymentInterface {
    setup() {
        super.setup(...arguments);
        this.active = new Map(); // line uuid -> { intentId, apply }
        // The bus only says "something changed": the state itself is read through an RPC.
        this.pos.data.connectWebSocket("VN_PAYMENT_UPDATE", ({ id }) => this._refresh(id));
    }

    async sendPaymentRequest(uuid) {
        const order = this.pos.getOrder();
        const line = order.payment_ids.find((l) => l.uuid === uuid);
        let intent;
        try {
            intent = await this.pos.data.call("vn.payment.intent", "pos_create", [
                this.payment_method_id.id,
                this.pos.config.id,
                uuid,
                order.name,
                line.amount,
            ]);
        } catch (error) {
            this._alert(error);
            return false;
        }
        return this._wait(uuid, intent, line);
    }

    async sendPaymentCancel(order, uuid) {
        const entry = this.active.get(uuid);
        if (!entry) {
            return true;
        }
        const intent = await this.pos.data.call("vn.payment.intent", "pos_cancel", [entry.intentId]);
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
                closeDialog?.();
                resolve(ok);
            };
            const apply = (state) => {
                if (state.state === "paid") {
                    finish(true);
                } else if (FAILED.includes(state.state)) {
                    if (state.state === "mismatch") {
                        this._alert(
                            _t("The amount received does not match this payment. Check the QR payments report before retrying.")
                        );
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
            closeDialog = this.env.services.dialog.add(
                VnQrDialog,
                {
                    title: this.payment_method_id.name,
                    qrImage: intent.qr_image,
                    amount: this.env.utils.formatCurrency(line.amount),
                    message: _t("Waiting for the customer's payment"),
                    cancelLabel: _t("Cancel payment"),
                    onCancel: async () => {
                        try {
                            apply(await this.pos.data.call("vn.payment.intent", "pos_cancel", [intent.id]));
                        } catch (error) {
                            this._alert(error);
                        }
                    },
                },
                // Closing the dialog any other way (Esc) must not leave a live QR behind.
                { onClose: () => !done && this.pos.data.call("vn.payment.intent", "pos_cancel", [intent.id]).then(apply, () => {}) }
            );
        });
    }

    async _refresh(intentId) {
        const entry = [...this.active.values()].find((e) => e.intentId === intentId);
        if (!entry) {
            return;
        }
        try {
            entry.apply(await this.pos.data.call("vn.payment.intent", "pos_get_state", [intentId]));
        } catch {
            // Offline blip: the next poll or bus message retries.
        }
    }

    _alert(error) {
        this.env.services.dialog.add(AlertDialog, {
            title: _t("Vietnam QR payment"),
            body: typeof error === "string" ? error : error?.data?.message || _t("An error occurred."),
        });
    }
}

register_payment_method("vn_qr", PaymentVnQr);
