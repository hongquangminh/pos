import { PosPayment } from "@point_of_sale/app/models/pos_payment";
import { patch } from "@web/core/utils/patch";

patch(PosPayment.prototype, {
    //@override
    isForceDoneAllowed() {
        // The webhook (or the provider query) is the only thing allowed to complete a QR line.
        if (this.payment_method_id.use_payment_terminal === "vn_qr") {
            return false;
        }
        return super.isForceDoneAllowed(...arguments);
    },
});
