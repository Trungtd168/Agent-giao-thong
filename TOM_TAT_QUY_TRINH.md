# Tóm tắt quy trình trợ lý luật giao thông

Cập nhật: **10/12/2026**. Tài liệu này giải thích thiết kế và chỉ rõ phần nào đã có. Xem tiến độ, số liệu và giới hạn ở [Báo cáo tiến độ](BAO_CAO_TIEN_DO.md).

## 1. Dự án muốn làm được gì?

Người dùng phát clip dashcam và gõ câu hỏi tiếng Việt, chẳng hạn: “Biển này là gì?” hoặc “Vượt biển này phạt bao nhiêu?”. Hệ thống dự kiến xác định đúng biển được hỏi, tìm quy định phù hợp với ngày tình huống và loại xe, rồi trả lời ngắn kèm nguồn có thể mở kiểm tra.

Hiện đã có quy định dữ liệu và công cụ lấy/lưu nguồn PDF. Luồng nhận diện biển, tra cứu theo phiên bản và trả lời hoàn chỉnh vẫn đang nằm trong các ticket tiếp theo.

## 2. Quy trình có hai luồng

Luồng chuẩn bị dữ liệu chạy trước để xây kho nguồn. Luồng trả lời dùng kho đó mỗi khi có câu hỏi.

```mermaid
flowchart TD
    A[Danh mục nguồn chính thức] --> B[Tải PDF và giữ từng bản theo hash]
    B --> C[Đọc chữ / OCR và giữ liên kết trang gốc]
    C --> D[Tách điều khoản, kiểm chứng hiệu lực và chia đoạn]
    D --> E[Lập chỉ mục để tìm kiếm]
    Q[Câu hỏi chữ, ngày tình huống và loại xe] --> R[Tìm đủ căn cứ liên quan]
    V[Clip dashcam] --> S[Nhận diện biển và chọn sự kiện tại thời điểm hỏi]
    S --> R
    E --> R
    R --> K[Kiểm tra nguồn, phiên bản và dữ kiện]
    K --> O[Trả lời có nguồn / trả một phần / hỏi lại / báo thiếu căn cứ]
```

Sơ đồ thể hiện **thiết kế toàn bộ**, không có nghĩa tất cả các ô đã hoạt động. Phần tải PDF/lưu phiên bản đã có code; phần hợp đồng dữ liệu giúp kiểm tra cấu trúc đầu vào/đầu ra của luồng còn lại.

## 3. Mỗi bước làm gì?

| Bước | Giải thích dễ hiểu | Vì sao cần? |
|---|---|---|
| Thu thập nguồn | Tải tài liệu từ trang chính thức, ghi lại URL, thời điểm và bản file. | Biết câu trả lời dựa trên tài liệu nào. |
| Giữ snapshot | Giữ nguyên từng bản đã lấy; dùng hash để phân biệt nội dung file. | Có thể xem lại bản cũ khi nguồn cập nhật. |
| Parse/OCR | Lấy chữ từ PDF; với trang ảnh, dùng OCR để nhận chữ. | Biến PDF thành dữ liệu có thể tìm kiếm và giữ đúng trang nguồn. |
| Gắn đơn vị và hiệu lực | Xác định điều/khoản/điểm và thời gian áp dụng của nội dung đó. | Một điểm sửa đổi có thể đổi hiệu lực trong khi phần khác vẫn giữ nguyên. |
| Chia đoạn | Tách tài liệu thành các đoạn đủ nhỏ nhưng giữ điều kiện và ngữ cảnh cần thiết. | Tránh chỉ lấy hành vi mà bỏ mất chủ thể hoặc khung tiền ở đoạn cha. |
| Tạo index | Tổ chức đoạn nguồn để tìm theo mã biển, từ khóa hoặc ý nghĩa câu hỏi. | Tìm được căn cứ phù hợp trong kho tài liệu. |
| Xử lý clip | Nhận diện biển, đọc số/biển phụ và gộp các frame của cùng một biển thành sự kiện. | Hiểu “biển này” đang chỉ biển nào, kể cả khi vừa ra khỏi hình. |
| Truy xuất và kiểm tra | Lấy đủ căn cứ, kiểm tra ngày, loại xe và dữ kiện còn thiếu. | Ý nghĩa biển và mức phạt thường cần những nguồn khác nhau. |
| Trả lời | Nêu phần đã đủ căn cứ, gắn nguồn và hỏi thêm nếu cần. | Người dùng biết kết luận dựa vào đâu và điều gì chưa xác định. |

## 4. Ví dụ đi từ câu hỏi đến kết quả

Giả sử clip có một biển tốc độ rõ, giá trị đọc được là 60 km/h, và hệ thống đã xác minh được ý nghĩa biển. Người dùng hỏi: **“Vượt biển này phạt bao nhiêu?”**

1. Xác định sự kiện biển được hỏi dựa vào thời điểm trong clip.
2. Tìm căn cứ giải thích biển và căn cứ xử phạt hành vi liên quan.
3. Kiểm tra ngày tình huống và loại xe.
4. Nhận ra chưa có tốc độ thực tế của xe, nên chưa xác định được mức vượt.
5. Trả phần ý nghĩa đã xác minh, hỏi **“Khi đó xe chạy bao nhiêu km/h?”** và để danh sách mức phạt rỗng.

Đây là hành vi mong đợi đã có ví dụ hợp đồng; chưa phải demo nhận diện clip đang chạy. Ảnh có biển chỉ cho biết biển xuất hiện. Muốn kết luận xe đã vi phạm còn cần dữ kiện về hành vi của xe.

Nếu có hai biển khả dĩ, phải hỏi người dùng đang nói đến biển nào trước. Khi đã có thêm dữ kiện, hệ thống vẫn phải kiểm tra đủ điều kiện áp dụng và nguồn trước khi nêu tiền phạt.

## 5. Bốn trạng thái trả lời

| Trạng thái trong dữ liệu | Người dùng hiểu là |
|---|---|
| `answered` | Đã đủ dữ kiện và căn cứ để trả lời phạm vi câu hỏi. |
| `partial` | Trả được phần có căn cứ; còn phần cần bổ sung dữ kiện. |
| `clarify` | Cần làm rõ câu hỏi hoặc đối tượng được nhắc tới. |
| `insufficient_evidence` | Chưa có đủ nguồn để xác minh nội dung cần trả lời. |

## 6. Hiểu các kết quả kiểm tra hiện tại thế nào?

**26 test đạt** cho thấy các hành vi được kiểm thử của code đang chạy đúng, ví dụ retry, cache, bảo toàn snapshot và kiểm tra schema. Chưa có số liệu độ chính xác nhận diện biển, độ đúng hỏi đáp đầu cuối hoặc độ trễ dưới 3 giây.

**30/30 nhãn hợp lệ** có nghĩa đoạn chữ trong nhãn xuất hiện ở trang tài liệu được chỉ định. Nó chưa đo agent trả lời đúng bao nhiêu câu.

**5/5 PDF tải được** có nghĩa công cụ thu được các file trong danh mục hiện tại. Muốn dùng nguồn để kết luận pháp lý còn phải đối chiếu hiệu lực, sửa đổi và nội dung từng điều khoản. T02 đang còn phần đối chiếu này.

## 7. Cách đọc repo khi cần xem sâu hơn

| Muốn biết | Mở file/thư mục |
|---|---|
| Đang ở bước nào, kết quả và vướng mắc gì | [BAO_CAO_TIEN_DO.md](BAO_CAO_TIEN_DO.md) |
| Làm tiếp việc gì và điều kiện nghiệm thu | [PLAN.md](PLAN.md) |
| Dữ liệu đầu vào/đầu ra được quy định ra sao | [agent/contracts.py](agent/contracts.py) |
| Ví dụ cụ thể của năm tình huống | [contract_cases.json](tests/fixtures/contract_cases.json) |
| Danh mục tài liệu cần lấy | [crawler/catalog.json](crawler/catalog.json) |
| Kết quả tải đã ghi nhận | [crawler_results_v1.json](evaluation/crawler_results_v1.json) |
| PDF phiên bản, lịch sử và HTML nguồn | `data/snapshots/` |

Khi hoàn thành thêm ticket, báo cáo tiến độ sẽ ghi kết quả mới; tài liệu này sẽ cập nhật những bước đã trở thành chức năng chạy được.
