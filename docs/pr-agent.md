# PR-Agent: lệnh AI review trên Pull Request

Workflow `.github/workflows/pr-agent.yml` chạy [PR-Agent](https://github.com/The-PR-Agent/pr-agent) (image `pragent/pr-agent` 0.49.0, ghim theo digest) khi có comment lệnh trên PR. Cấu hình lấy từ dự án `odoo-automation-testing` (xem `docs/dev/PR-AGENT.md` ở đó cho benchmark chọn model), chỉ đổi quy tắc review sang addon Odoo thanh toán.

| Lệnh | Kết quả |
|---|---|
| `/review` | Comment tóm tắt review: rủi ro, bảo mật |
| `/describe` | Viết lại tiêu đề và mô tả PR |
| `/improve` | Gợi ý sửa code, comment inline |
| `/ask "câu hỏi"` | Hỏi đáp về thay đổi trong PR |

Chỉ owner/member/collaborator comment mới được chạy. Gõ lại `/review` hoặc `/improve` trần trên commit đã có kết quả thì bị bỏ qua.

## Tự động `/review`

Không cần comment: `/review` tự chạy khi PR được mở, mở lại, chuyển từ nháp sang sẵn sàng review, và khi có commit mới. Kết quả cập nhật vào cùng một comment. Bỏ qua: PR nháp, PR từ fork (workflow có secret), commit merge và commit của bot. Mỗi lần push tốn một lần gọi model (khoảng 1–6 phút); commit mới huỷ lần review đang chạy dở của PR đó. Workflow chạy bằng `pull_request_target`, nên quy tắc review lấy từ nhánh đích và PR không sửa được. Tắt tự động: đặt `github_action_config.auto_review: 'false'` và `handle_push_trigger: 'false'` trong workflow.

## Cấu hình một lần

- Settings → Secrets and variables → Actions: secret `REVIEW_API_KEY` (bắt buộc). Tuỳ chọn: variable `REVIEW_BASE_URL` (mặc định `https://9r.m4x.id.vn/v1`), variable `PR_AGENT_MODEL` (mặc định `cmc/deepseek/deepseek-v4-pro`), variable `PR_AGENT_FALLBACK_MODEL` (mặc định `cmc/deepseek/deepseek-v4-pro`; nên khác model chính, nếu không thì lỗi model chính cũng làm model dự phòng lỗi).
- **Workflow phải có trên branch mặc định (`19.0`) thì lệnh mới hoạt động** (sự kiện `issue_comment` luôn lấy workflow từ branch mặc định). Vì vậy chỉ thử được sau khi merge.
- Kết quả là gợi ý cần người kiểm tra lại: ở benchmark của dự án gốc, model bắt được một phần lỗi và dao động giữa các lần chạy.

## Quy tắc review

Nằm trong env `pr_reviewer.extra_instructions` / `pr_code_suggestions.extra_instructions` của workflow (PR không sửa được). Phần ưu tiên: chữ ký và idempotency của webhook, so khớp số tiền, ACL/`sudo()`, lộ khoá, nhầm tài khoản giữa các cửa hàng, cú pháp view Odoo 19, huỷ thanh toán và polling ở POS JS.
