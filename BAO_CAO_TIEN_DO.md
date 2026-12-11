# Báo cáo tiến độ trợ lý luật giao thông

Cập nhật: **10/12/2026**. Phạm vi báo cáo: công việc đã triển khai đến T01 và phần kỹ thuật T02. **Toàn bộ dự án chưa hoàn thành.**

Đọc bản giải thích ngắn trước tại [Tóm tắt quy trình](TOM_TAT_QUY_TRINH.md). Kế hoạch và tiêu chí nghiệm thu đầy đủ ở [PLAN.md](PLAN.md).

## 1. Kết quả hiện tại

Đã xây dựng quy định về dữ liệu đầu vào/đầu ra và công cụ thu thập, lưu phiên bản PDF. Đã tải được 5 file trong danh mục MVP từ nguồn Chính phủ/Công báo. Hiện chưa có ứng dụng hoàn chỉnh nhận clip rồi trả lời câu hỏi về biển báo và tiền phạt.

| Hạng mục | Kết quả đã kiểm tra | Ý nghĩa và giới hạn |
|---|---|---|
| Kiểm thử code | 26/26 test đạt trong lượt kiểm tra gần nhất | Kiểm tra các hành vi kỹ thuật đã viết; chưa chứng minh toàn bộ hệ thống trả lời đúng luật. |
| Nhãn retrieval v1 | 30/30 câu hợp lệ | Đoạn anchor có trên các trang được gán nhãn; không phải 30/30 câu đã được agent trả lời đúng. |
| Ví dụ hợp đồng | 5/5 ca hợp lệ | Đủ năm tình huống trong spec; dữ liệu mẫu chưa được duyệt làm nhãn pháp lý. |
| Import PDF cục bộ | 5/5 file | Đưa bộ PDF đang có vào kho snapshot. |
| Tải PDF chính thức | 5/5 file trong danh mục | Chưa xác nhận danh mục đã bao gồm mọi văn bản sửa đổi cần thiết. |
| Đọc kho ở chế độ offline | 5/5 file qua kiểm tra hash | File cục bộ còn nguyên vẹn; chưa đồng nghĩa được phép dùng để trả lời pháp lý. |
| Chạy tải lại | Số phiên bản không tăng khi nội dung giữ nguyên | Tránh nhân bản cùng một file. |

Số liệu tải thực tế, hash và trạng thái từng file nằm trong [crawler_results_v1.json](evaluation/crawler_results_v1.json). Lượt tải được ghi lúc **14:41 ngày 10/12/2026, giờ Việt Nam**. Các kết quả test được ghi trong phần trạng thái của [PLAN.md](PLAN.md).

## 2. Đã làm gì và vì sao?

### T01 — Quy định cách các phần trao đổi dữ liệu

Đã bổ sung [agent/contracts.py](agent/contracts.py), gồm schema và hàm kiểm tra dữ liệu. Schema là quy định về trường bắt buộc, kiểu dữ liệu và các mối liên hệ phải đúng.

Đầu vào tối thiểu gồm câu hỏi và thời điểm hỏi có múi giờ. Hệ thống chuẩn hóa ngày tình huống, mặc định loại xe ô tô, và tiếp nhận sự kiện biển nếu có. Khi gắn sự kiện từ clip, phải có thời điểm hỏi trong clip để biết người dùng đang nhắc đến biển nào.

Đầu ra có câu trả lời, trạng thái xử lý, dữ kiện còn thiếu, từng nhận định kèm nguồn và danh sách khung tiền nếu có. Đã kiểm tra các lỗi như dùng nguồn ngoài khoảng hiệu lực được khai báo, trả khung tiền cho sai loại xe, đảo cận tiền hoặc tham chiếu một sự kiện không tồn tại. Khi nêu tiền phạt gắn với biển trong camera, hợp đồng yêu cầu cả nhóm căn cứ ý nghĩa biển và nhóm căn cứ chế tài.

Năm ví dụ nằm ở [contract_cases.json](tests/fixtures/contract_cases.json): tra cứu bằng chữ, một biển rõ, thiếu tốc độ, nhiều biển khả dĩ và mất mạng không có snapshot đã duyệt. Đây là ví dụ kiểm tra định dạng và quy tắc liên kết dữ liệu. Việc trích dẫn có thực sự chứng minh nhận định hay không còn phải xử lý ở T08 và review pháp lý.

### T02 — Thu thập nguồn và giữ lịch sử

Đã tạo [danh mục nguồn](crawler/catalog.json) cho 5 file thuộc 4 tài liệu. NĐ168 có hai phần PDF riêng.

| Thành phần | Công việc |
|---|---|
| [snapshot.py](crawler/snapshot.py) | Import file cục bộ theo SHA-256, giữ bản cũ và xử lý blob cache bị hỏng. |
| [discover.py](crawler/discover.py) | Tìm link PDF, trang bản gốc và ứng viên văn bản liên quan; lưu HTML nguồn để đối chiếu lại. |
| [fetch.py](crawler/fetch.py) | Tải PDF, thử lại có giới hạn, dùng cache HTTP, kiểm tra hash và ghi lịch sử. |

Kho dữ liệu ở `data/snapshots/` lưu nội dung file theo hash, manifest mô tả các phiên bản, lịch sử tải và các trang HTML nguồn. File import từ máy và file thực sự tải từ URL được ghi nguồn gốc riêng. Mỗi phiên bản mới vẫn ở trạng thái `pending_review` — chờ kiểm chứng pháp lý.

## 3. Những vấn đề phát hiện khi chạy thật

| Vấn đề | Đã xử lý | Phần còn lại |
|---|---|---|
| Hai link tải NĐ168 ban đầu trả HTML | Từ chối lưu HTML thành PDF; tìm link đính kèm trên trang Công báo và tải lại thành công. | Link tải có thể thay đổi trong tương lai, cần tiếp tục kiểm tra ở các lượt cập nhật. |
| NĐ238 tải mới khác hash bản cục bộ | Giữ cả hai phiên bản, chưa thay dữ liệu đã parse/chunk. | Đối chiếu nội dung và trang trước khi chọn bản đưa vào pipeline. Khác hash chỉ chứng minh byte khác nhau, chưa chứng minh quy định thay đổi. |
| CSDL VBPL trả HTTP 403 trong môi trường chạy | Lưu rõ giới hạn; dùng danh mục MVP thủ công trên Chính phủ/Công báo để tiếp tục phần kỹ thuật. | Chưa xác nhận đầy đủ lịch sử sửa đổi theo yêu cầu T02. |
| Môi trường `.venv` cũ có link Python bị hỏng | Các kiểm tra hiện tại dùng `python3` hệ thống. | Cần chuẩn bị môi trường tái lập trước khi chạy parser/model/benchmark tiếp theo. |

**T02 chưa được đóng.** Việc tải đủ 5 file trong danh mục hiện tại chưa đáp ứng toàn bộ tiêu chí đối chiếu nguồn và hiệu lực của ticket.

## 4. Tiến độ theo plan

| Ticket | Trạng thái | Đầu ra hoặc việc còn thiếu |
|---|---|---|
| T01 — Spec/schema | Đã triển khai hợp đồng và ví dụ | Có validator và năm tình huống mẫu; các quyết định về thiết bị, phạm vi biển và dữ liệu review vẫn được ghi là giả định mở. |
| T02 — Crawler/snapshot | Đã có phần kỹ thuật, chưa đóng | Còn đối chiếu đủ nguồn sửa đổi, hiệu lực từng phần và hai bản NĐ238. |
| T03 — Parse/OCR/hiệu lực | Chưa hoàn thành theo plan | Có parser nền; chưa hoàn thành mở rộng truy vết snapshot, OCR và hiệu lực cấp điểm. |
| T04 — Bộ đánh giá | Chưa hoàn thành theo plan | Có 30 câu v1; chưa có bộ mới 120 tình huống và 40 clip như đề xuất. |
| T05 — So sánh chunker | Chưa có lượt đánh giá mới | Có kết quả v1; cần đánh giá lại sau khi chốt corpus và nhãn mới. |
| T06 — Index/tìm kiếm | Chưa hoàn thành | Cần tìm kiếm có lọc phiên bản và so sánh các phương án. |
| T07 — Rerank | Chưa triển khai | Cần đo chất lượng và độ trễ trên cùng tập ứng viên. |
| T08 — Hỏi đáp có căn cứ | Mới có helper hẹp | Chưa có luồng hỏi đáp đầy đủ; `speed_question.py` chỉ xử lý một phần tình huống thiếu tốc độ. |
| T09 — Nhận diện biển từ clip | Chưa triển khai | Cần clip có quyền sử dụng, nhãn và mô hình nhận diện. |
| T10 — Demo | Chưa triển khai | Cần nối clip, truy xuất, trả lời và mở nguồn. |
| T11 — Đánh giá cuối | Chưa thực hiện | Cần holdout đã khóa, benchmark trên thiết bị và review lỗi. |

## 5. Cách kiểm tra lại

Chạy từ thư mục gốc dự án. Các kiểm tra hợp đồng cần thư viện `jsonschema` đã khai báo trong [requirements.txt](requirements.txt).

```bash
python3 -m unittest discover -s tests -v
python3 evaluation/validate_test.py
python3 -m agent.contracts
```

Để import, cập nhật nguồn và đọc lại kho offline:

```bash
python3 -m crawler.fetch data/snapshots --mode import
python3 -m crawler.discover data/snapshots
python3 -m crawler.fetch data/snapshots --catalog data/snapshots/catalog.resolved.json
python3 -m crawler.fetch data/snapshots --mode offline
```

Nếu discovery báo mơ hồ, lỗi hoặc vượt giới hạn duyệt link, phải đọc báo cáo trước khi dùng danh mục đã tạo. Kết quả tải ở những lần chạy sau có thể khác do mạng hoặc nguồn cập nhật. Chế độ offline chỉ kiểm tra kho, không chạy hỏi đáp offline.

## 6. Phần tiếp theo và cách cập nhật báo cáo

Theo phụ thuộc trong plan, cần giải quyết các điểm còn mở của T02 rồi mở rộng parser ở T03. T04 có thể chuẩn bị phần văn bản từ schema và snapshot hiện có, nhưng nhãn pháp lý vẫn cần được duyệt trước khi dùng để chốt chất lượng.

Sau mỗi phần việc, báo cáo này sẽ cập nhật: thay đổi đã làm, lý do, kết quả kiểm tra, bằng chứng trong repo và phần chưa hoàn thành. Khi kết thúc dự án, bổ sung lệnh chạy demo, cấu hình máy/model, kết quả holdout, chất lượng/độ trễ và phạm vi được công bố hỗ trợ. Các số liệu chưa đo hiện không được điền thành kết quả.
