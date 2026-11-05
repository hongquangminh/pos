import { Component } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";

export class VnQrDialog extends Component {
    static template = "pos_payment_vn_base.VnQrDialog";
    static components = { Dialog };
    // `close` is injected by the dialog service.
    static props = ["*"];
}
