import { Component, t, useProps } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";

export class VnQrDialog extends Component {
    static template = "pos_payment_vn_base.VnQrDialog";
    static components = { Dialog };
    props = useProps({
        title: t.string(),
        qrImage: t.or([t.string(), t.boolean()]).optional(),
        amount: t.string(),
        message: t.string(),
        cancelLabel: t.string(),
        checkLabel: t.string(),
        onCancel: t.function(),
        onCheck: t.function(),
        // `close` is injected by the dialog service.
        close: t.function().optional(),
    });
}
