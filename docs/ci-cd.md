# CI/CD

## Luồng

```
feature branch ──PR──▶ 19.0 (PR #1 và các PR sau)
                         │
   CI (mỗi PR/push)      ├─ lint: pre-commit (ruff, check-xml/yaml, detect-private-key) + chặn code Enterprise
                         └─ test: Postgres 16 + image odoo:19.0 Community, cài toàn bộ addon, chạy test
                         │
   CD (thủ công)         └─ Actions ▶ Deploy: chọn environment (staging | production) + ref
                               ├─ kiểm tra commit đã xanh lint + test
                               └─ SSH vào VPS ▶ deploy/deploy.sh: checkout đúng SHA ▶ UPDATE_CMD ▶ rollback code nếu lỗi
```

## Quyết định

- **Community only**: test chạy trên `odoo:19.0`. Addon không được phụ thuộc module Enterprise (CI chặn license Enterprise trong mọi file). Test cần Enterprise phải chạy local.
- **Test**: `-i <mọi addon> --test-enable --test-tags /addon1,/addon2`. Odoo thoát mã 0 kể cả khi test fail, nên CI fail theo dòng log `ERROR|CRITICAL`.
- **CD thủ công** (`workflow_dispatch`): tích hợp thanh toán không nên tự deploy khi merge. Production dùng GitHub Environment có required reviewer.
- **Secrets**: không bao giờ nằm trong repo. Key PayOS nhập trong Odoo (`vn.payment.account`, nhóm system) trên từng môi trường. Repo chỉ giữ secret SSH trong GitHub Environment.
- **Không dùng Docker registry/build image**: VPS đã chạy Odoo, deploy chỉ là đổi commit của thư mục addons rồi `-u` + restart.

## Cấu hình một lần

1. Settings ▶ Branches: bảo vệ `19.0` (require PR, require status checks `lint` và `test`, chặn force push).
2. Settings ▶ Code security: bật secret scanning + push protection.
3. Settings ▶ Environments: tạo `staging`, `production` (production: required reviewers).
4. Mỗi environment:
   - secrets: `SSH_PRIVATE_KEY` (user deploy riêng, chỉ quyền trên thư mục addons + lệnh restart), `SSH_KNOWN_HOSTS` (`ssh-keyscan -H <host>`)
   - vars: `SSH_HOST`, `SSH_USER`, `ADDONS_DIR` (git clone repo này trên VPS), `UPDATE_CMD`
5. VPS chạy Odoo bằng systemd. `UPDATE_CMD` mẫu (thay `<db>`, đường dẫn, tên service cho đúng):
   `sudo -u odoo /opt/odoo/odoo-bin -c /etc/odoo.conf -d <db> -u pos_payment_vn_base,pos_payment_vn_payos --stop-after-init && sudo systemctl restart odoo`
   User deploy chỉ cần quyền sudo đúng hai lệnh này, ví dụ `/etc/sudoers.d/odoo-deploy`:
   ```
   deploy ALL=(odoo) NOPASSWD: /opt/odoo/odoo-bin
   deploy ALL=(root) NOPASSWD: /bin/systemctl restart odoo
   ```
   `ADDONS_DIR` (ví dụ `~/odoo-workspace/19.0/extra-addons/pos`, git clone của repo này) phải nằm trong `addons_path` của file cấu hình Odoo.

### Lần đầu trên VPS (thư mục chưa tồn tại)

Làm một lần bằng tay trên mỗi VPS, bằng user chạy Odoo:

```
ssh-keygen -t ed25519 -f ~/.ssh/pos_deploy_key -N ""      # thêm public key vào repo: Settings > Deploy keys (read-only)
GIT_SSH_COMMAND="ssh -i ~/.ssh/pos_deploy_key -o IdentitiesOnly=yes" \
  git clone git@github.com:hongquangminh/pos.git ~/odoo-workspace/19.0/extra-addons/pos
git -C ~/odoo-workspace/19.0/extra-addons/pos config core.sshCommand "ssh -i ~/.ssh/pos_deploy_key -o IdentitiesOnly=yes"
```

Sau đó thêm thư mục vào `addons_path`, restart Odoo, rồi cài hai module một lần (Apps, hoặc `odoo-bin -d <db> -i pos_payment_vn_base,pos_payment_vn_payos --stop-after-init`). `-u` trong `UPDATE_CMD` chỉ cập nhật module đã cài, không cài mới.

## Chưa làm (có chủ đích)

- Coverage: image chính thức không có `coverage`; thêm khi cần ngưỡng.
- pylint-odoo / eslint cho OWL: thêm khi codebase lớn hơn; ruff đủ cho giai đoạn này.
- Tour/JS test của POS (cần Chrome headless): chưa có tour nào.
- Backup DB trước `-u` trên production: nên làm trong `UPDATE_CMD` (`pg_dump`), tùy hạ tầng VPS.
- Deploy dùng `-u` nên migration lỗi giữa chừng có thể để DB nửa vời; rollback của script chỉ hoàn code, không hoàn DB. Vì vậy cần backup ở trên.
