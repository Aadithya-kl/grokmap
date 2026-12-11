<div align="center">

<img src="../logo.svg" alt="Grok-map logo" width="112">

# Grok-map

**Tìm ra đoạn code do AI viết mà không ai trong nhóm của bạn hiểu, rồi trả món nợ đó dần dần qua từng bài quiz ngắn.**

[![PyPI](https://img.shields.io/pypi/v/grokmap-mcp?label=pypi&color=blue)](https://pypi.org/project/grokmap-mcp/)
[![VS Code](https://vsmarketplacebadges.dev/version-short/aadithya-kl.grokmap.svg?label=VS%20Code&color=0098FF)](https://marketplace.visualstudio.com/items?itemName=aadithya-kl.grokmap)
[![MCP Registry](https://img.shields.io/badge/MCP_Registry-io.github.Aadithya--kl%2Fgrokmap-6e56cf)](https://registry.modelcontextprotocol.io/v0/servers?search=io.github.Aadithya-kl/grokmap)
![python](https://img.shields.io/badge/python-3.11%2B-blue)
![license](https://img.shields.io/badge/license-MIT-lightgrey)

[English](../../README.md) · [简体中文](README.zh-CN.md) · [繁體中文](README.zh-TW.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [Español](README.es.md) · [Português (Brasil)](README.pt-BR.md) · [Deutsch](README.de.md) · [Français](README.fr.md) · [Русский](README.ru.md) · [हिन्दी](README.hi.md) · [தமிழ்](README.ta.md) · **Tiếng Việt**

<img src="../demo.gif" alt="Grok-map" width="900">

</div>

> Đây là bản dịch của README tiếng Anh. Tài liệu đầy đủ về lệnh, CI và cấu hình nằm trong [README tiếng Anh](../../README.md). Phát hiện lỗi dịch? [Gửi bản sửa giúp chúng tôi](https://github.com/Aadithya-kl/grokmap/blob/main/CONTRIBUTING.md#translations).

---

Giờ đây coding agent viết phần lớn code mà chúng ta phát hành. Test chạy qua, diff trông sạch sẽ, code được merge. Một tháng sau, lúc 2 giờ sáng có thứ gì đó hỏng, và không ai trong nhóm giải thích được module đó hoạt động ra sao.

Khoảng trống đó có một cái tên: **nợ hiểu biết** (comprehension debt) — chênh lệch giữa lượng code trong hệ thống của bạn và lượng code mà thực sự có người hiểu. Nó không hiện ra trong linter, độ bao phủ test hay dashboard review code.

**Grok-map đo lường nó.** Công cụ lần theo từng dòng code trong repo của bạn về tới commit đã viết ra dòng đó, nhận diện các commit do AI agent tạo ra (Claude Code, Copilot, Cursor, Codex, Aider, Devin, Gemini …), rồi đối chiếu với một sổ cái chung ghi lại ai *đã chứng minh* rằng họ hiểu đoạn code đó. Sau đó nó vẽ cho bạn một bản đồ.

```
$ grokmap status
Grok-map · shopcart @ c3088b29ff

  Comprehension debt   34.5%
  Lines scanned        255 in 12 files
  Written by AI        218 lines (85.5%)  — claude 141, copilot 56, cursor 21
    understood         83  (38%)
    fading             21
    skimmed            73
    nobody verified     41
  Critical paths       40.7% debt over 86 lines
  Understood by        alex@example.com (53), priya@example.com (51)
```

## Cách trả nợ: agent của bạn đố bạn

Grok-map đi kèm một **agent skill**. Khi coding agent của bạn vừa viết xong một thay đổi lớn, nó sẽ đề nghị một bài quiz hai phút về đúng những dòng code mà bạn chưa chứng minh là mình hiểu, chấm điểm một cách thẳng thắn và lưu lại kết quả:

```text
bạn    > ừ, đố tôi trước khi commit nhé
agent  > (chạy: grokmap quiz --uncommitted)
         Câu 1/3. Một yêu cầu thanh toán bị timeout sau khi nhà cung cấp đã trừ tiền.
         Điều gì ngăn lần thử lại trừ tiền khách hàng lần thứ hai?
bạn    > khóa idempotency: nó là hash của mã đơn hàng và số tiền, nên lần thử lại dùng lại khóa đó
agent  > Đúng (1/1). Nhà cung cấp thấy cùng một Idempotency-Key và trả về lần thanh toán đầu tiên.
         Câu 2/3. Một thẻ bị từ chối với HTTP 402. Chúng ta gọi API mấy lần, và vì sao?
bạn    > ba lần? vì decorator retry
agent  > Chưa đúng (0/1). Lỗi 4xx được raise với retryable=False, và decorator raise lại
         ngay lập tức, nên chỉ gọi đúng một lần. Chỉ lỗi 5xx và lỗi mạng mới được thử lại.
         …
agent  > Điểm 0.67. Đã lưu (grokmap mark … --score 0.67 --method quiz).
```

Mức độ hiểu được ghi nhận **theo từng dòng**. Nếu sau này agent viết lại một dòng mà bạn đã làm quiz, dòng đó lại được tính là code mới, chưa ai hiểu. Hiểu biết cũ hơn 180 ngày sẽ hiển thị là *đang phai nhạt*.

## Cài đặt

```bash
pipx install grokmap        # pip install grokmap
uvx grokmap status          # không cần cài đặt
```

Cần Python 3.11+ và git. Không có dependency nào khác, không gọi mạng, không có gì rời khỏi máy của bạn.

### Thêm skill vào coding agent của bạn

**Claude Code:**

```text
/plugin install grokmap --marketplace Aadithya-kl/grokmap
```

(hoặc `/plugin marketplace add Aadithya-kl/grokmap`, rồi `/plugin install grokmap@grokmap`). Plugin khởi động MCP server bằng `uvx` nên cần [uv](https://docs.astral.sh/uv/).

**Mọi agent đọc được file `SKILL.md`** (Codex, Cursor, Gemini CLI, OpenCode …):

```bash
npx skills add Aadithya-kl/grokmap
```

Rồi chỉ cần nói: **“Đố tôi về module Payments”**, hoặc để agent tự đề nghị sau khi nó hoàn thành một thay đổi.

### MCP server: để agent kiểm tra trước khi sửa code

Skill dạy agent đố bạn. MCP server đi xa hơn: trước khi agent sửa code, nó có thể hỏi **“có ai trong nhóm này thực sự hiểu code này không?”** và cẩn thận hơn khi câu trả lời là không.

```json
{
  "mcpServers": {
    "grokmap": { "command": "uvx", "args": ["grokmap-mcp"] }
  }
}
```

[![Install in VS Code](https://img.shields.io/badge/VS_Code-Install_grokmap-0098FF?logo=visualstudiocode&logoColor=white)](https://insiders.vscode.dev/redirect/mcp/install?name=grokmap&config=%7B%22command%22%3A%22uvx%22%2C%22args%22%3A%5B%22grokmap-mcp%22%5D%7D)
[![Add to Cursor](https://cursor.com/deeplink/mcp-install-dark.svg)](https://cursor.com/en/install-mcp?name=grokmap&config=eyJjb21tYW5kIjogInV2eCIsICJhcmdzIjogWyJncm9rbWFwLW1jcCJdfQ==)

Khối này hoạt động trong Claude Desktop, Cursor (`.cursor/mcp.json`), Windsurf và hầu hết client khác. Ngoài ra:

```bash
claude mcp add grokmap -- uvx grokmap-mcp      # Claude Code
codex mcp add grokmap -- uvx grokmap-mcp       # Codex CLI
code --add-mcp '{"name":"grokmap","command":"uvx","args":["grokmap-mcp"]}'   # VS Code
```

| Công cụ | Agent nhận được gì |
|---|---|
| `comprehension_risk` | Với các file sắp sửa: mức rủi ro từ *none* tới *very high*, ai hiểu chúng và nên làm gì (giải thích thay đổi, giữ diff nhỏ, đề nghị làm quiz). |
| `repo_status` | Nợ, tỉ lệ AI và các file rủi ro nhất. |
| `who_understands` | Ai đã chứng minh họ hiểu một file hay thư mục, để agent biết nên hỏi ai. |
| `quiz_brief` | Chính xác những dòng bạn chưa chứng minh mình hiểu, cùng quy tắc chấm điểm. |
| `record_understanding` | Lưu kết quả quiz, giải thích, review hay pairing vào sổ cái chung. Đây là công cụ duy nhất ghi dữ liệu. |
| `pr_comprehension` | Những dòng do AI viết mà một branch thêm vào, và bao nhiêu dòng trong đó đã được hiểu. |
| `ai_trend` | Mỗi tuần hay tháng, mỗi agent đã viết bao nhiêu phần code được thêm vào. |

Mọi thứ chạy cục bộ trên lịch sử git của bạn: không gọi mạng, không cần API key.

### Tiện ích mở rộng VS Code: bảng điều khiển, quiz và màu ở lề

[Tiện ích Grok-map](https://marketplace.visualstudio.com/items?itemName=aadithya-kl.grokmap) thêm một **panel Grok-map** vào sidebar, panel này cũng mở được dưới dạng tab editor:

- **Repository:** chọn bất kỳ repository nào mà không cần mở nó dưới dạng thư mục.
- **Bảng điều khiển:** bao nhiêu phần code do AI viết đã có người hiểu, và file nào cần chú ý.
- **Quiz:** làm ngay tại chỗ. Câu hỏi do mô hình AI bạn đã có trong VS Code viết và chấm (ví dụ Copilot), kết quả đi thẳng vào sổ cái.
- **Branch này:** những dòng do AI viết mà branch của bạn thêm vào và bạn chưa kiểm tra, kèm **Quiz trước khi push**.
- **Tiến độ và critical path:** những gì bạn và nhóm đã kiểm tra trong tuần, xu hướng tỉ lệ đã hiểu, và các thư mục quan trọng được hiển thị và đố trước.
- **Ngôn ngữ:** panel theo ngôn ngữ hiển thị của VS Code và có thể đổi trong cài đặt. Câu hỏi quiz cũng bằng ngôn ngữ của bạn.

![Grok-map VS Code](../vscode-panel.png)

Ở lề editor, mỗi dòng do AI viết được tô màu: **đỏ** ở chỗ chưa ai kiểm tra, **cam** ở chỗ mới chỉ lướt qua, **vàng** ở chỗ hiểu biết đang phai nhạt, và **xanh lá** ở chỗ đã có người chứng minh họ hiểu. Di chuột qua một khối để xem agent nào đã viết nó, trong commit nào, và ai hiểu nó.

Tìm **Grok-map** trong khung Extensions rồi bấm Install, hoặc chạy `code --install-extension aadithya-kl.grokmap`.

## Bắt đầu nhanh

```bash
cd your-repo
grokmap init              # .grokmap.toml + ledger
grokmap status
grokmap report --open     # heatmap HTML
grokmap quiz src/payments/client.py
```

Commit `.grokmap/ledger.jsonl` để cả nhóm dùng chung một bản đồ. File này chứa một đối tượng JSON trên mỗi dòng và có quy tắc git `merge=union`, nên khi merge sẽ không xung đột.

## Cách hoạt động

1. **Gán nguồn.** Với mỗi file text được theo dõi, `git blame -w` gán từng dòng trong `HEAD` cho commit đã thay đổi dòng đó lần cuối. Dòng trống và dòng chỉ có một dấu ngoặc được bỏ qua.
2. **Nhận diện AI.** Một commit chỉ được tính là do AI viết khi nó mang dấu vết mà chính các công cụ để lại: ví dụ `Co-Authored-By: Claude`, Copilot coding agent đứng tên tác giả, `cursoragent@cursor.com` hay `(aider)`. Bạn có thể thêm quy tắc riêng trong `.grokmap.toml`. Squash merge giữ lại các trailer co-author của mọi commit bên trong, nên chỉ cần một trailer của agent là cả pull request sau khi squash bị tính là do AI viết, kể cả những dòng do người viết. Muốn số liệu chính xác, hãy dùng rebase merge (hoặc merge thường).
3. **Hiểu biết.** Mỗi bản ghi trong sổ cái lưu một khóa ngắn cho từng dòng mà một người đã được đố, tạo từ chính dòng đó và các dòng xung quanh. Một dòng được tính là *đã hiểu* khi có người vượt qua quiz về nó và từ đó đến nay cả dòng đó lẫn các dòng lân cận đều không đổi (không tính khoảng trắng), nên một chỉnh sửa, hay một dòng giống hệt được thêm vào chỗ khác về sau, đều cần kiểm tra lại. Dòng là *lướt qua* khi điểm thấp hoặc chỉ qua `review`, và *đang phai nhạt* khi lần vượt qua đã quá `decay_days`.
4. **Nợ** = dòng AI chưa đọc + ½ × (dòng AI đã lướt qua + đang phai nhạt), chia cho tổng số dòng có ý nghĩa.

## Câu hỏi thường gặp

**Đây có phải giám sát không?** Không. Grok-map đo *code*, không đo con người. Không ai bị đố nếu họ không muốn, sổ cái chỉ chứa những gì mọi người tự ghi lại, và con số chính nói về codebase. Nếu nhóm của bạn dùng nó để xếp hạng người khác, đừng dùng.

**Còn code AI dán từ cửa sổ chat thì sao?** Grok-map không thấy được nên tính là code do người viết. Việc nhận diện cố tình thận trọng: nó chỉ gắn cờ các commit có bằng chứng thật và không bao giờ đoán dựa trên phong cách code. Thêm trailer `AI-Assisted:` (hoặc mẫu riêng của bạn) vào commit sẽ giải quyết việc này từ đó trở đi.

**Bài quiz có gửi code của tôi đi đâu không?** Bản thân Grok-map không gọi mạng. Coding agent của bạn đọc brief quiz như mọi file khác mà nó vốn đã làm việc cùng.

## Tìm hiểu thêm

Danh sách lệnh, cách dùng trong CI và PR comment, các tùy chọn cấu hình và hướng dẫn đóng góp nằm trong [README tiếng Anh](../../README.md). Giấy phép: MIT.
