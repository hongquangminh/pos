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

Không cần comment: `/review` tự chạy **sau khi workflow `CI` (lint + test) xanh** trên PR. Mỗi commit mới chạy CI lại, nên review cũng chạy lại, cập nhật vào cùng một comment. CI đỏ hoặc bị huỷ thì không có review tự động (vẫn comment `/review` tay được). Bỏ qua: PR từ fork, push trực tiếp lên `19.0`, PR chỉ đổi file `.md` hoặc `static/description/` (status `pr-agent` vẫn `success`, mô tả ghi bỏ qua; `workflow_run` không có bộ lọc `paths` nên job vẫn khởi động rồi mới kiểm tra danh sách file). PR nháp cũng được review (không có trigger riêng khi chuyển sang Ready, mỗi commit xanh chỉ một lần review). Review đến chậm hơn CI khoảng 1–2 phút, tổng cộng vài phút sau mỗi lần push; mỗi lần tốn một lần gọi model, và CI mới xong thì huỷ lần review đang chạy dở của PR đó. Workflow chạy bằng `workflow_run` (đọc từ nhánh mặc định, không checkout code của PR), nên quy tắc review PR không sửa được. Tắt tự động: đặt `github_action_config.auto_review: 'false'` trong workflow.

## Cấu hình một lần

- Settings → Secrets and variables → Actions: secret `REVIEW_API_KEY` (bắt buộc). Tuỳ chọn: variable `REVIEW_BASE_URL` (mặc định `https://api.vilao.ai/v1`). Model: variable `PR_AGENT_MODEL` (bắt buộc, trống thì workflow dừng với lỗi rõ ràng) và `PR_AGENT_FALLBACK_MODEL` (tuỳ chọn, phải khác model chính), ghi đúng tên gateway trả về ở `GET /v1/models`, không kèm tiền tố `openai/` (workflow tự thêm). Đổi model chỉ cần sửa variable, không cần sửa workflow; cả hai tên tự được nhận `reasoning_effort=low`.
- Giữ review ổn định: gateway chỉ có model suy luận, nên workflow đặt `reasoning_effort=low` (chỉ gửi cho model liệt kê trong `additional_reasoning_effort_models`) và `max_output_tokens` làm trần cứng (variable `PR_AGENT_MAX_OUTPUT_TOKENS`, mặc định 48000; 16000 cũ làm `bee-tok/deepseek-v4.1-flash-1214` hết token giữa lúc suy luận trên PR #170). `PR_AGENT_FALLBACK_MODEL` trùng model chính thì bị bỏ qua; chạm trần hoặc lỗi thì PR-Agent chuyển sang model dự phòng ngay. Đổi model thì phải đo lại: model suy luận không có trần sẽ chạy tới 5-10 phút rồi trả rỗng (`finish_reason=length`), và `reasoning_effort=none` làm deepseek-v4.1-flash suy luận hết ngân sách mà không trả lời. Số đo 2026-11-20 trên gateway cũ, diff PR #147 (28k token, effort=low): deepseek-v4-pro-0813 124s có review, glm-5.3-flash 33s không báo gì, deepseek-v4.1-flash rỗng sau 148s.
- **Workflow phải có trên branch mặc định (`19.0`) thì lệnh mới hoạt động** (sự kiện `issue_comment` luôn lấy workflow từ branch mặc định). Vì vậy chỉ thử được sau khi merge.
- Kết quả là gợi ý cần người kiểm tra lại: ở benchmark của dự án gốc, model bắt được một phần lỗi và dao động giữa các lần chạy.

## Quy tắc review

Nằm trong env `pr_reviewer.extra_instructions` / `pr_code_suggestions.extra_instructions` của workflow (PR không sửa được). Phần ưu tiên: chữ ký và idempotency của webhook, so khớp số tiền, ACL/`sudo()` (kể cả method `pos_*` phải kiểm tra quyền theo `config_id` của cửa hàng), lộ khoá, nhầm tài khoản giữa các cửa hàng, cú pháp view Odoo 19, huỷ thanh toán và polling ở POS JS.

## Chặn merge (ruleset)

Workflow đăng commit status `pr-agent` lên commit của PR: `pending` khi review bắt đầu, `success` khi xong, `failure` khi lỗi. Ruleset trên `19.0` nên yêu cầu 3 check: `lint`, `test`, `pr-agent`. Status chưa tồn tại (CI chưa xong hoặc đỏ, review chưa chạy) cũng chặn merge. Chạy lại khi `failure`: comment `/review` không đổi status, nên push commit mới để CI và review chạy lại. PR từ fork không có status nên không merge được qua ruleset.

**Ruleset chỉ có hiệu lực khi tài khoản chủ repo lên GitHub Pro (hoặc repo thuộc organization gói Team).** Gói Free + repo private: ruleset tạo được nhưng không áp dụng.
