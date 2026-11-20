# CI/CD

## Luồng

```
feature branch ──PR──▶ 19.0
                         │
   CI (mỗi PR/push)      ├─ lint: pre-commit (ruff, check-xml/yaml, detect-private-key) + chặn code Enterprise + bản sao utils.py không lệch nhau + mỗi module khai báo `depends` đủ cho module khác của repo mà nó dùng + version manifest, README, CHANGELOG khớp nhau
                         └─ test: Postgres 16 + image odoo:<nhánh> Community (19.0 hoặc 20.0, theo nhánh đích của PR), cài toàn bộ addon, chạy test
                         │
   CD staging (tự động)  └─ CI xanh sau push vào 19.0 ▶ workflow Deploy chạy với environment staging
   CD production (tay)   └─ Actions ▶ Deploy: chọn environment (staging | production) + ref
                               ├─ kiểm tra commit đã xanh lint + test
                               └─ SSH vào VPS ▶ deploy/deploy.sh: checkout đúng SHA ▶ UPDATE_CMD ▶ rollback code nếu lỗi
```

## Quyết định

- **Community only**: test chạy trên `odoo:19.0` hoặc `odoo:20.0` theo nhánh. Nhánh `20.0` chỉ chạy CI, không tự deploy (Deploy chỉ nghe push vào `19.0`). Addon không được phụ thuộc module Enterprise (CI chặn license Enterprise trong mọi file). Test cần Enterprise phải chạy local.
- **Test**: `-i <mọi addon> --test-enable --test-tags /addon1,/addon2`. Odoo thoát mã 0 kể cả khi test fail, nên CI fail theo dòng log `ERROR|CRITICAL`.
- **Staging tự deploy** (`workflow_run` của CI, chỉ khi CI xanh trên push vào `19.0`; PR không bao giờ deploy). Trigger này chỉ có hiệu lực khi file workflow đã nằm trên `19.0`.
- **Production thủ công** (`workflow_dispatch`): tích hợp thanh toán không nên tự deploy khi merge. Production dùng GitHub Environment có required reviewer.
- **Action ghim theo SHA**: mọi `uses:` trong `ci.yml` và `deploy.yml` là commit SHA kèm tag trong comment (workflow deploy cầm khoá SSH của VPS, một tag bị đẩy sang commit khác sẽ chạy code lạ). Nâng bản: lấy SHA mới bằng `git ls-remote https://github.com/<owner>/<action> refs/tags/<tag>` rồi sửa cả SHA lẫn comment. PR-Agent đã ghim theo digest.
- **Secrets**: không bao giờ nằm trong repo. Key của provider nhập trong Odoo (`vn.payment.account` cho POS, `payment.provider` cho website; nhóm system) trên từng môi trường. Repo chỉ giữ secret SSH trong GitHub Environment.
- **Không dùng Docker registry/build image**: VPS đã chạy Odoo, deploy chỉ là đổi commit của thư mục addons rồi `-u` + restart.

## Cấu hình một lần

1. Settings ▶ Branches: bảo vệ `19.0` (require PR, require status checks `lint` và `test`, chặn force push).
2. Settings ▶ Code security: bật secret scanning + push protection.
3. Settings ▶ Environments: tạo `staging`, `production` (production: required reviewers).
4. Mỗi environment:
   - secrets: `SSH_PRIVATE_KEY` (user deploy riêng, chỉ quyền trên thư mục addons + lệnh restart), `SSH_KNOWN_HOSTS` (`ssh-keyscan -H <host>`)
   - vars: `SSH_HOST`, `SSH_USER`, `ADDONS_DIR` (git clone repo này trên VPS), `UPDATE_CMD`, `ODOO_PYTHON` (python của venv Odoo trên VPS; deploy chạy `pip install -r requirements.txt` bằng nó trước `UPDATE_CMD`)
5. VPS chạy Odoo bằng systemd. `UPDATE_CMD` của mỗi environment có dạng (giá trị thật nằm trong vars của GitHub Environment, không ghi vào repo):
   ```
   ODOO_PYTHON=<python của venv> ODOO_BIN=<odoo-bin> ODOO_CONF=<file cấu hình> ODOO_DB=<tên DB> bash deploy/odoo-update.sh && sudo systemctl restart <service Odoo>
   ```
   `deploy/odoo-update.sh` (chạy trong thư mục clone, `deploy.sh` đã `cd` vào đó) lấy mọi thư mục có `__manifest__.py` làm danh sách module, hỏi DB module nào đã cài (`odoo-bin shell`), rồi chạy một lần Odoo với `-i` cho module chưa cài và `-u` cho module đã cài, `--stop-after-init --no-http` (không đụng cổng HTTP của service đang chạy). Thêm module mới không cần sửa `UPDATE_CMD`. Hai danh sách tách rời vì `-i` trên module đã cài sẽ nạp lại dữ liệu ở chế độ init. Module có `'installable': False` trong manifest bị bỏ khỏi cả hai danh sách; nếu DB vẫn còn module đó ở trạng thái `installed`/`to upgrade` (cờ được đặt sau khi đã cài), script gỡ cài đặt chúng trước (từ bản sao tạm có cờ True để nạp được code của module; dữ liệu của module bị xoá), vì nếu để lại thì view của module vẫn active và trỏ vào field không còn, làm hỏng form.
   User deploy cần `sudo systemctl restart <service Odoo>` không hỏi mật khẩu (nếu đã siết sudo, thêm một dòng `NOPASSWD` cho đúng lệnh đó vào `/etc/sudoers.d/`).
   Vars của mỗi environment: `SSH_HOST`, `SSH_USER`, `ADDONS_DIR`, `ODOO_PYTHON`, `UPDATE_CMD` như trên. Đổi `UPDATE_CMD` sang script chỉ sau khi PR chứa `deploy/odoo-update.sh` đã merge (deploy checkout SHA rồi mới chạy lệnh, thiếu file thì lỗi và rollback code). Thư mục `ADDONS_DIR` phải nằm trong `addons_path` của file cấu hình Odoo.

Module không cần thư viện Python ngoài requirements của Odoo (QR sinh bằng `qrcode`). Nếu sau này thêm `requirements.txt` ở gốc repo, đặt `ODOO_PYTHON` để deploy chạy `pip install -r`; thiếu `ODOO_PYTHON` hoặc thiếu file thì deploy bỏ qua bước pip.

### Lần đầu trên VPS (thư mục chưa tồn tại)

Làm một lần bằng tay trên mỗi VPS, bằng user chạy Odoo:

```
ssh-keygen -t ed25519 -f ~/.ssh/pos_deploy_key -N ""      # thêm public key vào repo: Settings > Deploy keys (read-only)
GIT_SSH_COMMAND="ssh -i ~/.ssh/pos_deploy_key -o IdentitiesOnly=yes" \
  git clone git@github.com:hongquangminh/pos.git <ADDONS_DIR>
git -C <ADDONS_DIR> config core.sshCommand "ssh -i ~/.ssh/pos_deploy_key -o IdentitiesOnly=yes"
```

Sau đó thêm thư mục vào `addons_path` và restart Odoo. Lần deploy đầu sẽ tự cài mọi module của repo (script phân biệt module chưa cài và đã cài), không cần cài tay.

## Chưa làm (có chủ đích)

- Coverage: image chính thức không có `coverage`; thêm khi cần ngưỡng.
- pylint-odoo / eslint cho OWL: thêm khi codebase lớn hơn; ruff đủ cho giai đoạn này.
- Tour POS chạy trong job `test` (image `odoo-ci` = `odoo:19.0` + Google Chrome (.deb) + `python3-websocket`; `chromium` của Ubuntu là snap giả nên không dùng, dựng ngay trong job). Odoo bỏ qua tour mà không báo lỗi khi thiếu Chrome nên job fail nếu log không có `tour succeeded`. Tour hiện có: `pos_payment_vn_base/static/tests/tours/vn_qr_tour.js` (luồng QR và hoàn tiền của `pos_payment_vn_base`). Mỗi adapter chạy bộ tour này với cổng của riêng nó qua `tests/test_<provider>_tour.py` (lớp nền `pos_payment_vn_base/tests/common.py`): HTTP của nhà cung cấp được mock, callback được ký bằng code của chính adapter, nên lỗi ở route, chữ ký hay parse phản hồi của một cổng làm tour của cổng đó fail. Adapter mới: thêm một file test nhỏ, khai báo `_account_values`, `_gateway`, `_webhook`.
- Backup DB trước `-u` trên production: nên làm trong `UPDATE_CMD` (`pg_dump`), tùy hạ tầng VPS.
- Script cài mọi module mới của repo, cả trên production; nếu muốn bỏ module nào thì thêm danh sách loại trừ vào script.
- Deploy dùng `-u` nên migration lỗi giữa chừng có thể để DB nửa vời; rollback của script chỉ hoàn code, không hoàn DB. Vì vậy cần backup ở trên.
